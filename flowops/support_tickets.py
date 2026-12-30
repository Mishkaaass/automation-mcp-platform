"""Durable local support outbox and idempotent destination contract.

Only explicit synthetic account/category requests. No chat transcripts or PII.
The local gateway is trusted; the receiver has its own dedicated capability.
"""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from flowops.support_orders import ACCOUNTS

TICKET_RE = re.compile(r"st-[a-f0-9]{32}")
REQUEST_RE = re.compile(r"[A-Za-z0-9_-]{8,64}")
QUEUES = {"delivery": "logistics", "returns": "returns-desk",
          "warranty": "technical-support", "general": "customer-care"}
OPEN_RE = re.compile(r"open support ticket for (delivery|returns|warranty|general)", re.I)
STATUS_RE = re.compile(r"ticket status (st-[a-f0-9]{32})", re.I)
WEBHOOK = "http://127.0.0.1:15678/webhook/flowops-support-ticket"


class TicketConflict(Exception):
    pass


class TicketCapacity(Exception):
    pass


class DeliveryError(Exception):
    pass


def scoped_key(secret: str, purpose: str) -> str:
    if purpose not in {"webhook", "receiver"} or len(secret) < 32:
        raise ValueError("Invalid capability input")
    return hmac.new(secret.encode(), ("flowops/support/v1/" + purpose).encode(),
                    hashlib.sha256).hexdigest()


def payload(ticket_id, account, category):
    if (not isinstance(ticket_id, str) or not TICKET_RE.fullmatch(ticket_id)
            or not isinstance(account, str) or account not in ACCOUNTS
            or not isinstance(category, str) or category not in QUEUES):
        raise ValueError("Invalid synthetic ticket")
    return {"id": ticket_id, "account": account, "category": category}


def receipt(event):
    event = payload(event["id"], event["account"], event["category"])
    return event | {"queue": QUEUES[event["category"]], "state": "received"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class N8nDelivery:
    """Fixed loopback endpoint, no configurable destinations or response trust."""
    def __init__(self, key):
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
            raise ValueError("Invalid workflow capability")
        self.key = key

    def __call__(self, event):
        request = Request(WEBHOOK, method="POST", data=json.dumps(event).encode(),
                          headers={"Content-Type": "application/json",
                                   "X-FlowOps-Support": self.key})
        try:
            with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=8) as response:
                raw = response.read(4097)
            if len(raw) > 4096 or json.loads(raw) != receipt(event):
                raise DeliveryError("Unexpected workflow receipt")
            return json.loads(raw)
        except (OSError, ValueError, TypeError) as exc:
            raise DeliveryError("Workflow unavailable or invalid response") from exc


class TicketOutbox:
    """A local SQLite transactional outbox. Multiple claimers use fenced leases."""
    def __init__(self, path, *, clock=time.time, capacity=1000, max_attempts=6, lease=30):
        self.path = Path(path)
        self.clock = clock
        self.capacity = capacity
        self.max_attempts = max_attempts
        self.lease = lease
        if min(capacity, max_attempts, lease) < 1:
            raise ValueError("Invalid outbox limits")
        if self.path.is_symlink():
            raise RuntimeError("Linked outbox refused")
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        if (not self.path.is_file() or self.path.is_symlink()
                or (os.name == "posix" and self.path.stat().st_mode & 0o077)):
            raise RuntimeError("Outbox requires a private regular file")
        with self.tx() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS support_outbox (
                id TEXT PRIMARY KEY, account TEXT NOT NULL, request_id TEXT NOT NULL,
                category TEXT NOT NULL, state TEXT NOT NULL, attempts INTEGER NOT NULL,
                next_at REAL NOT NULL, lease_until REAL, lease_token TEXT,
                UNIQUE(account, request_id),
                CHECK(state IN ('pending','leased','delivered','needs_review')))""")

    @contextmanager
    def tx(self):
        c = sqlite3.connect(self.path, timeout=5)
        c.row_factory = sqlite3.Row
        try:
            c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def public(row):
        return {"id": row["id"], "category": row["category"],
                "state": "queued" if row["state"] in ("pending", "leased") else row["state"],
                "attempts": row["attempts"],
                "queue": QUEUES[row["category"]] if row["state"] == "delivered" else None}

    def create(self, account, request_id, category):
        if not isinstance(request_id, str) or not REQUEST_RE.fullmatch(request_id):
            raise ValueError("Invalid request ID")
        new_id = "st-" + secrets.token_hex(16)
        payload(new_id, account, category)
        with self.tx() as c:
            row = c.execute("SELECT * FROM support_outbox WHERE account=? AND request_id=?",
                            (account, request_id)).fetchone()
            if row is not None:
                if row["category"] != category:
                    raise TicketConflict("Request ID already belongs to another category")
                return self.public(row)
            if c.execute("SELECT COUNT(*) FROM support_outbox").fetchone()[0] >= self.capacity:
                raise TicketCapacity("Local outbox is full")
            c.execute("""INSERT INTO support_outbox
                (id,account,request_id,category,state,attempts,next_at)
                VALUES (?,?,?,?,'pending',0,?)""",
                      (new_id, account, request_id, category, self.clock()))
            row = c.execute("SELECT * FROM support_outbox WHERE id=?", (new_id,)).fetchone()
            return self.public(row)

    def read(self, account, ticket_id):
        if account not in ACCOUNTS or not isinstance(ticket_id, str) or not TICKET_RE.fullmatch(ticket_id):
            return None
        with self.tx() as c:
            row = c.execute("SELECT * FROM support_outbox WHERE account=? AND id=?",
                            (account, ticket_id)).fetchone()
            return self.public(row) if row is not None else None

    def stats(self):
        with self.tx() as c:
            rows = c.execute("SELECT state,COUNT(*) AS n,COALESCE(SUM(attempts),0) AS attempts FROM support_outbox GROUP BY state").fetchall()
            return {"states": {row["state"]: row["n"] for row in rows},
                    "attempts": sum(row["attempts"] for row in rows)}

    def claim(self):
        with self.tx() as c:
            now = self.clock()
            c.execute("""UPDATE support_outbox SET state='needs_review',
                lease_token=NULL,lease_until=NULL
                WHERE state='leased' AND lease_until<=? AND attempts>=?""",
                      (now, self.max_attempts))
            row = c.execute("""SELECT * FROM support_outbox
                WHERE attempts<? AND ((state='pending' AND next_at<=?)
                OR (state='leased' AND lease_until<=?))
                ORDER BY next_at,id LIMIT 1""", (self.max_attempts, now, now)).fetchone()
            if row is None:
                return None
            token = secrets.token_hex(16)
            c.execute("""UPDATE support_outbox SET state='leased',attempts=attempts+1,
                lease_token=?,lease_until=? WHERE id=?""", (token, now+self.lease, row["id"]))
            return payload(row["id"], row["account"], row["category"]), token, row["attempts"]+1

    def finish(self, claim, ok):
        event, token, attempt = claim
        state = "delivered" if ok else ("needs_review" if attempt >= self.max_attempts else "pending")
        with self.tx() as c:
            updated = c.execute("""UPDATE support_outbox SET state=?,next_at=?,
                lease_token=NULL,lease_until=NULL WHERE id=? AND state='leased' AND lease_token=?""",
                                (state, self.clock()+min(60, 2**min(attempt, 6)), event["id"], token))
            return updated.rowcount == 1

    def dispatch_one(self, deliver):
        claim = self.claim()
        if claim is None:
            return False
        event = claim[0]
        try:
            if deliver(event) != receipt(event):
                raise DeliveryError("Receipt did not match event")
        except DeliveryError:
            self.finish(claim, False)
        else:
            self.finish(claim, True)
        return True


class OutboxWorker:
    """One bounded local worker; retries survive process exit."""
    def __init__(self, outbox, deliver):
        self.outbox = outbox
        self.deliver = deliver
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.failure = None

    def run(self):
        try:
            while not self.stop.is_set():
                if not self.outbox.dispatch_one(self.deliver):
                    self.stop.wait(.5)
        except Exception as exc:
            self.failure = exc
            self.stop.set()
            # Do not log payloads or credentials. A later restart recovers leases.
            print("STOP: support outbox worker halted; inspect local state.", flush=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.thread.join(timeout=15)
        if self.thread.is_alive() or self.failure is not None:
            raise RuntimeError("Support worker did not shut down cleanly")


class OutboxPool:
    """Bounded same-host worker threads sharing one durable outbox."""
    def __init__(self, outbox, deliver, *, workers=2):
        if not 1 <= workers <= 4:
            raise ValueError("Worker count must be 1-4")
        self.workers = [OutboxWorker(outbox, deliver) for _ in range(workers)]
        self.stack = ExitStack()

    def stats(self):
        return {"configured": len(self.workers),
                "alive": sum(worker.thread.is_alive() and worker.failure is None
                             for worker in self.workers)}

    def __enter__(self):
        try:
            for worker in self.workers:
                self.stack.enter_context(worker)
        except BaseException:
            self.stack.close()
            raise
        return self

    def __exit__(self, *exc):
        for worker in self.workers:
            worker.stop.set()
        return self.stack.__exit__(*exc)
