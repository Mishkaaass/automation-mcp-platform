<div align="center">

<img src="docs/assets/flowops-banner.svg" alt="FlowOps — browser, n8n, policy API, PostgreSQL and MCP" width="100%" />

# FlowOps — Automation & AI Orchestration Platform

**Receive · Decide · Approve · Execute · Verify**

An interactive, local engineering lab for safe workflow automation, browser-driven intake, restricted tool access and human-controlled recovery.

![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-policy%20API-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-persistence-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![n8n](https://img.shields.io/badge/n8n-workflows-EA4B71?style=flat-square&logo=n8n&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-475569?style=flat-square)
![Playwright](https://img.shields.io/badge/Playwright-browser-2EAD33?style=flat-square)
![License](https://img.shields.io/badge/License-MIT-64748b?style=flat-square)

[Quick start](#quick-start) · [Demo](#see-the-workflow) · [Architecture](#architecture) · [Workshop](docs/WORKSHOP.md) · [Security](docs/SECURITY.md) · [Evidence](evidence/README.md)

*Developed by Moshe Bogo*

</div>

## Why FlowOps?

Automation is easy to demonstrate and harder to trust. A repeated webhook should not create duplicate work. A tool should not approve its own action. A failed recovery should remain observable and safely retryable.

FlowOps turns these problems into an executable workshop: a browser reads a fictional service desk, an authenticated workflow submits structured incidents, a transactional API evaluates a policy, and a restricted MCP client independently reads the persisted results. An operator decides whether a simulated recovery may proceed.

**The incidents and recovery outcomes are synthetic. The browser navigation, workflow calls, database transactions, role checks, MCP protocol and audit records are real.** No external accounts, AI model or real infrastructure remediation are connected in this version.

## See the workflow

<div align="center">
<img src="evidence/browser/browser-walkthrough.gif" alt="Four actual browser captures: open ticket inbox and three ticket details" width="88%" />

<sub>Actual screenshots from the 27 December 2026 Linux acceptance run, assembled into a short slideshow. Not a continuous recording or a simulated UI rendering.</sub>
</div>

| Fictional ticket | Classification | Verified state after intake | Audit events |
|---|---|---|---:|
| SD-101 | Healthy | `completed` | 3 |
| SD-102 | Degraded | `awaiting_approval` | 3 |
| SD-103 | Transient | `awaiting_approval` | 3 |
| SD-104 | Closed | Excluded by the browser filter | — |

The operator's acceptance transcript confirms that replaying the same three requests did not alter persisted state or audit history and did not grant approval. See the [evidence ledger](evidence/README.md) for exact scope and limits.

## Architecture

```mermaid
flowchart LR
    B[Playwright: local service desk] --> W[Authenticated n8n webhook]
    W --> N[n8n HTTP request]
    N --> A[FastAPI intake and role checks]
    O[Operator dashboard] --> A
    C[MCP stdio client] --> T[Scoped MCP tools]
    T --> A
    A --> P[Transactional policy and audit]
    P --> D[(PostgreSQL / SQLite)]
    A --> O
```

```mermaid
stateDiagram-v2
    [*] --> completed: healthy / no action
    [*] --> awaiting_approval: degraded or transient
    awaiting_approval --> rejected: operator rejects
    awaiting_approval --> completed: operator approves / success
    awaiting_approval --> retryable: operator approves / transient failure
    retryable --> completed: operator retries / success
```

| Component | Responsibility |
|---|---|
| Playwright | Collect only validated open-ticket fields from a fixed loopback fixture. |
| n8n | Authenticate webhook intake and forward to the fixed policy endpoint. |
| FastAPI | Enforce input bounds, role separation and allowed operations. |
| PostgreSQL / SQLite | Persist incident identity, transitions and ordered audit history. |
| MCP | Discover three scoped stdio tools; submit and inspect, never approve. |
| Operator UI | Inspect traces and explicitly approve, reject or retry a synthetic action. |

The [source map](docs/ARCHITECTURE.md) explains the modules and trust boundaries. Recovery is an atomic simulated state change, not a durable external worker.

## Quick start

Choose native mode for the smallest experience, browser preview to watch real navigation without a database, or the Linux full stack for the integrated workshop. Linux CPython 3.14 is the locked reference for the container and hosted CI. Native Python 3.13+ uses direct requirements and is not fully release-verified. Initial downloads need approved network access. No cloud account or paid service is required.

| Environment | Native console | Browser preview | Full stack |
|---|---|---|---|
| Linux | Reference | Accepted on Ubuntu 26.04 | Original local acceptance; hardened stack passed Ubuntu 24.04 hosted CI |
| macOS | Instructions; local verification pending | Instructions; verification pending | Docker Desktop bridge design pending |
| Windows | PowerShell instructions; verification pending | Not claimed (private-state handling needs review) | Docker Desktop bridge design pending |

All commands are run from the project root. Never use the workshop on a production host or modify an existing Docker project, network, VPN or Wi-Fi configuration to run it.

### 1. Native console — no Docker

**Linux / macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/lab.py native
```

**Windows PowerShell**

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/lab.py native
```

Open [the local dashboard](http://127.0.0.1:18086/). In another terminal, run `scripts/lab.py tokens` with the same venv interpreter (`.venv/bin/python` on Linux/macOS or `.venv\Scripts\python.exe` on Windows). Copy the operator token privately to the password field. Do not share it, paste it into chat, or capture it in screenshots. Use `scripts/lab.py verify` with the same interpreter to exercise HTTP roles, state and replay; it creates fictional data. Ctrl+C stops the native server. State persists under `.lab/`.

### 2. Browser preview — watch real navigation

Linux/macOS (a supported Playwright host and graphical desktop are needed for `--headed`):

```bash
.venv/bin/python -m pip install -r requirements-browser.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/browser_workshop.py --headed
```

Use `python3 -m venv .venv` first if the virtual environment does not exist. Omit `--headed` for headless navigation. This mode needs no Docker, n8n account or token. It writes only a private batch of screenshots and a validated plan; it submits no incidents. Ubuntu 26.04 acceptance used Playwright 1.66.1, not the older unsupported 1.57.0.

### 3. Full stack — Linux reference

Prerequisites: Linux x86_64, CPython 3.14 for the locked target, an authorized local Docker Engine with Compose v2, usable private bridge networks, and the browser dependencies from step 2. Stop native mode first, because both modes use the same dashboard port. The full stack builds three checkout-local images from pinned upstream bases and locked dependencies; allow the initial package/image downloads only on an approved network. The hardened images are workshop derivatives, not vendor-certified production images.

```bash
.venv/bin/python scripts/workshop.py --build
```

For an existing stack, omit `--build`. The launcher waits for the checkout-owned services, verifies the real PostgreSQL HTTP and MCP contracts, and provisions the two scoped n8n credentials and versioned workflow. Complete the normal local n8n owner setup once if prompted; never disable login or webhook authentication. Open the [dashboard](http://127.0.0.1:18086/) and [n8n editor](http://localhost:15678/).

To watch the full browser-to-workflow pipeline, close the preceding relay terminal with Ctrl+C, then run:

```bash
.venv/bin/python scripts/browser_workshop.py --run --headed --serve
```

This resumes only the existing checkout-owned services, verifies the authenticated webhook, submits the three records, reads them through MCP and requires exact replay equality. `--serve` keeps the local interfaces accessible. On an interrupted batch, follow the [resume instructions](docs/WORKSHOP.md#browser-to-n8n-to-mcp--phase-02); do not replay a completed batch after an operator changes its state.

For access on Linux, the launcher verifies ownership and internal bridges, uses an existing loopback binding or creates a bounded local TCP relay. Stop it before rebuilding containers. It is not a general proxy or production gateway. If Docker address pools are exhausted, use only two approved unused private subnets with `scripts/lab.py network --edge-subnet ... --storage-subnet ...`; see the [security guide](docs/SECURITY.md). Never prune networks or alter the host daemon to make the lab run.

**Lifecycle:** `scripts/lab.py status` inspects, `scripts/lab.py start` starts existing containers, and `scripts/lab.py stop` stops only this checkout's project while preserving volumes. Use the project venv interpreter. Ctrl+C closes the relay, not the containers. Generated credentials, raw plans, database state and execution history are private and excluded from Git.

## Hands-on workshop

| Exercise | What to observe |
|---|---|
| Healthy incident | Completes without a recovery attempt. |
| Degraded incident | A human must approve or reject before any simulated recovery. |
| Reject | No recovery attempt is recorded. |
| Transient failure | First approved attempt becomes retryable; the same record then completes. |
| Duplicate intake | An unchanged idempotency key returns the same trace. A conflicting request is rejected. |
| Scoped MCP tools | Discover, submit and inspect; approval is not a tool, and the token cannot approve through HTTP. |
| Browser automation | Open tickets only; exact replay preserves three audit events per record. |
| Persistence | Stop and restart the owned lab and inspect the same stored incident. |

See the [step-by-step workshop](docs/WORKSHOP.md) and [Hebrew learning guide](docs/LEARN-HE.md).

## Security by design

- Separate random operator, workflow, webhook and MCP credentials, with no secrets in the versioned graph.
- Loopback-only UI access, internal Docker networks, a dedicated non-superuser PostgreSQL role, no Docker socket mount and no host shell tool.
- Bounded request bodies, strict schemas, trusted hosts, a restrictive CSP, fixed destinations and non-executable portal text.
- Database-level idempotency and transactional audit/decision state; no automatic browser or MCP approval.
- Hosted CI passed source tests, secret and dependency scans, all three image gates (zero CRITICAL and zero HIGH findings with a reported fix), and real integration. The [residual-risk review](docs/SECURITY.md#hosted-scan-results-and-residual-risk) records findings that remain; no new scan exception was added.

This is a disposable single-operator lab, not an Internet-facing, TLS/OAuth-protected, multi-tenant sandbox. See [security limitations](docs/SECURITY.md) and the [release checklist](docs/RELEASE-CHECKLIST.md).

## Verification and release status

**Hosted acceptance:** [FlowOps verification #5](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683) — 27 Dec 2026, PR head `d909c0968824`. The results below refer to that tested revision; subsequent documentation-only changes still require their own successful checks before release.

| Check | Observed result |
|---|---|
| Source and state-machine contracts | 32/32 tests passed on GitHub-hosted Linux |
| Secret, source dependency and Dockerfile scans | Passed |
| Three hardened runtime images | Built, scanned and started; exact running image IDs verified |
| Runtime image gates | 0 CRITICAL; 0 HIGH with a reported fix |
| Real PostgreSQL intake, approval, retry and replay | Passed |
| Browser → authenticated n8n → PostgreSQL → real MCP | Passed; three fictional open tickets, exact replay, no automatic approvals |
| Operator dashboard in Chromium | Login, approval, retry, mobile layout and no page errors passed |
| Runtime SBOMs and complete vulnerability reports | Generated and reviewed; residual findings documented |
| Native macOS/Windows and full Docker Desktop | Instructions only where applicable; not accepted platforms |

The earlier Linux operator runs are preserved separately in the [evidence ledger](evidence/README.md). Passing the release gates is not a vulnerability-free or production-security certification. Use synthetic data on a disposable trusted local host only. See [security boundaries and residual risk](docs/SECURITY.md) and the [release checklist](docs/RELEASE-CHECKLIST.md).

## Repository map

```text
flowops/      API, transactional store, MCP server and operator UI
scripts/      checkout launcher, workflow provisioning and browser exercises
workflows/    versioned, credential-free n8n workflow
deploy/      pinned database/n8n image recipes, initialization and CI owner overlay
tests/       state, policy, network and adapter contracts
docs/        architecture, security, workshop and release gates
evidence/    reviewed fictional browser captures and verification ledger
```

## Roadmap — deliberately separate phases

| Scope | State |
|---|---|
| Transactional API, local UI, n8n, PostgreSQL and MCP | Linux integration accepted |
| Browser-driven workflow and MCP readback | Linux integration accepted |
| Local email / mock connectors, official browser MCP integration | Planned |
| Ollama, LangGraph, model-driven agents and injection resistance | Planned |
| Temporal, Redis, durable workers and external retry reconciliation | Planned |
| OpenBao, OAuth, OpenTelemetry, Toxiproxy and failure drills | Planned |
| Hash locks, SBOM and hosted Linux verification | Passed at the tested revision; protected release and other platforms remain separate gates |

MIT covers this project's own source. Third-party software, including n8n, retains its own license. No hosted n8n service or third-party binaries are redistributed.
