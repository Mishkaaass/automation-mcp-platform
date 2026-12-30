"""Synthetic sales qualification and invoice-text processing.

Deterministic policy, typed inputs, no autonomous financial or CRM writes.
"""
from __future__ import annotations

from decimal import Decimal
import hashlib
import hmac
import json
import re
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from flowops.store import Conflict, Missing

ID_PATTERN = r"^[a-f0-9]{32}$"
REF_PATTERN = r"^[A-Z0-9][A-Z0-9-]{2,39}$"
TENANT = Literal["north", "south"]
MONEY = re.compile(r"(?:0|[1-9][0-9]{0,6})\.[0-9]{2}")
VENDORS = {"north": {"VENDOR-ALPHA", "VENDOR-BETA"}, "south": {"VENDOR-GAMMA"}}
INVOICE_FIELDS = ("Vendor", "Invoice", "Currency", "Subtotal", "Tax", "Total")


class Lead(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["lead"]
    id: str = Field(pattern=ID_PATTERN, min_length=32, max_length=32)
    tenant: TENANT
    ref: str = Field(pattern=REF_PATTERN, min_length=3, max_length=40)
    company: str = Field(pattern=REF_PATTERN, min_length=3, max_length=40)
    need: Literal["automation", "integration", "research"]
    budget: Literal["unknown", "small", "medium", "large"]
    timeline: Literal["this_month", "this_quarter", "later"]


class Invoice(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["invoice"]
    id: str = Field(pattern=ID_PATTERN, min_length=32, max_length=32)
    tenant: TENANT
    ref: str = Field(pattern=REF_PATTERN, min_length=3, max_length=40)
    document: str = Field(min_length=1, max_length=1200)


BusinessEvent = Annotated[Lead | Invoice, Field(discriminator="kind")]
ADAPTER = TypeAdapter(BusinessEvent)


class BusinessDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["approve", "reject"]


def business_key(secret, purpose):
    if purpose not in {"webhook", "receiver"} or len(secret) < 32:
        raise ValueError("Invalid business capability input")
    return hmac.new(secret.encode(), ("flowops/business/v1/"+purpose).encode(),
                    hashlib.sha256).hexdigest()


def classify_lead(event):
    components = {
        "need": {"automation": 40, "integration": 35, "research": 10}[event.need],
        "budget": {"unknown": 0, "small": 10, "medium": 20, "large": 30}[event.budget],
        "timeline": {"this_month": 30, "this_quarter": 20, "later": 5}[event.timeline],
    }
    score = sum(components.values())
    queue = "sales-qualified" if score >= 70 else "sales-nurture"
    return "routed", {"company": event.company, "score": score, "components": components,
                      "queue": queue, "policy": "synthetic-lead-v1"}


def parse_invoice(event):
    values = {}
    flags = []
    # The accepted document format is deliberately narrow and reproducible.
    # Duplicate fields, unsupported currencies and unrecognized lines are not guessed.
    for line in event.document.splitlines():
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        name, value = name.strip(), value.strip()
        if not sep or name not in INVOICE_FIELDS or name in values or not value:
            flags.append("unrecognized_or_duplicate_field")
            continue
        values[name] = value
    if set(values) != set(INVOICE_FIELDS):
        flags.append("missing_field")
    vendor = values.get("Vendor", "")
    number = values.get("Invoice", "")
    currency = values.get("Currency", "")
    if vendor not in VENDORS[event.tenant]:
        flags.append("vendor_not_allowlisted")
    if number != event.ref:
        flags.append("invoice_reference_mismatch")
    if currency not in ("USD", "EUR", "ILS"):
        flags.append("unsupported_currency")
    cents = {}
    for name in ("Subtotal", "Tax", "Total"):
        value = values.get(name, "")
        if not MONEY.fullmatch(value):
            flags.append("invalid_money")
        else:
            cents[name.lower()] = int(Decimal(value)*100)
    if len(cents) == 3 and cents["subtotal"] + cents["tax"] != cents["total"]:
        flags.append("total_mismatch")
    flags = sorted(set(flags))
    # Only allowlisted structured fields are returned, never raw document text.
    result = {"vendor": vendor if vendor in VENDORS[event.tenant] else None,
              "invoice": event.ref, "currency": currency if currency in ("USD","EUR","ILS") else None,
              "amounts_minor": cents, "flags": flags, "queue": "accounts-payable",
              "policy": "synthetic-invoice-v1"}
    return ("needs_review" if flags else "awaiting_approval"), result


def normalize(event):
    state, result = classify_lead(event) if event.kind == "lead" else parse_invoice(event)
    # The trusted business identity is tenant + kind + external reference.
    # Identical content under a different transport ID is still a duplicate.
    body = event.model_dump(exclude={"id"})
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return state, result, hashlib.sha256(canonical.encode()).hexdigest()


class BusinessInbox:
    def __init__(self, store):
        self.store = store

    def initialize(self, c):
        q = self.store.query
        q(c, """CREATE TABLE IF NOT EXISTS business_inbox (
            id TEXT PRIMARY KEY, tenant TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL,
            fingerprint TEXT NOT NULL, state TEXT NOT NULL, result TEXT NOT NULL,
            created TEXT NOT NULL, updated TEXT NOT NULL,
            UNIQUE(tenant,kind,ref),
            CHECK(kind IN ('lead','invoice')),
            CHECK(state IN ('routed','awaiting_approval','needs_review','approved','rejected')))""")
        q(c, """CREATE TABLE IF NOT EXISTS business_requests (
            id TEXT PRIMARY KEY, record_id TEXT NOT NULL REFERENCES business_inbox(id),
            fingerprint TEXT NOT NULL)""")
        q(c, """CREATE TABLE IF NOT EXISTS business_audit (
            record_id TEXT NOT NULL REFERENCES business_inbox(id), seq INTEGER NOT NULL,
            event TEXT NOT NULL, actor TEXT NOT NULL, at TEXT NOT NULL,
            PRIMARY KEY(record_id,seq))""")

    def detail(self, c, row):
        data = dict(row)
        data.pop("fingerprint")
        data["result"] = json.loads(data["result"])
        data["audit"] = [dict(r) for r in self.store.query(
            c, "SELECT seq,event,actor,at FROM business_audit WHERE record_id=? ORDER BY seq",
            (data["id"],)).fetchall()]
        return data

    def event(self, c, key, event, actor):
        q = self.store.query
        seq = q(c, "SELECT COALESCE(MAX(seq),0)+1 AS n FROM business_audit WHERE record_id=?",
                (key,)).fetchone()["n"]
        q(c, "INSERT INTO business_audit VALUES (?,?,?,?,?)",
          (key,seq,event,actor,self.store.now()))

    def ingest(self, event, actor):
        if actor != "business_n8n":
            raise ValueError("Only the scoped business workflow may ingest")
        state, result, fingerprint = normalize(event)
        q = self.store.query
        with self.store.transaction() as c:
            previous = q(c, "SELECT * FROM business_requests WHERE id=?", (event.id,)).fetchone()
            if previous is not None:
                if previous["fingerprint"] != fingerprint:
                    raise Conflict("Business request ID conflicts with existing content")
                sql = "SELECT * FROM business_inbox WHERE id=?"+(" FOR UPDATE" if self.store.dsn else "")
                row = q(c, sql, (previous["record_id"],)).fetchone()
                return self.detail(c,row)
            now = self.store.now()
            inserted = q(c, """INSERT INTO business_inbox
                (id,tenant,kind,ref,fingerprint,state,result,created,updated)
                VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                         (event.id,event.tenant,event.kind,event.ref,fingerprint,state,
                          json.dumps(result,sort_keys=True),now,now)).rowcount == 1
            row = q(c, "SELECT * FROM business_inbox WHERE tenant=? AND kind=? AND ref=?",
                    (event.tenant,event.kind,event.ref)).fetchone()
            if row is None or row["fingerprint"] != fingerprint:
                raise Conflict("Business identity conflicts with existing content")
            if inserted:
                self.event(c,row["id"],"received",actor)
                self.event(c,row["id"],state,"policy")
            q(c, "INSERT INTO business_requests VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
              (event.id,row["id"],fingerprint))
            claimed = q(c, "SELECT * FROM business_requests WHERE id=?", (event.id,)).fetchone()
            if claimed["record_id"] != row["id"] or claimed["fingerprint"] != fingerprint:
                raise Conflict("Business request ID conflicts with existing content")
            # Read under the record lock so replay and decision have a stable audit view.
            sql = "SELECT * FROM business_inbox WHERE id=?"+(" FOR UPDATE" if self.store.dsn else "")
            row = q(c,sql,(row["id"],)).fetchone()
            return self.detail(c,row)

    def read(self, key):
        with self.store.transaction() as c:
            sql = "SELECT * FROM business_inbox WHERE id=?"+(" FOR UPDATE" if self.store.dsn else "")
            row = self.store.query(c,sql,(key,)).fetchone()
            if row is None:
                raise Missing("Business record not found")
            return self.detail(c,row)

    def list(self):
        with self.store.transaction() as c:
            sql = "SELECT * FROM business_inbox ORDER BY created DESC,id DESC LIMIT 50"+(" FOR UPDATE" if self.store.dsn else "")
            rows = self.store.query(c,sql).fetchall()
            return [self.detail(c,row) for row in rows]

    def decide(self, key, action):
        if action not in ("approve","reject"):
            raise ValueError("Unknown action")
        with self.store.transaction() as c:
            q = self.store.query
            sql = "SELECT * FROM business_inbox WHERE id=?"+(" FOR UPDATE" if self.store.dsn else "")
            row = q(c,sql,(key,)).fetchone()
            if row is None:
                raise Missing("Business record not found")
            if row["kind"] != "invoice" or row["state"] not in ("awaiting_approval","needs_review"):
                raise Conflict("Record is not awaiting an invoice decision")
            if action == "approve" and row["state"] != "awaiting_approval":
                raise Conflict("Invoice with validation flags cannot be approved")
            state = "approved" if action == "approve" else "rejected"
            q(c,"UPDATE business_inbox SET state=?,updated=? WHERE id=?",(state,self.store.now(),key))
            self.event(c,key,state,"operator")
            return self.detail(c,q(c,"SELECT * FROM business_inbox WHERE id=?",(key,)).fetchone())
