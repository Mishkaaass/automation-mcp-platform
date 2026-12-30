import json
from concurrent.futures import ThreadPoolExecutor
import threading
import unittest
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from flowops.support import (ARTICLES, OllamaSelector, ProviderError, SupportError,
                             SupportService, factory, retrieve)


class SupportContracts(unittest.TestCase):
    def test_grounded_answers_and_unknown_handoff(self):
        service = SupportService()
        token = service.new_session()
        answer = service.ask(token, "request-001", "How long does express shipping take?")
        self.assertEqual(answer["mode"], "knowledge_base")
        self.assertEqual(answer["sources"][0]["id"], "shipping")
        self.assertEqual(answer["answer"], ARTICLES[0].text)
        for index, question in enumerate(("What is the capital of Mars?", "Where is my order?",
                                          "Find order #123456")):
            result = service.ask(token, f"unknown-{index}", question)
            self.assertTrue(result["handoff"])
            self.assertEqual(result["sources"], [])

    def test_session_isolation_replay_conflict_and_auth(self):
        service = SupportService()
        one, two = service.new_session(), service.new_session()
        a = service.ask(one, "same-id-001", "express shipping")
        b = service.ask(two, "same-id-001", "warranty")
        self.assertNotEqual(a, b)
        self.assertEqual(service.ask(one, "same-id-001", "express shipping"), a)
        with self.assertRaises(SupportError) as conflict:
            service.ask(one, "same-id-001", "warranty")
        self.assertEqual(conflict.exception.status, 409)
        with self.assertRaises(SupportError) as unauth:
            service.ask("invalid", "same-id-001", "shipping")
        self.assertEqual(unauth.exception.status, 401)
        self.assertEqual(service.metrics()["counters"]["answered"], 2)
        self.assertEqual(service.metrics()["counters"]["replays"], 1)

    def test_session_limits_rate_and_expiration(self):
        now = [0.0]
        service = SupportService(max_sessions=1, ttl=120, rate=1, max_turns=2, clock=lambda: now[0])
        token = service.new_session()
        with self.assertRaises(SupportError) as cap:
            service.new_session()
        self.assertEqual(cap.exception.status, 429)
        first = service.ask(token, "request-001", "shipping")
        self.assertEqual(service.ask(token, "request-001", "shipping"), first)
        with self.assertRaises(SupportError) as limited:
            service.ask(token, "request-002", "returns")
        self.assertEqual(limited.exception.status, 429)
        now[0] = 61
        service.ask(token, "request-002", "returns")
        now[0] = 122
        with self.assertRaises(SupportError) as quota:
            service.ask(token, "request-003", "warranty")
        self.assertEqual(quota.exception.status, 429)
        now[0] = 243
        self.assertNotEqual(service.new_session(), token)
        with self.assertRaises(SupportError) as expired:
            service.ask(token, "request-001", "shipping")
        self.assertEqual(expired.exception.status, 401)

    def test_model_selection_and_abstention(self):
        service = SupportService(lambda question, candidates: ["returns"])
        result = service.ask(service.new_session(), "request-001", "return and refund")
        self.assertEqual(result["mode"], "ollama")
        self.assertEqual(result["sources"], [{"id": "returns", "title": "Returns and exchanges"}])
        self.assertEqual(result["answer"], next(a.text for a in ARTICLES if a.id == "returns"))
        other = SupportService(lambda *_: [])
        self.assertTrue(other.ask(other.new_session(), "request-001", "shipping")["handoff"])

    def test_untrusted_model_output_and_circuit_breaker(self):
        calls = []
        now = [0.0]
        def bad(*_):
            calls.append(1)
            return ["untrusted-model-text"]
        service = SupportService(bad, clock=lambda: now[0])
        token = service.new_session()
        first = service.ask(token, "request-001", "shipping")
        second = service.ask(token, "request-002", "shipping")
        self.assertEqual(first["mode"], "fallback_unavailable")
        self.assertEqual(second["mode"], "fallback_circuit")
        self.assertEqual(first["answer"], ARTICLES[0].text)
        self.assertNotIn("untrusted-model-text", json.dumps(first))
        self.assertEqual(len(calls), 1)
        now[0] = 16
        self.assertEqual(service.ask(token, "request-003", "shipping")["mode"], "fallback_unavailable")
        self.assertEqual(len(calls), 2)

    def test_provider_failure_falls_back(self):
        def fail(*_):
            raise ProviderError("synthetic timeout")
        service = SupportService(fail)
        result = service.ask(service.new_session(), "request-001", "shipping")
        self.assertEqual(result["mode"], "fallback_unavailable")
        self.assertEqual(result["answer"], ARTICLES[0].text)
        self.assertEqual(service.metrics()["active_model_calls"], 0)

    def test_inflight_session_exclusion_and_model_backpressure(self):
        entered, release = threading.Event(), threading.Event()
        def slow(*_):
            entered.set()
            if not release.wait(5):
                raise ProviderError("test timeout")
            return ["shipping"]
        service = SupportService(slow, model_slots=1)
        one, two = service.new_session(), service.new_session()
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(service.ask, one, "request-001", "shipping")
            try:
                self.assertTrue(entered.wait(3))
                with self.assertRaises(SupportError) as busy:
                    service.ask(one, "request-002", "shipping")
                self.assertEqual(busy.exception.status, 409)
                self.assertEqual(service.ask(two, "request-001", "shipping")["mode"], "fallback_busy")
                self.assertEqual(service.metrics()["active_model_calls"], 1)
            finally:
                release.set()
            self.assertEqual(future.result(timeout=5)["mode"], "ollama")
        self.assertEqual(service.metrics()["active_model_calls"], 0)

    def test_100_independent_sessions_concurrent_service_calls(self):
        service = SupportService()
        sessions = [service.new_session() for _ in range(100)]
        barrier = threading.Barrier(20, timeout=15)
        def run(pair):
            index, token = pair
            barrier.wait()
            question = "shipping" if index % 2 == 0 else "warranty"
            result = service.ask(token, "request-001", question)
            self.assertEqual(result["sources"][0]["id"], question)
            self.assertEqual(service.ask(token, "request-001", question), result)
        with ThreadPoolExecutor(max_workers=20) as pool:
            list(pool.map(run, enumerate(sessions)))
        metrics = service.metrics()["counters"]
        self.assertEqual(metrics["answered"], 100)
        self.assertEqual(metrics["replays"], 100)

    def test_http_contract_and_browser_boundary(self):
        with TestClient(factory(), base_url="http://127.0.0.1:18087") as client:
            page = client.get("/")
            self.assertEqual(page.status_code, 200)
            self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
            self.assertIn("no-store", page.headers["cache-control"])
            self.assertEqual(client.get("/assets/app.js").status_code, 200)
            self.assertEqual(client.get("/docs").status_code, 404)
            self.assertEqual(client.post("/api/session", headers={"Origin": "https://example.invalid"}).status_code, 403)
            self.assertEqual(client.get("/", headers={"Host": "example.invalid"}).status_code, 400)
            created = client.post("/api/session")
            self.assertEqual(created.status_code, 201)
            auth = {"Authorization": "Bearer " + created.json()["token"]}
            data = {"request_id": "request-001", "question": "shipping"}
            self.assertEqual(client.post("/api/chat", json=data).status_code, 401)
            result = client.post("/api/chat", json=data, headers=auth)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["sources"][0]["id"], "shipping")
            self.assertEqual(client.post("/api/chat", json=data, headers=auth).json(), result.json())
            self.assertEqual(client.post("/api/chat", json=data | {"extra": 1}, headers=auth).status_code, 422)
            self.assertEqual(client.post("/api/chat", content="x" * 9000,
                                         headers=auth | {"Content-Type": "application/json"}).status_code, 413)
            self.assertEqual(client.post("/api/chat", content="bad", headers=auth).status_code, 415)
            self.assertEqual(client.post("/api/session", content="x").status_code, 400)
            self.assertNotIn(created.json()["token"], json.dumps(client.get("/api/status").json()))

    def test_local_ollama_adapter_http_contract(self):
        provider = OllamaSelector("local-model:4b")
        candidates = retrieve("shipping")
        response = MagicMock()
        response.read.return_value = json.dumps({"done": True, "message": {
            "content": json.dumps({"ids": ["shipping"]})}}).encode()
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value = response
        with patch("flowops.support.build_opener", return_value=opener):
            self.assertEqual(provider("shipping", candidates), ["shipping"])
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 8)
        payload = json.loads(request.data)
        self.assertFalse(payload["stream"])
        self.assertIn("shipping", payload["format"]["properties"]["ids"]["items"]["enum"])
        with self.assertRaises(ValueError):
            OllamaSelector("example:cloud")


if __name__ == "__main__":
    unittest.main()
