import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from fastapi.testclient import TestClient

from flowops.api import create_app
from flowops.store import Store
from flowops.support import SupportService
from flowops.support_orders import DemoOrders
from flowops.support_tickets import (DeliveryError, TicketCapacity, TicketConflict,
                                    TicketOutbox, receipt, scoped_key)


class TicketContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "outbox.sqlite"
        self.now = [1000.0]
        self.outbox = TicketOutbox(self.path, clock=lambda: self.now[0])

    def test_atomic_create_replay_conflict_and_scope(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            tickets = list(pool.map(lambda _: self.outbox.create("north-a", "request-001", "delivery"), range(24)))
        self.assertEqual(len({ticket["id"] for ticket in tickets}), 1)
        key = tickets[0]["id"]
        self.assertIsNone(self.outbox.read("north-b", key))
        self.assertIsNone(self.outbox.read("south-a", key))
        self.assertNotEqual(self.outbox.create("south-a", "request-001", "delivery")["id"], key)
        with self.assertRaises(TicketConflict):
            self.outbox.create("north-a", "request-001", "returns")
        with self.assertRaises(ValueError):
            self.outbox.create("unknown", "request-001", "delivery")

    def test_crash_and_fenced_lease_recovery(self):
        key = self.outbox.create("north-a", "request-001", "delivery")["id"]
        claim = self.outbox.claim()
        self.assertIsNone(self.outbox.claim())
        other = TicketOutbox(self.path, clock=lambda: self.now[0])
        self.now[0] += 31
        second = other.claim()
        self.assertEqual(claim[0], second[0])
        self.assertNotEqual(claim[1], second[1])
        self.assertFalse(self.outbox.finish(claim, True))
        self.assertTrue(other.finish(second, True))
        self.assertEqual(other.read("north-a", key)["queue"], "logistics")
        self.assertIsNone(other.claim())

    def test_failure_backoff_capacity_and_terminal_review(self):
        outbox = TicketOutbox(self.path, clock=lambda: self.now[0], max_attempts=2, capacity=1)
        key = outbox.create("north-a", "request-001", "general")["id"]
        with self.assertRaises(TicketCapacity):
            outbox.create("north-a", "request-002", "general")
        def fail(_):
            raise DeliveryError("controlled")
        self.assertTrue(outbox.dispatch_one(fail))
        self.assertFalse(outbox.dispatch_one(fail))
        self.now[0] += 3
        self.assertTrue(outbox.dispatch_one(lambda _: {"bad": "receipt"}))
        self.assertEqual(outbox.read("north-a", key)["state"], "needs_review")
        self.assertIsNone(outbox.claim())

    def test_crash_on_last_attempt_is_not_reported_delivered(self):
        outbox = TicketOutbox(self.path, clock=lambda: self.now[0], max_attempts=1)
        key = outbox.create("north-a", "request-001", "general")["id"]
        claim = outbox.claim()
        self.now[0] += 31
        self.assertIsNone(outbox.claim())
        self.assertEqual(outbox.read("north-a", key)["state"], "needs_review")
        self.assertFalse(outbox.finish(claim, True))

    def test_receiver_scoped_auth_and_idempotent_destination(self):
        store = Store(path=Path(self.tmp.name) / "core.sqlite")
        keys = {"operator": "a"*64, "n8n": "b"*64, "mcp": "c"*64}
        support_key = scoped_key(keys["n8n"], "receiver")
        event = {"id": "st-" + "a"*32, "account": "north-a", "category": "returns"}
        def auth(key):
            return {"Authorization": "Bearer " + key}
        with TestClient(create_app(store, keys), base_url="http://localhost") as client:
            route = "/api/support/tickets"
            for key in keys.values():
                self.assertEqual(client.post(route, headers=auth(key), json=event).status_code, 401)
            self.assertEqual(client.post("/api/incidents", headers=auth(support_key),
                                         json={"id": "a"*32, "scenario": "healthy"}).status_code, 401)
            for invalid in ("st-" + "a"*31, "st-" + "a"*33, "ST-" + "a"*32,
                            "st-" + "g"*32, "st-" + "a"*32 + "\n", "../ticket"):
                self.assertEqual(client.post(route, headers=auth(support_key),
                                             json=event | {"id": invalid}).status_code, 422)
            first = client.post(route, headers=auth(support_key), json=event)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(first.json(), receipt(event))
            self.assertEqual(client.post(route, headers=auth(support_key), json=event).json(), first.json())
            self.assertEqual(client.post(route, headers=auth(support_key),
                                         json=event | {"category": "general"}).status_code, 409)
            self.assertEqual(client.post(route, headers=auth(support_key),
                                         json=event | {"queue": "admin"}).status_code, 422)
            self.assertEqual(client.get(route+"/"+event["id"], headers=auth(support_key)).status_code, 401)
            self.assertEqual(client.get(route+"/"+event["id"], headers=auth(keys["operator"])).json(), first.json())
        with store.transaction() as c:
            self.assertEqual(store.query(c, "SELECT COUNT(*) AS n FROM support_inbox").fetchone()["n"], 1)

    def test_chat_requires_explicit_action_and_isolates_status(self):
        def forbidden(*_):
            self.fail("Ticket data must never reach the model")
        orders = DemoOrders()
        service = SupportService(forbidden, orders=orders, tickets=self.outbox)
        guest = service.new_session()
        self.assertEqual(service.ask(guest, "request-001", "Open support ticket for delivery")["mode"],
                         "ticket_sign_in_required")
        alice = service.new_demo_session(orders.codes["north-a"])["token"]
        ben = service.new_demo_session(orders.codes["north-b"])["token"]
        result = service.ask(alice, "request-001", "Open support ticket for delivery")
        self.assertEqual(result["mode"], "ticket_accepted")
        self.assertEqual(service.ask(alice, "request-001", "Open support ticket for delivery"), result)
        key = result["ticket"]["id"]
        self.assertEqual(service.ask(ben, "request-001", "Ticket status "+key)["mode"], "ticket_denied")
        self.assertTrue(self.outbox.dispatch_one(receipt))
        status = service.ask(alice, "request-002", "Ticket status "+key)
        self.assertEqual(status["ticket"]["state"], "delivered")
        self.assertEqual(status["ticket"]["queue"], "logistics")
        restarted = TicketOutbox(self.path, clock=lambda: self.now[0])
        self.assertEqual(restarted.create("north-a", "request-001", "delivery")["id"], key)
        self.assertEqual(restarted.read("north-a", key)["state"], "delivered")
        self.assertEqual(service.ask(alice, "request-003", "Show ticket "+key)["mode"], "handoff")


    def test_workflow_bundle_is_separate_and_fixed(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
        try:
            import support_workshop as support
            import workshop
        finally:
            sys.path.pop(0)
        ids = {"workflow": "a"*16, "webhook": "b"*16, "api": "c"*16}
        tokens = {"FLOWOPS_WEBHOOK_TOKEN": "d"*64, "FLOWOPS_N8N_TOKEN": "e"*64}
        workflow, credentials = support.make_bundle(ids, tokens)
        self.assertEqual(workflow["nodes"][0]["parameters"]["path"], "flowops-support-ticket")
        self.assertEqual(workflow["nodes"][1]["parameters"]["url"], "http://core:8080/api/support/tickets")
        self.assertEqual(credentials[0]["data"]["value"], scoped_key(tokens["FLOWOPS_WEBHOOK_TOKEN"], "webhook"))
        self.assertEqual(credentials[1]["data"]["value"], "Bearer " + scoped_key(tokens["FLOWOPS_N8N_TOKEN"], "receiver"))
        self.assertNotIn(tokens["FLOWOPS_WEBHOOK_TOKEN"], str(credentials))
        self.assertNotIn(tokens["FLOWOPS_N8N_TOKEN"], str(credentials))
        with self.assertRaises(RuntimeError):
            workshop.existing_workflow(
                [{"id": "foreign", "name": "Foreign", "paths": [support.PATH]}],
                workflow, name=support.NAME, path=support.PATH)
        self.assertFalse(workshop.existing_workflow([], workflow, name=support.NAME, path=support.PATH))


if __name__ == "__main__":
    unittest.main()
