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
[![Release v1.0.0](https://img.shields.io/badge/Release-v1.0.0-238636?style=flat-square)](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0)
[![FlowOps verification](https://github.com/Mishkaaass/automation-mcp-platform/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Mishkaaass/automation-mcp-platform/actions/workflows/ci.yml)

[Quick start](#quick-start) · [Try a scenario](#try-a-scenario) · [Gallery](#see-the-workflow) · [Architecture](#architecture) · [Documentation](#documentation) · [Release](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0)

*Developed by Moshe Bogo*

</div>

## Why FlowOps?

Automation is easy to demonstrate and harder to trust. A repeated webhook should not create duplicate work. A tool should not approve its own action. A failed recovery should remain observable and safely retryable.

FlowOps turns these problems into an executable workshop: a browser reads a fictional service desk, an authenticated workflow submits structured incidents, a transactional API evaluates a policy, and a restricted MCP client independently reads the persisted results. An operator decides whether a simulated recovery may proceed.

**The incidents and recovery outcomes are synthetic. The browser navigation, workflow calls, database transactions, role checks, MCP protocol and audit records are real.** No external accounts, AI model or real infrastructure remediation are connected in the published v1.0.0 incident workshop.

## Customer support pilot — development preview

FlowOps also explores a concrete business problem: repetitive customer support for a fictional online retailer. The optional native storefront provides policy-grounded chat, isolated sessions, replay-safe requests, bounded concurrent model access, deterministic fallback and aggregate metrics.

Run it separately from the incident workshop using the existing native Python environment:

```bash
python -m flowops.support
```

Open http://127.0.0.1:18087/. The default is an offline knowledge-base baseline; it is not a model. To enable a real locally installed Ollama model, use `python -m flowops.support --model <installed-model-tag>`. Model inference, hardware throughput and production deployment are not yet accepted. The [support pilot guide](docs/SUPPORT-PILOT.md) explains the business problem, limits, tests, and 1–100-client HTTP load probe. With a fresh environment installed from both the runtime and CI locks as described in the support guide, `python -m flowops.support --orders` also enables real read-only MCP order status, using scoped synthetic accounts. The hosted integration candidate now includes a separate real MCP, Chromium and 100-client offline HTTP acceptance probe. Results must be checked at the tested revision. The optional full-stack `scripts/support_workshop.py` adds explicit customer escalation through a separate authenticated n8n workflow, durable SQLite outbox, and idempotent PostgreSQL support inbox. See the support guide for launch and acceptance instructions; no real CRM or human notification is connected. The operations candidate adds bounded local workers, aggregate Prometheus metrics, optional Grafana dashboard/alerts, a curated quality regression and a strict model-only load option. Live model and monitoring-server execution remain operator acceptance tasks.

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

<table>
<tr>
<td align="center" width="50%"><img src="evidence/browser/portal-open.png" alt="Original open-ticket inbox capture" width="100%"><br><sub>01 · Browser collects open tickets</sub></td>
<td align="center" width="50%"><img src="evidence/browser/SD-103.png" alt="Original transient incident detail capture" width="100%"><br><sub>02 · Browser reads validated ticket details</sub></td>
</tr>
</table>

These are original fixture captures from the local browser exercise, not dashboard screenshots. Open the running dashboard to interact with the persisted state.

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

### 1. Choose your operating system and experience

| Environment | Native dashboard | Browser preview | Full stack |
|---|---|---|---|
| Linux x86_64 | Reference | Accepted on Ubuntu 26.04 | Hardened stack accepted in Ubuntu 24.04 hosted CI |
| macOS | Native instructions; unverified | Instructions; unverified | Docker Desktop integration not supported in this release |
| Windows | Native PowerShell instructions; unverified | Not claimed | Docker Desktop integration not supported in this release |

**Start with the native dashboard** to learn the policy and audit history without Docker. Choose browser preview to see live navigation without writing incidents. Choose the full Linux stack to reproduce the real n8n, PostgreSQL and MCP integration.

Prerequisites: Git; CPython 3.14 for the verified Linux x86_64 lock sets (native compatibility instructions use Python 3.13+). Full stack additionally requires an authorized local Docker Engine with Compose v2 and private bridge networking. A graphical desktop is required for headed Chromium. Initial downloads need approved network access; no paid account or AI API key is required.

### 2. Clone the repository

```bash
git clone https://github.com/Mishkaaass/automation-mcp-platform.git
cd automation-mcp-platform
```

On PowerShell, the same two Git commands work. Use a new checkout on an approved development host. The published source and evidence for the original release are available at [v1.0.0](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0). All remaining commands assume the project root. Do not change system Docker, VPN or Wi-Fi configuration to run the lab.

### 3. Start the native dashboard — no Docker

**Linux x86_64 — locked Python 3.14 reference**

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r locks/source/requirements.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/lab.py native
```

**macOS — compatibility instructions, not locally accepted**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-test.txt
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python scripts/lab.py native
```

**Windows PowerShell — compatibility instructions, not locally accepted**

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-test.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/lab.py native
```

Keep the server terminal open. Continue to [sign in and try a scenario](#try-a-scenario). Native mode stores state locally in SQLite under `.lab/`; no n8n or PostgreSQL service is required. Ctrl+C stops the server without deleting state.

### 4. Browser preview — watch real navigation

Linux x86_64, CPython 3.14. Run from a fresh checkout or reuse its existing venv:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r locks/ci/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/browser_workshop.py --headed
```

On macOS (unverified), use Python 3.13+ and install `requirements-browser.txt` instead of the Linux lock set. If Chromium needs system libraries, follow the official Playwright host requirements with your administrator's approval; the launcher does not install system packages. Omit `--headed` on a headless host. Preview writes only private screenshots and a validated plan; it sends no incidents to n8n.

### 5. Full stack — Linux reference

Use the Linux prerequisites above. Stop native mode and any existing FlowOps relay first (the dashboard port is shared). From a fresh checkout, run:

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: --require-hashes -r locks/ci/requirements.txt
.venv/bin/python -m playwright install chromium
.venv/bin/python scripts/workshop.py --build
```

The launcher builds three checkout-local images from pinned upstream bases and locked dependencies. It verifies owned services, the real PostgreSQL HTTP contract and MCP tools. On first run, follow the terminal prompt to create the normal local n8n owner in [the editor](http://localhost:15678/), then return to the terminal. The launcher imports the two scoped credentials and versioned workflow; do not disable authentication. No external account is needed. Wait for `READY`, then open the [operator dashboard](http://127.0.0.1:18086/) and [n8n editor](http://localhost:15678/). The derived images are local teaching images, not vendor-certified production images.

For an existing stack, omit `--build`. To watch the browser-to-workflow pipeline, close the launcher relay with Ctrl+C, then run:

```bash
.venv/bin/python scripts/browser_workshop.py --run --headed --serve
```

Watch the browser visit the three open tickets. Then inspect the new browser-batch incidents in the dashboard: SD-101 completed, SD-102 and SD-103 awaiting approval. The replay check must preserve each record's three audit events. The launcher creates other synthetic verification incidents too; the three-ticket result refers to the browser batch, not every record in the database. `--serve` keeps local interfaces accessible. On interruption, use the [resume instructions](docs/WORKSHOP.md#browser-to-n8n-to-mcp--phase-02); do not replay a completed batch after an operator changes its state.

For Linux access, the launcher verifies ownership and internal bridges, uses an existing loopback binding or creates a bounded local TCP relay. Stop it before rebuilding containers. It is not a general proxy or production gateway. If Docker address pools are exhausted, use only two approved unused private subnets with `scripts/lab.py network --edge-subnet ... --storage-subnet ...`; see the [security guide](docs/SECURITY.md). Never prune networks or alter the host daemon to make the lab run.

### Try a scenario

**1. [Open FlowOps](http://127.0.0.1:18086/) and sign in.** In a second terminal at the project root, print the local tokens using the same interpreter:

```bash
.venv/bin/python scripts/lab.py tokens
```

On Windows use `.venv\Scripts\python.exe scripts/lab.py tokens`. Copy only the operator token privately to the dashboard's **Operator token** field and press **Connect**. Never share tokens, raw plans or screenshots containing credentials.

**2. Reproduce a failure and verified recovery.** Create a new transient incident in the dashboard and follow these controls:

| Action | Expected state | Audit events |
|---|---|---:|
| Select **03 · Transient**, then **Send incident** | `awaiting_approval` | 3 |
| **Replay same event** | Same incident, no duplicates | 3 |
| **Approve simulation** | `retryable` (first simulated attempt fails) | 6 |
| **Retry failed attempt** | `completed` | 9 |

Repeat with a healthy incident and a degraded incident. For the degraded incident choose **Reject** and inspect why no recovery is attempted. In the full stack, inspect the corresponding authenticated workflow in n8n and compare MCP readback with persisted state. The API enforces permissions independently of the dashboard; the browser and MCP cannot approve actions.

**3. Stop or resume safely.** Ctrl+C closes the native server or local relay. For the full stack only, `scripts/lab.py status`, `scripts/lab.py start`, and `scripts/lab.py stop` inspect or manage this checkout's containers while preserving volumes. Run with the same project venv interpreter. Reopen the workshop to inspect retained records. Generated credentials and database state remain private.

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

**Published release:** [v1.0.0](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0) — 27 Dec 2026, [final main acceptance](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52107530829) on `7658f956bbd7b70665070f971e7d19608a865655`. The published tag points to that verified commit. [Download verification evidence](https://github.com/Mishkaaass/automation-mcp-platform/releases/download/v1.0.0/flowops-v1.0.0-linux-amd64-verification.zip) · [Active main ruleset](https://github.com/Mishkaaass/automation-mcp-platform/rules/30629609). The results are revision-specific; later changes must pass their own required checks.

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
| Hash locks, SBOM, protected release and hosted Linux verification | Published v1.0.0; other platforms remain unverified |

## Documentation

| Guide | Purpose |
|---|---|
| [Operator workshop](docs/WORKSHOP.md) | Guided experiments, authenticated n8n, MCP and replay |
| [Architecture](docs/ARCHITECTURE.md) | Component responsibilities and source map |
| [Hebrew learning guide](docs/LEARN-HE.md) | Plain-language explanations in Hebrew |
| [Security](docs/SECURITY.md) | Trust boundaries and remaining findings |
| [Dependency policy](docs/DEPENDENCIES.md) | Image pins and integrity-locked dependencies |
| [Evidence ledger](evidence/README.md) | Original media and revision-specific acceptance |
| [Release checklist](docs/RELEASE-CHECKLIST.md) | Published release gates and future-release requirements |

## License

MIT covers this project's own source. Third-party software, including n8n, retains its own license. No hosted n8n service or third-party binaries are redistributed.
