# Customer support pilot — from business problem to engineering contract

## Business problem

A fictional retailer repeatedly answers delivery, return, refund and warranty questions. The goal is to reduce repetitive support work without inventing policies or exposing account data. This is an opt-in native demonstration, not a real retailer or a production deployment. The verified v1.0.0 incident workshop is unchanged.

## Run it

From the repository root, use the existing native Python environment and locked source dependencies described in the main README. Start the offline baseline:

    python -m flowops.support

Open http://127.0.0.1:18087/ in a browser. Try shipping, returns, unknown questions and multiple independent browser tabs. Each tab receives a new random bearer capability. Offline mode is lexical knowledge retrieval, not AI.

For real local model inference, independently install Ollama, start its local server on 127.0.0.1:11434 and choose a model already downloaded locally (verify with ollama list). For example, if that tag is installed:

    python -m flowops.support --model qwen3.5:4b

The model name is configurable; no model download is automatic. Do not configure a cloud-backed model or an Ollama service that forwards requests externally. The adapter uses the fixed local /api/chat endpoint and structured output; see https://docs.ollama.com/capabilities/structured-outputs. There is no paid API key requirement. A model may be too slow or unsupported on a particular host; verify the actual response mode, not merely that a model is configured.

## Track a demo order using real MCP

Use a fresh CPython 3.14 Linux x86_64 virtual environment combining the existing runtime lock (FastAPI, Uvicorn and the official MCP SDK) and CI lock (Playwright and its dependencies). The CI lock alone does not include the application or MCP server. Do not combine the source and runtime locks; they pin different httpx versions. Install Chromium only if running the browser acceptance:

    python3.14 -m venv .venv-support
    .venv-support/bin/python -m pip install --only-binary=:all: --require-hashes -r locks/runtime/requirements.txt -r locks/ci/requirements.txt
    .venv-support/bin/python -m pip check
    .venv-support/bin/python -m flowops.support --orders

The server prints three random, process-local access codes to its terminal. Copy one into the demo sign-in field. The codes select fictional accounts; they are not real credentials or production authentication. The UI provides an example order for the signed-in account. Try `Track order NS-1001`, `Track order NS-1002`, and `Track order NS-2001`. Alice in North owns only NS-1001, Ben in North owns NS-1002, Alice in South owns NS-2001. The two Alice accounts intentionally share a customer identifier across tenants.

The HTTP session fixes the account scope at sign-in. The gateway checks both tenant and customer, then discovers and calls the real MCP `get_order_status` tool over stdio. The MCP server independently checks ownership using a scope fixed by the trusted parent process, not a tool argument or a model-generated value. Missing and foreign orders produce identical denial responses. The only tool is read-only; no refunds, cancellations, arbitrary identity or shell calls. Order queries use an explicit deterministic route and are not sent to the LLM. Two simultaneous order calls are admitted; overflow gets an explicit busy response.

Run the controlled unit tests in the normal source suite. For actual protocol, browser and 100-client HTTP acceptance in the combined locked environment above:

    .venv-support/bin/python -m playwright install chromium
    .venv-support/bin/python -m scripts.verify_support

The hosted workflow prepares the same two locks in a separate temporary virtual environment, verifies imports before building the original stack, and runs the verifier with that interpreter. The verifier owns a temporary loopback service on port 18087. Stop any manually started pilot first. It tests direct MCP access (including same-tenant and cross-tenant denial), browser login/order/reset, and 100 concurrent offline policy requests with replay. It does not download or call an AI model. Run it locally or inspect the CI evidence before claiming results.

Stop with Ctrl+C. The pilot binds loopback only, on port 18087, separate from the incident dashboard on 18086. It creates no Docker services and does not change the incident database, workflow or credentials. Restarting it discards all sessions and metrics.

## What the architecture proves

| Business or engineering failure | Implemented pilot behavior | Verification |
|---|---|---|
| Unsupported question | Return a human-support instruction instead of inventing a policy | Grounded-answer and handoff tests |
| Model emits unknown evidence or fails | Validate IDs against retrieved articles; deterministic fallback; 15-second failure circuit | Invalid-output and failure tests |
| Customers compete for inference | Two model slots; overflow receives explicitly labeled knowledge-base fallback | Controlled blocking-provider test |
| Requests overlap in one chat | One in-flight turn per session; conflicting concurrent request gets 409 | Concurrent session test |
| Browser retries a request | Same session and ID and input returns the same serialized answer; changed input gets 409 | Replay and conflict tests |
| Sessions mix | Random scoped bearer capabilities; request IDs only have meaning inside their session | Independent-session and HTTP tests |
| Memory or abuse | 256 active sessions, 30-minute idle expiry, 64 unique replies and 12 new attempts/minute per session, bounded JSON input | Limits tests |
| Model tries to invent commands | Model returns only article IDs; server renders the exact public policy text; no tool execution | Evidence validation tests |

Request flow:

    Browser -> bounded FastAPI HTTP -> session admission -> lexical retrieval
                                                       -> optional local Ollama evidence selection
                                                       -> exact policy text / fallback / handoff
                              aggregate metrics <- isolated session replay cache

The model selects up to two retrieved evidence IDs; it does not generate unrestricted final text. The policy text is server-owned and the browser uses textContent, not HTML insertion. This trades conversational fluency for a smaller and testable failure surface. Retrieval relevance can still be wrong, a model can choose the wrong allowed article, and the keyword retrieval/private-query heuristics are not a comprehensive injection or PII defense. English policy questions only; turns are independent and no raw conversation context is sent across turns.

## Request human support through n8n

This is a separate opt-in workflow on the existing owned full Linux stack. Use a fresh checkout of the candidate, build/start the original lab using its documented workshop, complete normal local n8n owner setup, and stop the original terminal relay with Ctrl+C (containers and volumes remain). Then, using the combined locked virtual environment described above:

    .venv-support/bin/python scripts/support_workshop.py

The launcher verifies access to the owned services, provisions only the new fixed authenticated webhook and its scoped credentials, and opens the local storefront. It will not build or restart the Docker services, change the original workflow, overwrite credentials, or publish an edited/foreign graph. The candidate core image must already contain the support receiver.

Sign in with a printed synthetic account code. Choose a category and click Open ticket, or type the exact command Open support ticket for delivery. Check ticket status using the button or Ticket status st-... with the returned identifier. Categories delivery, returns, warranty and general map to the fixed destination queues logistics, returns-desk, technical-support and customer-care. Model outputs and free-text queries cannot create tickets. The payload contains only a generated ID, synthetic account and category; no chat text is forwarded or persisted.

The support gateway commits a local SQLite outbox row before acknowledging the ticket. A worker claims a fenced lease and posts to a separately authenticated n8n webhook; n8n forwards to the fixed core support receiver. PostgreSQL stores a unique ticket identity and verifies exact replay. Acknowledgement is accepted only if its contents match the expected receipt. A crash after remote commit but before local acknowledgement is reconciled by replaying the same event after the lease expires. Failures use bounded backoff; after six attempts the local state is needs_review, not falsely delivered. The local status survives restart; access is checked using the signed-in synthetic account. Use a new request ID to obtain fresh status, as exact request replays intentionally return the original chat response.

The local outbox is under the checkout-private .lab directory. Its capacity is bounded at 1000 rows and it is retained on normal stop. It does not automatically delete history or retry terminal needs_review rows. Stop with Ctrl+C; do not delete state to recover delivery. This is a local demonstration, not a real service desk or a complete distributed production queue.

Real integration acceptance (existing owned running lab, no other local relay):

    .venv-support/bin/python scripts/support_workshop.py --verify

The verifier uses a disposable local outbox, checks authorization and cross-account reads, simulates a failure before delivery and an abandoned lease after a real remote commit, then verifies the replayed receipt through the real n8n and PostgreSQL path. It also opens a separate ticket from Chromium, waits for the real worker, confirms the PostgreSQL receipt and checks that another tenant cannot view its status. No external ticket system or human notification is contacted.

## Demonstrate concurrency without claiming an SLA

In another terminal while the offline pilot is running:

    python scripts/support_load.py --users 20
    python scripts/support_load.py --users 100

The probe uses only loopback, creates separate sessions, releases concurrent clients together, verifies source isolation and exact replay, and prints observed success/failure counts, p50/p95 successful first-reply latency and response-mode counts. Use a fresh disposable pilot before each independent run to avoid session-capacity effects. The 100-session unit test exercises 20 concurrent service calls at a time; the HTTP probe can launch 100 simultaneous clients. These are different tests. Repeat with the model enabled to see whether responses actually use Ollama or fall back. Do not report fallback throughput as model inference throughput.

    python -m unittest discover -s tests -p test_support.py -v

Model tests inject controlled providers and mock the local HTTP adapter; they do not establish model quality or hardware throughput. Record actual model name, host, sample size, mode counts, timings and test revision before publishing any measured result. No business savings, 100-user model capacity, or production SLA is claimed. A real deployment should measure correct/grounded answer rate, handoff rate, customer satisfaction, support workload, response latency, capacity and cost.

## Operations, worker concurrency and model evaluation

The full support workshop defaults to two local delivery threads. Use the existing launcher with --workers 1 through --workers 4 to choose a bounded worker count. All workers share the same transactional local outbox, and fenced leases prevent a stale worker from acknowledging a newer claim. The acceptance gate exercises two workers with a synchronization barrier and eight synthetic tickets through the actual n8n/PostgreSQL receiver. These are same-host workers, not a distributed cluster or shared multi-process chat session store.

The loopback storefront exposes aggregate Prometheus text at http://127.0.0.1:18087/metrics. HTTP request counters use only fixed route names and status classes; histograms use fixed duration buckets. No question, account, token, ticket ID or arbitrary request path is a metric label. In full-workshop mode, outbox states, total retained attempts and live/configured worker counts are also exported. Inference and fallback counts are separate. The outbox attempts metric is a gauge over retained rows, not a process counter.

Optional monitoring on a trusted local host: if Prometheus is already installed, from the repository root start it with:

    prometheus --config.file=deploy/monitoring/prometheus.yml --web.listen-address=127.0.0.1:9090

Use a separately installed local Grafana configured to bind loopback, add the Prometheus data source http://127.0.0.1:9090, and import deploy/monitoring/grafana-dashboard.json using that data source. Alert rules cover scrape availability, needs_review, worker health and illustrative p95. No external alert delivery is configured. These configuration files do not install the monitoring servers, change the three scanned container images or expose ports. Hosted CI validates the actual metrics endpoint and worker behavior; native Prometheus/Grafana execution requires the operator's installed tools and is not claimed by that gate.

Run the curated question regression in the native Python environment:

    python -m scripts.support_eval
    python -m scripts.support_eval --model qwen3.5:4b --report local-model-eval.json

The model tag must already be installed and the local Ollama server running. Positive policy cases require the expected evidence IDs and actual model response mode; fallback does not count as model success. The test also checks abstention on private or unknown questions and containment of untrusted output. It is a small synthetic regression set, not proof of general AI accuracy or comprehensive prompt-injection resistance. A live model run is never silently substituted with the offline baseline.

With a model-enabled server, a strict two-client HTTP probe is also available:

    python scripts/support_load.py --users 2 --require-model

A larger probe without --require-model measures the combined model/fallback service, not model throughput. A strict 100-client model run is not expected to pass the current two-slot inference design.

## Trust boundaries and next steps

This pilot is single-process, loopback-only and intentionally in-memory. Optional MCP order lookup uses synthetic accounts and per-process access codes, not production authentication; the native pilot has no TLS, shared durable sessions, distributed rate limits, streaming, real external ticket creation or external CRM. The optional full-stack support workshop uses a separate synthetic n8n workflow and durable local SQLite outbox, with bounded same-host worker threads, not distributed sessions or multi-host workers. The local host is trusted; a person with shell access can run the fixture MCP server directly. Neither the fixture codes nor the scope environment variable is a cross-host security boundary. The local Ollama request has an 8-second socket timeout, not a guaranteed end-to-end deadline. Inference fallback is intentionally immediate when model slots are full; it is not a durable job queue. Browser session tokens are in page memory only. Do not enter real customer information. The pilot sends the question and selected public policy candidates to the operator-configured local Ollama server when inference is used.

Planned progression:

1. Implemented in this candidate: synthetic order/customer domain with demo login, tenant and order ownership checks, and read-only MCP. Real integration results are revision-specific.
2. Implemented in this candidate: separate authenticated n8n escalation workflow, local transactional outbox, PostgreSQL idempotent synthetic inbox and lease-based replay reconciliation. Actual external CRM and human notifications remain planned.
3. Implemented candidate: bounded same-host workers and aggregate metrics. PostgreSQL-backed chat sessions, distributed rate limiting and multi-host orchestration remain planned.
4. Implemented candidate: curated offline/strict live-model evaluation, metrics, Grafana import template and Prometheus alerts. Actual local model quality and installed monitoring-stack acceptance remain unmeasured. Expand to sales/document workflows only after customer support passes its release gates.

Before public exposure, design and verify authentication, authorization, TLS, CSRF/abuse controls, distributed state, privacy/retention, deployment resource limits, provider deadlines and monitored incident response. Never publish this local pilot as a production-ready SaaS service.


## Distributed and business portfolio extension

See [the portfolio guide](PORTFOLIO.md) for the opt-in Redis multi-process reference, lead qualification, fixed-format invoice validation, strict hosted model acceptance and actual browser recordings. The ordinary support workshop and its local ticket outbox remain supported separately. The new candidate has not replaced the historical v1.0.0 release.
