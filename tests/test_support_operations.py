import tempfile
import threading
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from flowops.support import SupportService, factory
from flowops.support_observability import HttpMetrics
from flowops.support_tickets import TicketOutbox, OutboxPool, receipt
from scripts.support_eval import evaluate


class OperationsContracts(unittest.TestCase):
    def test_http_metrics_bounded_labels_and_privacy(self):
        service = SupportService()
        with TestClient(factory(service), base_url="http://127.0.0.1:18087") as client:
            token = client.post("/api/session").json()["token"]
            auth = {"Authorization": "Bearer " + token}
            client.post("/api/chat", headers=auth,
                        json={"request_id": "metrics-001", "question": "shipping"})
            client.post("/api/chat", json={"request_id": "metrics-002", "question": "private-marker"})
            client.get("/arbitrary-private-path")
            result = client.get("/metrics")
            self.assertEqual(result.status_code, 200)
            self.assertIn("text/plain", result.headers["content-type"])
            self.assertIn('flowops_support_http_requests_total{route="chat",status="2xx"} 1', result.text)
            self.assertIn('flowops_support_http_requests_total{route="chat",status="4xx"} 1', result.text)
            self.assertIn('flowops_support_http_duration_seconds_count{route="chat"} 2', result.text)
            self.assertIn('flowops_support_http_duration_seconds_bucket{route="chat",le="+Inf"} 2', result.text)
            self.assertIn("flowops_support_http_inflight 0", result.text)
            for secret in (token, "metrics-001", "private-marker", "arbitrary-private-path"):
                self.assertNotIn(secret, result.text)
            self.assertEqual(client.get("/metrics").text, result.text)

    def test_histogram_and_fixed_outbox_gauges(self):
        metrics = HttpMetrics()
        metrics.begin()
        metrics.finish("chat", 200, .07)
        snapshot = {"active_sessions": 1, "active_model_calls": 0, "counters": {"unknown-private-label": 9}}
        body = metrics.render(snapshot, {"states": {"pending": 2}, "attempts": 3},
                              {"configured": 2, "alive": 1})
        self.assertIn('flowops_support_http_duration_seconds_bucket{route="chat",le="0.05"} 0', body)
        self.assertIn('flowops_support_http_duration_seconds_bucket{route="chat",le="0.1"} 1', body)
        self.assertIn('flowops_support_outbox_tickets{state="pending"} 2', body)
        self.assertIn('flowops_support_workers{state="alive"} 1', body)
        self.assertNotIn("unknown-private-label", body)

    def test_parallel_workers_and_aggregate_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            outbox = TicketOutbox(Path(tmp)/"outbox.sqlite")
            ids = [outbox.create("north-a", f"request-{i:03}", "delivery")["id"] for i in range(6)]
            lock = threading.Lock()
            seen = []
            barrier = threading.Barrier(2, timeout=5)

            def deliver(event):
                with lock:
                    seen.append(event["id"])
                    pair = len(seen) <= 2
                if pair:
                    barrier.wait()
                return receipt(event)

            with OutboxPool(outbox, deliver, workers=2) as pool:
                deadline = time.monotonic() + 8
                while outbox.stats()["states"].get("delivered", 0) != 6:
                    self.assertLess(time.monotonic(), deadline)
                    self.assertEqual(pool.stats()["alive"], 2)
                    time.sleep(.02)
                self.assertEqual(outbox.stats(), {"states": {"delivered": 6}, "attempts": 6})
                self.assertCountEqual(seen, ids)
                service = SupportService(tickets=outbox)
                with TestClient(factory(service, worker_status=pool.stats),
                                base_url="http://127.0.0.1:18087") as client:
                    result = client.get("/metrics").text
                    self.assertIn('flowops_support_workers{state="alive"} 2', result)
                    self.assertIn('flowops_support_outbox_tickets{state="delivered"} 6', result)
            self.assertEqual(pool.stats()["alive"], 0)

    def test_offline_curated_regression_and_strict_model_failure(self):
        offline = evaluate()
        self.assertEqual(offline["passed"], offline["cases"], offline["results"])
        self.assertEqual(offline["model_replies"], 0)
        from flowops.support import ProviderError
        def unavailable(*_):
            raise ProviderError("controlled")
        report = evaluate(unavailable)
        self.assertLess(report["passed"], report["cases"])
        self.assertEqual(report["model_replies"], 0)
        self.assertTrue(any(row["mode"].startswith("fallback_") for row in report["results"]))


if __name__ == "__main__":
    unittest.main()
