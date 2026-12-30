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

## Demonstrate concurrency without claiming an SLA

In another terminal while the offline pilot is running:

    python scripts/support_load.py --users 20
    python scripts/support_load.py --users 100

The probe uses only loopback, creates separate sessions, releases concurrent clients together, verifies source isolation and exact replay, and prints observed success/failure counts, p50/p95 successful first-reply latency and response-mode counts. Use a fresh disposable pilot before each independent run to avoid session-capacity effects. The 100-session unit test exercises 20 concurrent service calls at a time; the HTTP probe can launch 100 simultaneous clients. These are different tests. Repeat with the model enabled to see whether responses actually use Ollama or fall back. Do not report fallback throughput as model inference throughput.

    python -m unittest discover -s tests -p test_support.py -v

Model tests inject controlled providers and mock the local HTTP adapter; they do not establish model quality or hardware throughput. Record actual model name, host, sample size, mode counts, timings and test revision before publishing any measured result. No business savings, 100-user model capacity, or production SLA is claimed. A real deployment should measure correct/grounded answer rate, handoff rate, customer satisfaction, support workload, response latency, capacity and cost.

## Trust boundaries and next steps

This pilot is single-process, loopback-only and intentionally in-memory. No authenticated customer accounts, TLS, shared durable sessions, distributed rate limits, streaming, real ticket creation, external CRM, MCP actions or n8n workflow are included. The local Ollama request has an 8-second socket timeout, not a guaranteed end-to-end deadline. Inference fallback is intentionally immediate when model slots are full; it is not a durable job queue. Browser session tokens are in page memory only. Do not enter real customer information. The pilot sends the question and selected public policy candidates to the operator-configured local Ollama server when inference is used.

Planned progression (not implemented by this pilot):

1. Add a synthetic order/customer domain with authenticated tenant and order ownership checks; expose only narrow read-only MCP tools.
2. Add an authenticated n8n escalation workflow with durable ticket creation, transactional outbox, idempotent external connector and reconciliation. Keep the existing incident workflow separate.
3. Add PostgreSQL session/event persistence, distributed rate limiting and bounded asynchronous workers; validate concurrency, restart recovery and cross-tenant isolation.
4. Add a curated evaluation set, injection/abuse drills, real browser acceptance, telemetry and measured load evidence. Expand to sales/document workflows only after customer support passes its release gates.

Before public exposure, design and verify authentication, authorization, TLS, CSRF/abuse controls, distributed state, privacy/retention, deployment resource limits, provider deadlines and monitored incident response. Never publish this local pilot as a production-ready SaaS service.
