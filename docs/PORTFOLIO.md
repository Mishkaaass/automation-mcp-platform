# FlowOps — portfolio acceptance candidate

This is a local engineering laboratory for a fictional retailer. No real customer information, external CRM, payment initiation, public deployment or measured financial savings. The original v1.0.0 incident workshop remains available and its published evidence remains historical.

## Business outcomes and engineering contracts

| Scenario | Implemented workflow | Acceptance |
|---|---|---|
| Customer support | Public-policy evidence selection, scoped MCP order lookup, durable n8n handoff, outbox and operator review | Real browser, model, protocol, retry, replay and concurrency tests |
| Sales intake | Typed lead form, explicit qualification policy, duplicate identity protection, queue assignment | Real n8n/PostgreSQL; operator dashboard shows score and explanation |
| Invoice processing | Fixed-format synthetic invoice text, Decimal-based monetary validation, approved-vendor allowlist, mismatch review, explicit approval | Real n8n/PostgreSQL; actual browser approval and blocked invalid approval |
| Resilience | Two gateway processes use Redis for shared session admission, replay, request leases and global inference admission; local ticket worker retains durable outbox | Real Redis, cross-replica session, restart and concurrency acceptance |

The sales and invoice policies are deterministic, not model-generated financial decisions. The invoice document contract accepts fixed-format extracted text, not arbitrary PDFs, OCR, handwritten or multilingual documents. Duplicate business identities are conservatively scoped to tenant, kind and supplied reference. Operator access is global within this trusted local workshop; it is not a production tenant-administration design.

## Architecture and boundaries

```mermaid
flowchart LR
    Browser[Support browser] --> A[Gateway replica A]
    Browser --> B[Gateway replica B]
    A --> R[(Redis shared sessions)]
    B --> R
    A --> M[Local Ollama]
    B --> M
    A --> O[Scoped read-only MCP order tool]
    B --> O
    Portal[Single-host support workshop] --> Q[(Durable SQLite outbox)]
    Q --> Workers[Bounded delivery workers]
    Workers --> N[Authenticated n8n support workflow]
    Lead[Typed synthetic lead] --> I[Authenticated n8n business intake]
    Invoice[Extracted invoice text] --> I
    N --> Core[FastAPI scoped receiver]
    I --> Core
    Core --> P[(PostgreSQL)]
    Admin[Local operator dashboard] --> Core
    A --> Metrics[Aggregate metrics]
    Portal --> Metrics
    Metrics --> G[Optional Prometheus / Grafana]
```

The distributed gateway is explicitly a same-host, multiple-process reference implementation. Redis is a single primary, not a high-availability cluster, and the test uses ephemeral session storage. The gateway denies new requests if Redis cannot be reached or authenticated. A fenced lease prevents an expired request from committing a cached result. Model slot leases and a shared circuit limit admission across replicas; a trusted model runtime is assumed. A lease is not a hard operating-system cancellation deadline. The durable ticket worker remains a separate single-host service; distributed mode supports policy and read-only order requests, not ticket writes. Redis-backed session data contains request fingerprints and bounded replies, not raw question history.

## Run the existing customer-support workshop

Use the documented full Linux stack and the existing runtime/CI locked virtual environment. See [support launch instructions](SUPPORT-PILOT.md). All ports bind loopback. Do not use real customer data.

## Run sales and invoice intake

From the candidate checkout, build/start the original owned lab using its existing workshop instructions and complete the normal n8n owner setup. Stop the original terminal relay with Ctrl+C; this retains containers and volumes. Use the combined locked support environment:

    .venv-support/bin/python scripts/business_workshop.py

Three new synthetic events pass through the actual n8n webhook. Open http://127.0.0.1:18086/business and enter the original local operator token. The valid invoice requires an operator decision; the invalid one cannot be approved. The dashboard does not persist the token in browser storage.

To submit a specific sample instead:

    .venv-support/bin/python scripts/business_workshop.py --input examples/business/lead.json

Stop the relay before starting another command. Use the corresponding invoice or invoice-review JSON file for other fixtures. Exact replays and conflicting content use the same business identity contract. No payment or external sales action is implemented.

For disposable verification (the owned services must already be running):

    .venv-support/bin/python scripts/business_workshop.py --verify

## Run the distributed reference

Use a private Redis 7.2+ instance bound to loopback port 16379 with a random password and no eviction policy for this lab. The hosted gate uses a Redis 8.2.13 Alpine 3.22 derived image (digest-pinned upstream base, exact signed Alpine BusyBox package updates), subject to the same mandatory final-image vulnerability scan; the existing three-service compose stack is not changed. The Redis client has its own wheel hash lock:

    .venv-support/bin/python -m pip install --only-binary=:all: --require-hashes -r locks/redis/requirements.txt

Set these environment variables privately in both gateway shells: FLOWOPS_REDIS_PASSWORD, FLOWOPS_REDIS_NAMESPACE (a unique 8–64-character lowercase alphanumeric/hyphen namespace), and FLOWOPS_DEMO_SECRET (random shared secret of at least 32 characters). Do not put secrets in source, screenshots or shared shell history. Start one gateway per shell:

    .venv-support/bin/python -m flowops.support_distributed --port 18087 --show-codes
    .venv-support/bin/python -m flowops.support_distributed --port 18089

Both use the same fixture codes and shared session admission. Optional --model selects a previously installed local Ollama model. Do not run the ordinary support workshop on port 18087 simultaneously. To verify the reference, stop both gateway processes and run:

    .venv-support/bin/python -m scripts.verify_distributed

The verifier uses its own random namespace and owned child processes; it removes only its own acceptance keys. It checks the real Redis server, cross-replica identity, replay, restart, global quotas and fenced leases, a controlled provider admission test, fail-closed authentication and 100 concurrent offline clients.

## Actual model quality and load

Hosted integration installs the reviewed Ollama v0.40.26 Linux archive by published SHA-256, pulls the local Qwen2.5 1.5B model (Apache 2.0) and checks its reviewed digest prefix while recording the full digest. No paid inference endpoint is used. A warm-up must produce actual inference metadata. The strict 16-case synthetic regression requires the expected evidence IDs and actual model responses for positive cases. Two simultaneous model-only clients must pass; eight-client burst results separately count inference and overflow fallback. No inference performance claims until the exact run produces its report.

Local optional strict test, with the same model already installed and serving at 127.0.0.1:11434, and no other pilot on port 18087:

    .venv-support/bin/python -m scripts.verify_live_model --report live-model-acceptance.json

The small model was selected for CPU acceptance, not claimed to be the best model for real customer service. The curated English regression is not an independent evaluation set, nor proof of broad safety or accuracy.

Reviewed inputs:
- https://github.com/ollama/ollama/releases/tag/v0.40.26
- https://ollama.com/library/qwen2.5:1.5b
- https://pypi.org/project/redis/8.2.1/
- https://hub.docker.com/layers/amd64/redis/8.2-alpine/images/sha256-4bb14c07ce857ce857405c3403df345b53639b25473bb57fc909d396f10eebb9
- https://pkgs.alpinelinux.org/package/v3.22/main/x86_64/busybox
- https://pkgs.alpinelinux.org/package/v3.22/main/x86_64/busybox-binsh
- https://pkgs.alpinelinux.org/package/v3.22/main/x86_64/ssl_client

The acceptance image is built from `deploy/redis/Dockerfile`. All three affected packages must be exactly `1.37.0-r24` before the existing scanner thresholds and actual Redis test run. The base and final image IDs, installed package inventory, vulnerability report and SBOM are retained as evidence. Package installation uses Alpine's signed repository; no scanner exceptions or mutable upstream image tag are used. The final locally built image is identified by the measured image ID, not claimed to be a reproducible registry digest.

## Evidence and portfolio demo

The existing required GitHub Actions integration job now runs the original lab acceptance, the support and business browser exercises, real Redis acceptance and actual local model acceptance. The artifact flowops-runtime-evidence includes the JSON reports, actual Playwright screenshots and recordings, vulnerability reports and—if all release gates pass—a combined portfolio-demo.mp4 and SHA256SUMS. The clips record actual browser exercises, not generated UI artwork; no audio or narrated claims. Hosted CI installs FFmpeg from the Ubuntu runner's signed package repositories and runs the same packaging script on disposable synthetic media before starting the expensive integration. Only the actual acceptance recordings and reports enter the final artifact. Password fields are masked and the fixtures are synthetic. Review recordings before public reuse.

The prior verified baseline is recorded in [the evidence ledger](../evidence/README.md). New reports must be attributed to the exact successful run and are not inferred from the existence of a script.

## Release gate

- [ ] All three protected required jobs green on the exact candidate head, including the real model, Redis, business workflow and demo packaging steps.
- [ ] Review actual JSON, scanner evidence and recordings; no false model, OCR, distributed HA or production-readiness claims.
- [ ] Squash-merge through the protected main ruleset only; do not bypass failed checks.
- [ ] Verify the final main run before tagging or publishing a new stable release.

This candidate intentionally retains the original published v1.0.0 tag until the new release scope is accepted.
