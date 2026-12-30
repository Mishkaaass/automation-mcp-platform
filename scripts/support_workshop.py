#!/usr/bin/env python3
"""Opt-in support ticket workshop on the already-owned local FlowOps stack."""
import argparse
import copy
import json
from pathlib import Path
import re
import secrets
import sys
import time
from urllib.error import HTTPError

import lab
import local_access
import workshop

sys.path.insert(0, str(lab.ROOT))
from flowops.support import PORT, OllamaSelector, SupportService, factory
from flowops.support_orders import ACCOUNTS, DemoOrders
from flowops.support_tickets import (DeliveryError, N8nDelivery, OutboxWorker, OutboxPool,
                                    TicketOutbox, WEBHOOK, receipt, scoped_key)

NAME = "FlowOps 02 - Customer support"
PATH = "flowops-support-ticket"
TEMPLATE = lab.ROOT / "workflows/02-customer-support.json"
STATEFILE = lab.STATE / "n8n-support-bootstrap.json"
IDS = ("workflow", "webhook", "api")


def make_bundle(ids, tokens):
    lab.require(set(ids) == set(IDS) and len(set(ids.values())) == 3
                and all(re.fullmatch(r"[a-f0-9]{16}", value) for value in ids.values()),
                "Invalid support workflow identifiers")
    # Derive the exact reviewed graph from the hash-checked original template.
    expected = copy.deepcopy(workshop.load_template())
    expected["name"] = NAME
    expected["nodes"][0]["parameters"]["path"] = PATH
    expected["nodes"][0]["id"] = "b08dc47f-6d56-49e5-8935-d102fc2a58c7"
    expected["nodes"][0]["webhookId"] = "6d4406d3-914c-49c5-9a69-7e4b70ae4d9b"
    expected["nodes"][1]["id"] = "6fe7a3c1-c894-4c06-8915-f93af919eb83"
    expected["nodes"][1]["name"] = "Route to support inbox"
    expected["nodes"][1]["parameters"]["url"] = "http://core:8080/api/support/tickets"
    expected["connections"]["Authenticated webhook"]["main"][0][0]["node"] = "Route to support inbox"
    workflow = json.loads(TEMPLATE.read_text())
    lab.require(workflow == expected, "Support graph differs from the reviewed contract")
    workflow["id"] = ids["workflow"]
    credentials = []
    for key, name, header, value in (
        ("webhook", "FlowOps support webhook", "X-FlowOps-Support",
         scoped_key(tokens["FLOWOPS_WEBHOOK_TOKEN"], "webhook")),
        ("api", "FlowOps support inbox only", "Authorization",
         "Bearer " + scoped_key(tokens["FLOWOPS_N8N_TOKEN"], "receiver")),
    ):
        credentials.append({"id": ids[key], "name": name, "type": "httpHeaderAuth",
                            "data": {"name": header, "value": value}})
    for node, credential in zip(workflow["nodes"], credentials):
        node["credentials"] = {"httpHeaderAuth": {"id": credential["id"], "name": credential["name"]}}
    return workflow, credentials


def managed_ids():
    lab.check_path(STATEFILE)
    if not STATEFILE.exists():
        lab.write_new(STATEFILE, json.dumps({key: secrets.token_hex(8) for key in IDS}) + "\n")
    lab.require(STATEFILE.is_file() and not STATEFILE.stat().st_mode & 0o077,
                "Unsafe support workflow state")
    return json.loads(STATEFILE.read_text())


def unauthorized_status():
    event = {"id": "st-" + secrets.token_hex(16), "account": "north-a", "category": "general"}
    try:
        lab.call(WEBHOOK, body=event)
    except HTTPError as exc:
        return exc.code
    raise RuntimeError("Support webhook accepted unauthenticated request")


def ensure_support_workflow(env, tokens):
    status = unauthorized_status()
    lab.require(status in (401, 403, 404), "Unexpected support webhook status")
    ids = managed_ids()
    workflow, credentials = make_bundle(ids, tokens)

    def exists():
        return workshop.existing_workflow(workshop.inventory(env, "workflow", ids["workflow"]),
                                          workflow, name=NAME, path=PATH)

    present = exists()
    missing = workshop.missing_credentials(workshop.inventory(env, "credentials", ids["workflow"]), credentials)
    if status in (401, 403):
        lab.require(present and not missing, "Unexpected active support webhook; refusing to change it")
        return
    if missing:
        workshop.admin(env, "sh", "-c", workshop.IMPORT, "flowops", "import:credentials", body=missing)
        lab.require(not workshop.missing_credentials(workshop.inventory(env, "credentials", ids["workflow"]), credentials),
                    "Support credential import not confirmed")
    if not present:
        workshop.admin(env, "sh", "-c", workshop.IMPORT, "flowops", "import:workflow", body=[workflow])
    lab.require(exists(), "Support workflow import not confirmed")
    workshop.admin(env, "n8n", "publish:workflow", "--id=" + ids["workflow"])
    deadline = time.monotonic() + 90
    while True:
        status = unauthorized_status()
        if status in (401, 403):
            return
        lab.require(status == 404 and time.monotonic() < deadline, "Support publication not observed")
        time.sleep(2)


def verify_browser_handoff(delivery, path, operator, media=None):
    """Exercise the same live worker and actual workflow from Chromium."""
    import threading
    import uvicorn
    from playwright.sync_api import expect, sync_playwright

    orders = DemoOrders()
    outbox = TicketOutbox(path)
    app = factory(SupportService(orders=orders, tickets=outbox))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                                          limit_concurrency=128, timeout_keep_alive=5,
                                          access_log=False, proxy_headers=False))
    thread = threading.Thread(target=server.run, daemon=True)
    with OutboxWorker(outbox, delivery):
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.05)
            lab.require(server.started, "Support browser server failed to start")
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                options = {"viewport": {"width": 1280, "height": 900}}
                if media:
                    media.mkdir(parents=True, exist_ok=True)
                    options.update(record_video_dir=str(media), record_video_size={"width": 1280, "height": 900})
                context = browser.new_context(**options)
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{PORT}/")
                expect(page.locator("#account-status")).to_have_text("Guest session")
                expect(page.locator("#ticket-actions")).to_be_hidden()
                expect(page.locator("#demo-login")).to_be_visible()
                expect(page.locator("#login")).to_be_enabled()
                page.locator("#demo-code").fill(orders.codes["north-a"])
                page.locator("#login").click()
                expect(page.locator("#account-status")).to_have_text("Signed in: North / Alice")
                expect(page.locator("#ticket-actions")).to_be_visible()
                expect(page.locator("#open-ticket")).to_be_enabled()
                page.locator("#ticket-category").select_option("warranty")
                page.locator("#open-ticket").click()
                expect(page.locator("#ticket-info")).to_have_text(
                    re.compile(r"^st-[a-f0-9]{32} · queued$"), timeout=20000)
                ticket_id = page.locator("#ticket-info").inner_text().split(" · ")[0]
                deadline = time.monotonic() + 30
                while outbox.read("north-a", ticket_id)["state"] != "delivered":
                    lab.require(time.monotonic() < deadline, "Browser ticket was not delivered")
                    time.sleep(.25)
                event = {"id": ticket_id, "account": "north-a", "category": "warranty"}
                assert lab.call(lab.API + "/api/support/tickets/" + ticket_id, operator) == receipt(event)
                expect(page.locator("#ticket-status")).to_be_enabled()
                page.locator("#ticket-status").click()
                expect(page.locator("#ticket-info")).to_have_text(ticket_id + " · delivered")
                expect(page.locator(".bubble.assistant").last).to_contain_text("technical-support")
                if media:
                    page.screenshot(path=str(media / "support-ticket-delivered.png"), full_page=True)
                    page.wait_for_timeout(1200)
                expect(page.locator("#login")).to_be_enabled()
                page.locator("#demo-code").fill(orders.codes["south-a"])
                page.locator("#login").click()
                expect(page.locator("#account-status")).to_have_text("Signed in: South / Alice")
                expect(page.locator("#ticket-status")).to_be_hidden()
                expect(page.locator("#ticket-info")).to_have_text("")
                expect(page.locator("#messages")).not_to_contain_text(ticket_id)
                expect(page.locator("#send")).to_be_enabled()
                page.locator("#question").fill("Ticket status " + ticket_id)
                page.locator("#send").click()
                expect(page.locator(".bubble.assistant").last).to_contain_text("No ticket was found")
                context.close()
                if media:
                    page.video.save_as(str(media / "support-handoff.webm"))
                browser.close()
                lab.require(not errors, "Support handoff browser reported page errors")
        finally:
            server.should_exit = True
            thread.join(timeout=15)
            lab.require(not thread.is_alive(), "Support browser server did not stop")


def verify_parallel_delivery(delivery, path, operator):
    import threading

    outbox = TicketOutbox(path)
    events = []
    for index in range(8):
        category = ("delivery", "returns", "warranty", "general")[index % 4]
        ticket = outbox.create("north-a", f"parallel-{index:03d}", category)
        events.append({"id": ticket["id"], "account": "north-a", "category": category})
    barrier = threading.Barrier(2, timeout=12)
    lock = threading.Lock()
    calls = 0

    def observed_delivery(event):
        nonlocal calls
        with lock:
            calls += 1
            first_pair = calls <= 2
        # Both worker threads must independently claim a ticket before
        # either of the first two is forwarded to the actual n8n service.
        if first_pair:
            barrier.wait()
        return delivery(event)

    with OutboxPool(outbox, observed_delivery, workers=2) as pool:
        deadline = time.monotonic() + 45
        while outbox.stats()["states"].get("delivered", 0) != len(events):
            lab.require(pool.stats()["alive"] == 2, "Parallel support worker stopped")
            lab.require(time.monotonic() < deadline, "Parallel support delivery did not complete")
            time.sleep(.2)
        assert pool.stats() == {"configured": 2, "alive": 2}
        for event in events:
            assert lab.call(lab.API + "/api/support/tickets/" + event["id"], operator) == receipt(event)
        assert outbox.stats()["states"] == {"delivered": len(events)}
    return {"workers": 2, "delivered": len(events),
            "attempts": outbox.stats()["attempts"], "parallel_claim_barrier": "passed"}


def verify(tokens, report_path=None, media=None):
    import tempfile
    from fastapi.testclient import TestClient

    delivery = N8nDelivery(scoped_key(tokens["FLOWOPS_WEBHOOK_TOKEN"], "webhook"))
    op = tokens["FLOWOPS_OPERATOR_TOKEN"]
    now = [1000.0]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "outbox.sqlite"
        outbox = TicketOutbox(path, clock=lambda: now[0])
        orders = DemoOrders()
        service = SupportService(orders=orders, tickets=outbox)
        with TestClient(factory(service), base_url=f"http://127.0.0.1:{PORT}") as client:
            def login(scope):
                response = client.post("/api/session/demo", json={"code": orders.codes[scope]})
                response.raise_for_status()
                return {"Authorization": "Bearer " + response.json()["token"]}

            def ask(auth, request_id, question):
                response = client.post("/api/chat", headers=auth,
                                       json={"request_id": request_id, "question": question})
                response.raise_for_status()
                return response.json()

            alice, ben, south = login("north-a"), login("north-b"), login("south-a")
            queued = ask(alice, "create-ticket-001", "Open support ticket for delivery")
            assert queued["mode"] == "ticket_accepted"
            assert queued["ticket"]["state"] == "queued"
            assert ask(alice, "create-ticket-001", "Open support ticket for delivery") == queued
            ticket_id = queued["ticket"]["id"]
            for auth in (ben, south):
                assert ask(auth, "denied-status-001", "Ticket status " + ticket_id)["mode"] == "ticket_denied"

            event = {"id": ticket_id, "account": "north-a", "category": "delivery"}
            # Real auth rejection at both boundaries; no request reaches the inbox.
            for url, key, header, body in (
                (WEBHOOK, tokens["FLOWOPS_WEBHOOK_TOKEN"], "X-FlowOps-Support", event),
                (lab.API + "/api/support/tickets", tokens["FLOWOPS_N8N_TOKEN"], "Authorization", event),
            ):
                try:
                    lab.call(url, key, body, header=header)
                except HTTPError as exc:
                    assert exc.code in (401, 403)
                else:
                    raise RuntimeError("Original incident capability accepted by support endpoint")
            try:
                lab.call(lab.API + "/api/support/tickets/" + ticket_id, op)
            except HTTPError as exc:
                assert exc.code == 404
            else:
                raise RuntimeError("Ticket existed before workflow delivery")

            def outage(_):
                raise DeliveryError("controlled pre-delivery outage")
            assert outbox.dispatch_one(outage)
            assert outbox.read("north-a", ticket_id)["state"] == "queued"
            now[0] += 3
            # Simulate death after real n8n/PostgreSQL commit but before local acknowledgement.
            claim = outbox.claim()
            assert claim[0] == event
            assert delivery(event) == receipt(event)
            assert lab.call(lab.API + "/api/support/tickets/" + ticket_id, op) == receipt(event)
            restarted = TicketOutbox(path, clock=lambda: now[0])
            assert restarted.claim() is None
            now[0] += 31
            assert restarted.dispatch_one(delivery)
            assert restarted.read("north-a", ticket_id)["state"] == "delivered"
            assert restarted.read("north-a", ticket_id)["attempts"] == 3
            assert not outbox.finish(claim, False), "Stale lease modified confirmed delivery"
            assert delivery(event) == receipt(event)
            assert lab.call(lab.API + "/api/support/tickets/" + ticket_id, op) == receipt(event)
            # A conflicting replay must not change the persisted destination.
            try:
                delivery(event | {"category": "returns"})
            except DeliveryError:
                pass
            else:
                raise RuntimeError("Conflicting ticket accepted")
            assert lab.call(lab.API + "/api/support/tickets/" + ticket_id, op) == receipt(event)
            final = ask(alice, "new-status-001", "Ticket status " + ticket_id)
            assert final["ticket"]["state"] == "delivered"
            assert final["ticket"]["queue"] == "logistics"
        verify_browser_handoff(delivery, Path(tmp) / "browser-outbox.sqlite", op, media)
        parallel = verify_parallel_delivery(delivery, Path(tmp) / "parallel-outbox.sqlite", op)
        report = {"support_workflow": "passed", "real_n8n_webhook": "passed",
                  "browser_to_worker_to_n8n_to_postgresql": "passed",
                  "postgresql_receipt": "passed", "cross_account_denial": "passed",
                  "pre_delivery_failure": "passed", "lost_ack_restart_reconciliation": "passed",
                  "conflicting_replay_denied": "passed", "delivery_attempts": 3,
                  "parallel_delivery": parallel,
                  "scope": "Synthetic event; controlled outage and abandoned lease; actual n8n/PostgreSQL delivery and exact replay"}
        if report_path:
            report_path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2), flush=True)


def main():
    import uvicorn
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Optional installed local Ollama model")
    parser.add_argument("--verify", action="store_true", help="Run disposable real workflow acceptance and exit")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--media", type=Path)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2,
                        help="Bounded local delivery workers (1-4, default 2)")
    args = parser.parse_args()
    env = lab.docker_env()
    tokens = lab.config()
    # Do not build, replace or start services implicitly.
    with local_access.access(env):
        ensure_support_workflow(env, tokens)
        if args.verify:
            verify(tokens, args.report, args.media)
            return
        orders = DemoOrders()
        selector = OllamaSelector(args.model) if args.model else None
        path = lab.STATE / "support-outbox.sqlite"
        lab.check_path(path)
        outbox = TicketOutbox(path)
        delivery = N8nDelivery(scoped_key(tokens["FLOWOPS_WEBHOOK_TOKEN"], "webhook"))
        for scope, code in orders.codes.items():
            print(f"{ACCOUNTS[scope].label}: {code}", flush=True)
        print(f"Support storefront: http://127.0.0.1:{PORT}/ (local synthetic accounts only)", flush=True)
        with OutboxPool(outbox, delivery, workers=args.workers) as pool:
            uvicorn.run(factory(SupportService(selector, orders=orders, tickets=outbox),
                                worker_status=pool.stats),
                        host="127.0.0.1", port=PORT, limit_concurrency=128,
                        timeout_keep_alive=5, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
