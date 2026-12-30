"""Synthetic order domain, immutable account scopes and bounded real MCP lookup."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import secrets
import sys
import threading
from dataclasses import dataclass

ORDER_RE = re.compile(r"NS-[0-9]{4}")
CODE_RE = re.compile(r"[A-Za-z0-9_-]{43}")
TRACK_RE = re.compile(r"(?:track(?:\s+order)?|order\s+status)\s+(NS-[0-9]{4})[?.]?", re.I)


@dataclass(frozen=True)
class Account:
    tenant: str
    customer: str
    label: str
    example: str


ACCOUNTS = {
    "north-a": Account("north", "customer-a", "North / Alice", "NS-1001"),
    "north-b": Account("north", "customer-b", "North / Ben", "NS-1002"),
    "south-a": Account("south", "customer-a", "South / Alice", "NS-2001"),
}

# Deliberately reuse customer-a across tenants. Both tenant and customer must match.
ORDERS = {
    "NS-1001": ("north", "customer-a", "dispatched", "2 business days"),
    "NS-1002": ("north", "customer-b", "processing", "4 business days"),
    "NS-2001": ("south", "customer-a", "delivered", "already delivered"),
}


class OrderUnavailable(RuntimeError):
    pass


def owns(scope: str, order_id: str) -> bool:
    account = ACCOUNTS.get(scope)
    order = ORDERS.get(order_id)
    return bool(account and order and order[:2] == (account.tenant, account.customer))


def read_order(scope: str, order_id: str) -> dict:
    """Order-system authorization boundary; deny missing and foreign orders identically."""
    if not isinstance(order_id, str) or not ORDER_RE.fullmatch(order_id) or not owns(scope, order_id):
        return {"found": False}
    _, _, status, estimate = ORDERS[order_id]
    return {"found": True, "order_id": order_id, "status": status, "estimate": estimate}


def order_question(question: str) -> str | None:
    match = TRACK_RE.fullmatch(question.strip())
    return match.group(1).upper() if match else None


async def _mcp_lookup(scope: str, order_id: str) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "flowops.support_order_mcp"],
        env={"FLOWOPS_ORDER_SCOPE": scope},
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            inventory = await session.list_tools()
            if {tool.name for tool in inventory.tools} != {"get_order_status"}:
                raise OrderUnavailable("Unexpected tool inventory")
            result = await session.call_tool("get_order_status", {"order_id": order_id})
            if result.isError:
                raise OrderUnavailable("Order tool failed")
            value = getattr(result, "structuredContent", None)
            if value is None:
                texts = [part.text for part in result.content if part.type == "text"]
                if len(texts) != 1 or len(texts[0]) > 2048:
                    raise OrderUnavailable("Unexpected tool response")
                value = json.loads(texts[0])
            if not isinstance(value, dict):
                raise OrderUnavailable("Unexpected tool response")
            return value


def mcp_lookup(scope: str, order_id: str) -> dict:
    """Actual MCP stdio call, including tool discovery. Run only in a worker thread."""
    if scope not in ACCOUNTS:
        raise OrderUnavailable("Unknown account scope")
    try:
        return asyncio.run(asyncio.wait_for(_mcp_lookup(scope, order_id), timeout=12))
    except Exception as exc:
        # Never return subprocess errors or protocol payloads to customers.
        raise OrderUnavailable("Order system temporarily unavailable") from exc


class DemoOrders:
    """Local-only fixture identities; not real customer authentication."""
    def __init__(self, client=mcp_lookup, *, slots=2, codes=None):
        if slots < 1:
            raise ValueError("At least one order slot is required")
        self.client = client
        self.slots = threading.BoundedSemaphore(slots)
        self.codes = dict(codes) if codes is not None else {scope: secrets.token_urlsafe(32) for scope in ACCOUNTS}
        if set(self.codes) != set(ACCOUNTS) or len(set(self.codes.values())) != len(ACCOUNTS) or any(not CODE_RE.fullmatch(code) for code in self.codes.values()):
            raise ValueError("Invalid fixture codes")
        self._credentials = {self._digest(code): scope for scope, code in self.codes.items()}

    @staticmethod
    def _digest(code):
        return hashlib.sha256(code.encode()).hexdigest()

    def authenticate(self, code):
        if not isinstance(code, str) or not CODE_RE.fullmatch(code):
            return None
        return self._credentials.get(self._digest(code))

    def lookup(self, scope, order_id):
        # Gateway authorization is independent of the MCP server's second check.
        if not owns(scope, order_id):
            return {"found": False}, "mcp_denied"
        if not self.slots.acquire(blocking=False):
            return None, "mcp_busy"
        try:
            try:
                result = self.client(scope, order_id)
                # A second fixture read verifies the complete result in this bounded lab.
                # A real remote service would validate a typed response, identity and policy
                # without duplicating the remote database.
                if result != read_order(scope, order_id):
                    raise OrderUnavailable("Unexpected order result")
                return result, "mcp_order"
            except OrderUnavailable:
                return None, "mcp_unavailable"
        finally:
            self.slots.release()
