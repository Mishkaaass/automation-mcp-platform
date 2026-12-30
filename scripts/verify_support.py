"""Hosted/native acceptance: actual stdio MCP, Chromium and concurrent HTTP."""
import argparse
import http.client
import re
import json
from pathlib import Path
import subprocess
import sys
import threading
import time

import uvicorn
from playwright.sync_api import expect, sync_playwright
from flowops.support import PORT, SupportService, factory
from flowops.support_orders import DemoOrders, mcp_lookup

ROOT = Path(__file__).resolve().parents[1]
BASE = f"http://127.0.0.1:{PORT}"


def browser_acceptance(orders, media=None):
    page_errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        options = {"viewport": {"width": 1280, "height": 900}}
        if media:
            media.mkdir(parents=True, exist_ok=True)
            options.update(record_video_dir=str(media), record_video_size={"width": 1280, "height": 900})
        context = browser.new_context(**options)
        page = context.new_page()
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(BASE)
        expect(page.locator("#account-status")).to_have_text("Guest session")
        expect(page.locator("#demo-login")).to_be_visible()
        expect(page.locator("#send")).to_be_enabled()

        def ask(question, text):
            expect(page.locator("#send")).to_be_enabled()
            replies = page.locator(".bubble.assistant")
            previous_count = replies.count()
            page.locator("#question").fill(question)
            page.locator("#send").click()
            expect(replies).to_have_count(previous_count + 1, timeout=20000)
            expect(replies.last).to_contain_text(text, timeout=20000)

        ask("Track order NS-1001", "Sign in to a demo account")
        expect(page.locator("#login")).to_be_enabled()
        page.locator("#demo-code").fill(orders.codes["north-a"])
        page.locator("#login").click()
        expect(page.locator("#account-status")).to_have_text("Signed in: North / Alice")
        expect(page.locator("#track-demo")).to_be_visible()
        expect(page.locator("#track-demo")).to_be_enabled()
        replies = page.locator(".bubble.assistant")
        previous_count = replies.count()
        page.locator("#track-demo").click()
        expect(replies).to_have_count(previous_count + 1, timeout=20000)
        expect(replies.last).to_contain_text("NS-1001: dispatched", timeout=20000)
        ask("Track order NS-1002", "No order was found")
        ask("Track order NS-2001", "No order was found")
        if media:
            page.screenshot(path=str(media / "support-order-isolation.png"), full_page=True)
            page.wait_for_timeout(1200)
        expect(page.locator("#reset")).to_be_enabled()
        page.locator("#reset").click()
        expect(page.locator("#account-status")).to_have_text("Guest session")
        expect(page.locator("#messages")).not_to_contain_text("NS-1001")
        expect(page.locator("#track-demo")).to_be_hidden()
        ask("How long does express shipping take?", "Express shipping takes 1-2 business days.")
        if media:
            page.screenshot(path=str(media / "support-grounded-policy.png"), full_page=True)
            page.wait_for_timeout(1200)
        context.close()
        if media:
            page.video.save_as(str(media / "support-walkthrough.webm"))
        browser.close()
    if page_errors:
        raise RuntimeError("Browser reported page errors")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--media", type=Path)
    args = parser.parse_args()

    # Bypass the HTTP gateway to prove that the MCP server itself enforces scope.
    assert mcp_lookup("north-a", "NS-1001")["status"] == "dispatched"
    assert mcp_lookup("north-a", "NS-1002") == {"found": False}
    assert mcp_lookup("north-a", "NS-2001") == {"found": False}
    assert mcp_lookup("north-a", "NS-9999") == {"found": False}
    assert mcp_lookup("south-a", "NS-2001")["status"] == "delivered"
    print("PASS: real MCP discovery, own order, same-tenant denial, cross-tenant denial")

    orders = DemoOrders()
    app = factory(SupportService(orders=orders))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                                          limit_concurrency=128, timeout_keep_alive=5,
                                          access_log=False, proxy_headers=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(.05)
        if not server.started:
            raise RuntimeError("Could not start owned local support server")
        browser_acceptance(orders, args.media)
        print("PASS: Chromium guest, demo login, actual MCP order, ownership denial and reset")

        completed = subprocess.run([sys.executable, "scripts/support_load.py", "--users", "100"],
                                   cwd=ROOT, capture_output=True, text=True, timeout=90)
        print(completed.stdout)
        report = json.loads(completed.stdout)
        connection = http.client.HTTPConnection("127.0.0.1", PORT, timeout=5)
        try:
            connection.request("GET", "/metrics")
            response = connection.getresponse()
            assert response.status == 200
            telemetry = response.read(65536).decode()
        finally:
            connection.close()
        match = re.search(r'^flowops_support_http_requests_total\{route="chat",status="2xx"\} ([0-9]+)$',
                          telemetry, re.M)
        assert match and int(match.group(1)) >= 200
        assert 'flowops_support_http_duration_seconds_bucket{route="chat",le="+Inf"}' in telemetry
        assert "flowops_support_http_inflight 0" in telemetry
        report["telemetry"] = {"prometheus_exposition": "passed",
                               "successful_chat_requests": int(match.group(1))}
        if args.report:
            args.report.write_text(json.dumps({"browser": "passed", "real_mcp": "passed",
                                               "http_load": report}, indent=2) + "\n")
        if completed.returncode or report["successful_and_replay_verified"] != 100:
            raise RuntimeError("100-client offline HTTP contract failed")
        print("PASS: actual 100-client HTTP knowledge-base load and replay; no model inference claim")
    finally:
        server.should_exit = True
        thread.join(timeout=15)
        if thread.is_alive():
            raise RuntimeError("Owned local support server did not stop")


if __name__ == "__main__":
    main()
