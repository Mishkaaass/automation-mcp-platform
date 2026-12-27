# Architecture and source map

FlowOps has two independent ingestion paths (the authenticated n8n webhook and scoped MCP submit tool), one policy API and one transactional database. The browser exercise uses the former and verifies state through the latter's read-only tool. The operator remains responsible for approval.

| Path | Responsibility |
|---|---|
| `flowops/store.py` | Transactional incident state, unique idempotency key, ordered audit history, SQLite `BEGIN IMMEDIATE` and PostgreSQL `FOR UPDATE` on decisions. |
| `flowops/api.py` | Strict schemas, scoped bearer credentials, fixed endpoints, trusted hosts, CSP and bounded actual POST bodies. |
| `flowops/static/` | Operator console; token in page memory; text-only rendering and explicit approval/rejection/retry. |
| `workflows/` | Versioned n8n graph without credentials; forwards to the fixed internal HTTP endpoint. |
| `scripts/workshop.py` | Checkout-scoped readiness, normal owner setup and verified workflow/credential import; retains a working existing webhook. |
| `scripts/browser_workshop.py` | Fixed fictional HTTP fixture, isolated Chromium navigation, validated batch, authenticated n8n calls and exact replay. |
| `flowops/mcp_server.py`, `mcp_probe.py`, `scripts/mcp_readback.py` | Official SDK stdio tools, protocol probe and read-only batch verification. No shell, approval or remote listener. |
| `compose.yaml`, `deploy/01-app.sh` | Two internal networks, loopback host ports, dedicated PostgreSQL application role, persistent volumes and resource limits. |
| `scripts/lab.py`, `scripts/local_access.py` | Checkout-derived project identity, generated credentials and bounded Linux local access. |
| `.github/workflows/ci.yml`, `scripts/ci_runtime.py`, `deploy/ci-owner.compose.yaml` | Hosted candidate checks; scan exact image IDs, verify running IDs, provision a disposable owner only on the designated GitHub-hosted repo and run the real browser workflow. Hosted runtime and real browser integration passed in run 52102753683; see the evidence ledger. |

## State and ownership

Each operation commits its incident state and audit events in a bounded transaction. Replaying the same identity and input is harmless; conflicting input or source is rejected. Decision transitions lock the existing row so two operators cannot both approve the same pending incident. A transient failure is a recorded synthetic outcome, not a failed external call.

A real external action would require reconciliation, an idempotent outbox or durable execution design. Do not interpret a database update as proof that an external action happened.

See the [verified Linux observations](../evidence/README.md) and [security boundaries](SECURITY.md).
