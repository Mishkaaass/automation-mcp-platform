"""Transactional state machine. SQLite native / PostgreSQL integration candidate."""
from contextlib import contextmanager
from datetime import datetime, timezone
import os
import sqlite3
from pathlib import Path

SCENARIOS = {'healthy', 'degraded', 'transient'}


class Conflict(Exception):
    pass


class Missing(Exception):
    pass


class Store:
    def __init__(self, path=None, dsn=None):
        self.path = Path(path) if path else None
        self.dsn = dsn
        if not self.dsn and not self.path:
            raise ValueError('A database is required')

    @contextmanager
    def transaction(self):
        if self.dsn:
            import psycopg
            from psycopg.rows import dict_row
            conn = psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5,
                                   options='-c statement_timeout=5000 -c lock_timeout=5000')
        else:
            conn = sqlite3.connect(self.path, timeout=5)
            conn.row_factory = sqlite3.Row
            conn.execute('PRAGMA foreign_keys=ON')
        try:
            if not self.dsn:
                conn.execute('BEGIN IMMEDIATE')
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def query(self, conn, sql, args=()):
        return conn.execute(sql.replace('?', '%s') if self.dsn else sql, args)

    def initialize(self):
        with self.transaction() as c:
            self.query(c, '''CREATE TABLE IF NOT EXISTS incidents (
                id TEXT PRIMARY KEY, scenario TEXT NOT NULL, source TEXT NOT NULL,
                state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL, updated TEXT NOT NULL,
                CHECK (scenario IN ('healthy','degraded','transient')),
                CHECK (state IN ('completed','awaiting_approval','rejected','retryable')),
                CHECK (attempts BETWEEN 0 AND 2))''')
            self.query(c, '''CREATE TABLE IF NOT EXISTS events (
                incident_id TEXT NOT NULL REFERENCES incidents(id), seq INTEGER NOT NULL,
                event TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL,
                PRIMARY KEY(incident_id, seq))''')

            self.query(c, """CREATE TABLE IF NOT EXISTS support_inbox (
                id TEXT PRIMARY KEY, account TEXT NOT NULL, category TEXT NOT NULL,
                queue TEXT NOT NULL, created TEXT NOT NULL)""")

            from .business import BusinessInbox
            BusinessInbox(self).initialize(c)

    def receive_support(self, event):
        from .support_tickets import payload, receipt
        event = payload(event["id"], event["account"], event["category"])
        expected = receipt(event)
        with self.transaction() as c:
            self.query(c, """INSERT INTO support_inbox (id,account,category,queue,created)
                VALUES (?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
                       (event["id"], event["account"], event["category"], expected["queue"], self.now()))
            row = self.query(c, "SELECT id,account,category,queue FROM support_inbox WHERE id=?",
                             (event["id"],)).fetchone()
            actual = dict(row) | {"state": "received"}
            if actual != expected:
                raise Conflict("Ticket ID belongs to another event")
            return actual

    def read_support(self, ticket_id):
        with self.transaction() as c:
            row = self.query(c, "SELECT id,account,category,queue FROM support_inbox WHERE id=?",
                             (ticket_id,)).fetchone()
            return dict(row) | {"state": "received"} if row is not None else None

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    def audit(self, c, id, event, actor):
        seq = self.query(c, 'SELECT COALESCE(MAX(seq),0)+1 AS n FROM events WHERE incident_id=?', (id,)).fetchone()['n']
        self.query(c, 'INSERT INTO events VALUES (?,?,?,?,?)', (id,seq,event,actor,self.now()))

    def get(self, c, id, lock=False):
        sql = 'SELECT * FROM incidents WHERE id=?'
        if lock and self.dsn:
            sql += ' FOR UPDATE'
        row = self.query(c, sql, (id,)).fetchone()
        if row is None:
            raise Missing('Incident not found')
        return dict(row)

    def detail(self, c, id):
        row = self.get(c, id)
        row['events'] = [dict(r) for r in self.query(c, 'SELECT seq,event,actor,at FROM events WHERE incident_id=? ORDER BY seq',(id,)).fetchall()]
        return row

    def create(self, id, scenario, actor):
        if scenario not in SCENARIOS or actor not in {'operator','n8n','mcp'}:
            raise ValueError('Invalid scenario or source')
        with self.transaction() as c:
            now = self.now()
            state = 'completed' if scenario == 'healthy' else 'awaiting_approval'
            cur = self.query(c, '''INSERT INTO incidents(id,scenario,source,state,attempts,created,updated)
                VALUES(?,?,?,?,0,?,?) ON CONFLICT(id) DO NOTHING''', (id,scenario,actor,state,now,now))
            if cur.rowcount == 1:
                self.audit(c,id,'received',actor)
                self.audit(c,id,'synthetic_health_check_'+scenario,'policy')
                self.audit(c,id,'no_action_required' if state == 'completed' else 'approval_required','policy')
            else:
                existing = self.get(c,id,lock=True)
                if existing['scenario'] != scenario or existing['source'] != actor:
                    raise Conflict('Idempotency key already belongs to another request')
            return self.detail(c,id)

    def transition(self, id, action):
        with self.transaction() as c:
            row = self.get(c,id,lock=True)
            state, attempts = row['state'], row['attempts']
            if action in {'approve','reject'} and state != 'awaiting_approval':
                raise Conflict('Action requires an awaiting approval incident')
            if action == 'retry' and state != 'retryable':
                raise Conflict('Retry requires a previously approved failed attempt')
            if action == 'reject':
                self.audit(c,id,'approval_rejected','operator')
                state = 'rejected'
            elif action in {'approve','retry'}:
                self.audit(c,id,'approval_granted' if action=='approve' else 'retry_requested','operator')
                attempts += 1
                self.audit(c,id,'synthetic_recovery_started','worker')
                if row['scenario']=='transient' and attempts==1:
                    self.audit(c,id,'synthetic_transient_failure','worker')
                    state='retryable'
                else:
                    self.audit(c,id,'synthetic_recovery_verified','worker')
                    state='completed'
            else:
                raise ValueError('Unknown action')
            self.query(c,'UPDATE incidents SET state=?,attempts=?,updated=? WHERE id=?',(state,attempts,self.now(),id))
            return self.detail(c,id)

    def read(self,id):
        with self.transaction() as c:
            return self.detail(c,id)

    def list(self):
        with self.transaction() as c:
            return [dict(r) for r in self.query(c,'SELECT * FROM incidents ORDER BY created DESC,id DESC LIMIT 50').fetchall()]


def configured_store():
    if os.environ.get('FLOWOPS_DB_HOST'):
        from psycopg.conninfo import make_conninfo
        if os.environ['FLOWOPS_DB_HOST'] != 'db':
            raise RuntimeError('Only the lab database service is allowed')
        dsn = make_conninfo(host='db',dbname='flowops',user='flowops',password=os.environ['FLOWOPS_DB_PASSWORD'])
        return Store(dsn=dsn)
    return Store(path=os.environ['FLOWOPS_SQLITE'])
