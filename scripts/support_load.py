"""Opt-in HTTP load probe against the local support pilot, never an external URL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import statistics
import threading
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "http://127.0.0.1:18087"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def call(path, *, post=False, body=None, token=None):
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(BASE + path, data=data, headers=headers, method="POST" if post else "GET")
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=30) as result:
        return json.loads(result.read(65536))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--users", type=int, default=20, choices=range(1, 101), metavar="1..100")
    parser.add_argument("--require-model", action="store_true",
                        help="Fail if any reply did not come from actual configured model inference")
    args = parser.parse_args()
    before = call("/api/status")
    if args.require_model and before["configured_mode"] != "ollama":
        raise SystemExit("Model-required probe refuses offline mode")
    if before["active_sessions"] + args.users > 256:
        raise SystemExit("Not enough session capacity; use a fresh disposable pilot process.")
    # Create isolated sessions before timing chat. Never print bearer tokens.
    sessions = [call("/api/session", post=True)["token"] for _ in range(args.users)]
    barrier = threading.Barrier(args.users, timeout=20)

    def run(pair):
        index, token = pair
        question = "express shipping" if index % 2 == 0 else "warranty"
        expected = "shipping" if index % 2 == 0 else "warranty"
        payload = {"request_id": "load-probe-001", "question": question}
        barrier.wait()
        start = time.perf_counter()
        try:
            answer = call("/api/chat", post=True, body=payload, token=token)
            elapsed = (time.perf_counter() - start) * 1000
            replay = call("/api/chat", post=True, body=payload, token=token)
            valid = expected in {source["id"] for source in answer["sources"]} and replay == answer
            if args.require_model:
                valid = valid and answer["mode"] == "ollama"
            return {"ok": valid, "ms": elapsed, "mode": answer["mode"]}
        except (OSError, HTTPError, ValueError, KeyError) as error:
            return {"ok": False, "ms": (time.perf_counter() - start) * 1000,
                    "mode": "HTTP " + str(error.code) if isinstance(error, HTTPError) else type(error).__name__}

    with ThreadPoolExecutor(max_workers=args.users) as pool:
        rows = list(pool.map(run, enumerate(sessions)))
    latencies = sorted(row["ms"] for row in rows if row["ok"])
    modes = {}
    for row in rows:
        modes[row["mode"]] = modes.get(row["mode"], 0) + 1
    report = {
        "configured_mode": before["configured_mode"], "require_model": args.require_model,
        "concurrent_clients": args.users,
        "successful_and_replay_verified": len(latencies), "failed": args.users - len(latencies),
        "error_rate_pct": round(100 * (args.users - len(latencies)) / args.users, 2),
        "successful_first_reply_p50_ms": round(statistics.median(latencies), 2) if latencies else None,
        "successful_first_reply_p95_ms": round(latencies[math.ceil(.95 * len(latencies)) - 1], 2) if latencies else None,
        "response_modes": modes, "after": call("/api/status"),
        "scope": "One concurrent first message per isolated local session, then exact replay. No production SLA or model throughput claim.",
    }
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if len(latencies) == args.users else 1)


if __name__ == "__main__":
    main()
