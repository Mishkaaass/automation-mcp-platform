"""Real Redis + two separate Python gateway processes, on disposable loopback ports."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request

from flowops.support_distributed import fixture_codes, redis_client, RedisSupport
from flowops.support import SupportError, factory
from flowops.support_orders import read_order

PORTS = (18087, 18089)


def call(port, path, body=None, token=None, post=False):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(f"http://127.0.0.1:{port}{path}", data=data, headers=headers,
                      method="POST" if post or body is not None else "GET")
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=25) as response:
            return response.status, json.loads(response.read(65536))
    except HTTPError as exc:
        return exc.code, json.loads(exc.read(65536))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    secret = secrets.token_hex(32)
    namespace = "acceptance-"+secrets.token_hex(8)
    env = os.environ | {"FLOWOPS_DEMO_SECRET": secret, "FLOWOPS_REDIS_NAMESPACE": namespace}
    redis = redis_client(env["FLOWOPS_REDIS_PASSWORD"])
    assert redis.ping()
    processes = {}

    def start(port):
        process = subprocess.Popen([sys.executable, "-m", "flowops.support_distributed",
                                    "--port", str(port)], env=env)
        processes[port] = process
        deadline = time.monotonic()+15
        while process.poll() is None and time.monotonic() < deadline:
            try:
                status, info = call(port, "/api/status")
                if status == 200 and info["session_backend"] == "redis":
                    return
            except OSError:
                pass
            time.sleep(.15)
        raise RuntimeError("Replica failed to start")

    def stop(port):
        process = processes.pop(port)
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
            raise RuntimeError("Replica did not terminate cleanly")

    def ask(port, token, key, question):
        return call(port, "/api/chat", {"request_id": key, "question": question}, token)

    try:
        for port in PORTS:
            start(port)
        codes = fixture_codes(secret)
        status, login = call(PORTS[0], "/api/session/demo", {"code": codes["north-a"]})
        assert status == 201
        token = login["token"]
        status, reply = ask(PORTS[1], token, "shared-order-001", "Track order NS-1001")
        assert status == 200 and reply["mode"] == "mcp_order"
        assert ask(PORTS[0], token, "shared-order-001", "Track order NS-1001") == (200, reply)
        assert ask(PORTS[0], token, "shared-order-001", "Track order NS-1002")[0] == 409
        status, denied = ask(PORTS[0], token, "denied-order-001", "Track order NS-2001")
        assert status == 200 and denied["mode"] == "mcp_denied"
        status, south = call(PORTS[1], "/api/session/demo", {"code": codes["south-a"]})
        assert status == 201
        assert ask(PORTS[0], south["token"], "shared-order-001", "Track order NS-1001")[1]["mode"] == "mcp_denied"
        stop(PORTS[0])
        start(PORTS[0])
        assert ask(PORTS[0], token, "shared-order-001", "Track order NS-1001") == (200, reply)

        status, fresh = call(PORTS[0], "/api/session", post=True)
        assert status == 201
        for index in range(12):
            assert ask(PORTS[index%2], fresh["token"], f"quota-{index:03d}", "shipping")[0] == 200
        assert ask(PORTS[1], fresh["token"], "quota-overflow", "shipping")[0] == 429
        assert ask(PORTS[0], fresh["token"], "quota-000", "shipping")[0] == 200

        # Independent direct services prove a lease is enforced across workers.
        a = RedisSupport(redis, namespace+"-lease", secret=secret, lease=1, order_client=read_order)
        b = RedisSupport(redis, namespace+"-lease", secret=secret, lease=1, order_client=read_order)
        lease_token = a.new_session()
        entered, release = threading.Event(), threading.Event()
        original = a._answer
        def delayed(*values):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Controlled lease test timed out")
            return original(*values)
        a._answer = delayed
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(a.ask, lease_token, "lease-test-01", "shipping")
            try:
                assert entered.wait(3)
                try:
                    b.ask(lease_token, "lease-test-02", "warranty")
                except SupportError as error:
                    assert error.status == 409
                else:
                    raise RuntimeError("Shared lease did not exclude another request")
                time.sleep(1.2)
                result = b.ask(lease_token, "lease-test-01", "shipping")
                assert result["mode"] == "knowledge_base"
            finally:
                release.set()
            try:
                future.result(timeout=5)
            except SupportError as error:
                assert error.status == 503
            else:
                raise RuntimeError("Expired lease was allowed to acknowledge")
        assert b.ask(lease_token, "lease-test-01", "shipping") == result

        # Real Redis admission shared across service instances, with a controlled
        # provider. This proves bounded admission, not real LLM throughput.
        model_entered, model_release = threading.Event(), threading.Event()
        def slow_selector(question, candidates):
            model_entered.set()
            if not model_release.wait(5):
                raise RuntimeError("Controlled model admission timed out")
            return ["shipping"]
        one = RedisSupport(redis, namespace+"-model", secret=secret,
                           selector=slow_selector, model_slots=1)
        two = RedisSupport(redis, namespace+"-model", secret=secret,
                           selector=slow_selector, model_slots=1)
        ta,tb=one.new_session(),two.new_session()
        with ThreadPoolExecutor(max_workers=1) as executor:
            active=executor.submit(one.ask,ta,"model-slot-001","shipping")
            try:
                assert model_entered.wait(3)
                assert two.ask(tb,"model-slot-002","shipping")["mode"]=="fallback_busy"
                assert two.metrics()["active_model_calls"]==1
            finally:
                model_release.set()
            assert active.result(timeout=5)["mode"]=="ollama"
        assert one.metrics()["active_model_calls"]==0
        from fastapi.testclient import TestClient
        # An authentication failure against the real Redis instance must fail
        # closed, not silently create an inconsistent local session.
        invalid_client=redis_client(secrets.token_hex(32))
        try:
            unavailable=RedisSupport(invalid_client,namespace+"-fail",secret=secret)
            with TestClient(factory(unavailable),base_url="http://127.0.0.1:18087") as client:
                assert client.post("/api/session").status_code==503
                assert client.get("/api/status").status_code==503
        finally:
            invalid_client.close()
        sessions = [call(PORTS[i%2], "/api/session", post=True)[1]["token"] for i in range(100)]
        barrier = threading.Barrier(100, timeout=20)
        def user(pair):
            i, tok = pair
            question = "shipping" if i%2 == 0 else "warranty"
            barrier.wait()
            start_time = time.perf_counter()
            result = ask(PORTS[i%2], tok, "distributed-load", question)
            elapsed = (time.perf_counter()-start_time)*1000
            replay = ask(PORTS[1-i%2], tok, "distributed-load", question)
            assert result[0] == 200 and result[1]["sources"][0]["id"] == question and replay == result
            return elapsed
        with ThreadPoolExecutor(max_workers=100) as pool:
            durations = sorted(pool.map(user, enumerate(sessions)))
        report = {"replicas": 2, "shared_redis": True, "redis_version": redis.info("server")["redis_version"],
                  "restart_replay": "passed", "cross_account_denial": "passed",
                  "shared_rate_limit": "passed", "fenced_expired_lease": "passed",
                  "global_model_admission_controlled_provider": "passed", "redis_fail_closed": "passed",
                  "offline_concurrent_clients": 100, "cross_replica_replays": 100,
                  "p50_ms": round((durations[49]+durations[50])/2, 2),
                  "p95_ms": round(durations[94], 2),
                  "scope": "Two real local gateway processes; Redis shared sessions; no model inference or HA claim"}
        if args.report:
            args.report.write_text(json.dumps(report, indent=2)+"\n")
        print(json.dumps(report, indent=2), flush=True)
    finally:
        for port in list(processes):
            stop(port)
        # Delete only this acceptance run's random namespace, never FLUSHDB.
        keys = list(redis.scan_iter(match="flowops:dist:v1:"+namespace+":*"))
        for suffix in ("-lease","-model","-fail"):
            keys += list(redis.scan_iter(match="flowops:dist:v1:"+namespace+suffix+":*"))
        if keys:
            redis.delete(*keys)
        redis.close()


if __name__ == "__main__":
    main()
