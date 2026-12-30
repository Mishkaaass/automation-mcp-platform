"""Bounded, aggregate-only Prometheus exposition for the local support gateway."""
from collections import Counter
import threading

ROUTES = {"/api/chat": "chat", "/api/session": "session",
          "/api/session/demo": "demo_login"}
BOUNDS = (.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30)
COUNTERS = (
    "sessions_created", "session_limit", "conflicts", "replays", "session_busy",
    "rate_limited", "answered", "handoffs", "provider_failures",
    "knowledge_base", "ollama", "fallback_circuit", "fallback_busy",
    "fallback_unavailable", "handoff", "mcp_order", "mcp_denied",
    "mcp_busy", "mcp_unavailable", "mcp_sign_in_required", "ticket_accepted",
    "ticket_status", "ticket_denied", "ticket_sign_in_required",
)
STATES = ("pending", "leased", "delivered", "needs_review")


class HttpMetrics:
    def __init__(self):
        self.lock = threading.Lock()
        self.requests = Counter()
        self.buckets = Counter()
        self.seconds = Counter()
        self.active = 0

    def begin(self):
        with self.lock:
            self.active += 1

    def finish(self, route, status, elapsed):
        if route not in ROUTES.values():
            raise ValueError("Unknown metric route")
        group = str(status // 100) + "xx" if 200 <= status < 600 else "other"
        elapsed = max(0.0, elapsed)
        with self.lock:
            self.active -= 1
            self.requests[route, group] += 1
            self.seconds[route] += elapsed
            for bound in BOUNDS:
                if elapsed <= bound:
                    self.buckets[route, bound] += 1

    def render(self, service, outbox=None, workers=None):
        with self.lock:
            requests, buckets, seconds, active = (
                self.requests.copy(), self.buckets.copy(), self.seconds.copy(), self.active)
        lines = [
            "# TYPE flowops_support_http_inflight gauge",
            f"flowops_support_http_inflight {active}",
            "# TYPE flowops_support_http_requests_total counter",
        ]
        for route in ROUTES.values():
            for group in ("2xx", "3xx", "4xx", "5xx", "other"):
                lines.append(f'flowops_support_http_requests_total{{route="{route}",status="{group}"}} {requests[route, group]}')
        lines.append("# TYPE flowops_support_http_duration_seconds histogram")
        for route in ROUTES.values():
            count = sum(requests[route, group] for group in ("2xx", "3xx", "4xx", "5xx", "other"))
            for bound in BOUNDS:
                lines.append(f'flowops_support_http_duration_seconds_bucket{{route="{route}",le="{bound:g}"}} {buckets[route, bound]}')
            lines.extend([
                f'flowops_support_http_duration_seconds_bucket{{route="{route}",le="+Inf"}} {count}',
                f'flowops_support_http_duration_seconds_count{{route="{route}"}} {count}',
                f'flowops_support_http_duration_seconds_sum{{route="{route}"}} {seconds[route]:.9f}',
            ])
        lines.extend([
            "# TYPE flowops_support_sessions gauge",
            f'flowops_support_sessions {service["active_sessions"]}',
            "# TYPE flowops_support_model_inflight gauge",
            f'flowops_support_model_inflight {service["active_model_calls"]}',
            "# TYPE flowops_support_events_total counter",
        ])
        for event in COUNTERS:
            lines.append(f'flowops_support_events_total{{event="{event}"}} {service["counters"].get(event, 0)}')
        if outbox is not None:
            lines.extend(["# TYPE flowops_support_outbox_tickets gauge"] +
                         [f'flowops_support_outbox_tickets{{state="{state}"}} {outbox["states"].get(state, 0)}'
                          for state in STATES])
            lines.extend(["# TYPE flowops_support_outbox_attempts gauge",
                          f'flowops_support_outbox_attempts {outbox["attempts"]}'])
        if workers is not None:
            lines.extend(["# TYPE flowops_support_workers gauge",
                          f'flowops_support_workers{{state="configured"}} {workers["configured"]}',
                          f'flowops_support_workers{{state="alive"}} {workers["alive"]}'])
        return "\n".join(lines) + "\n"
