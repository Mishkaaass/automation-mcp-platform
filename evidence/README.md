# Verification ledger

This ledger distinguishes observed runtime acceptance, authoring checks and configured but unrun checks. Synthetic incidents are not production data. No credential, raw batch JSON, database file or n8n execution history is published.

## Operator Linux acceptance — 27 December 2026

Source: the operator's terminal transcript accompanying the original review package. This is reported local acceptance, not independent hosted CI or a signed machine attestation.

- Ubuntu 26.04 x86-64, Python 3.14 virtual environment, Playwright 1.66.1 and Chrome for Testing 161.0.8219.4; the Chromium smoke test passed.
- All 25 original unit/contract tests passed. Both loopback interfaces returned HTTP 200.
- Chromium extracted three open fictional tickets; the closed ticket was excluded.
- The authenticated real n8n webhook reached the HTTP policy API; independent readback confirmed durable PostgreSQL state. The already-working authenticated workflow was retained.
- A real MCP stdio readback verified the three incident results. Replaying the exact payloads left state and audit events unchanged. No approvals were granted by the batch.

| Ticket | State after intake | Audit events |
|---|---|---:|
| SD-101 | completed | 3 |
| SD-102 | awaiting_approval | 3 |
| SD-103 | awaiting_approval | 3 |

### Original screenshots

The four PNGs are unchanged captures supplied with the review package. They contain only the fictional service-desk fixture. The GIF is an edited crop/resize slideshow of these same captures, not a continuous recording, not a fabricated UI and not proof of server-side results.

- [Open inbox](browser/portal-open.png)
- [Healthy ticket](browser/SD-101.png)
- [Degraded ticket](browser/SD-102.png)
- [Transient ticket](browser/SD-103.png)
- [Screenshot slideshow](browser/browser-walkthrough.gif)

## Post-review source checks

The authoring environment uses Python 3.13.5 and the original direct test requirements. All 27 unit/contract tests passed after adding actual-body-length enforcement and hosted-CI owner-overlay isolation. These checks do not rerun the changed container or the hosted owner setup. The authoring environment lacks Docker, the PostgreSQL driver and MCP SDK, and its earlier browser navigation was blocked by policy; no bypass attempted.

## Post-review operator Linux acceptance — 27 December 2026

Source: operator terminal transcript after applying the 50-file reviewed upgrade. This is reported local acceptance, not a signed attestation or a hosted result.

- All 27 unit/contract tests passed, with no broken installed requirements.
- Only the owned core was rebuilt; all three services became healthy. An initial occupied local relay port was resolved by closing the prior session; the subsequent complete run passed.
- Real PostgreSQL HTTP policy contract, MCP stdio discovery/submit/replay/read and denial of unknown approval tool, and authenticated n8n webhook all passed.
- Actual Chromium operator login, replay, approval, transient failure, retry and mobile layout passed with no page errors.
- The second browser batch again extracted exactly three fictional open tickets and excluded the closed ticket. All three states and audit counts matched the table above. Exact replay was unchanged and no browser approvals were granted.
- The local relay closed at exit. This verifies the reviewed source before the later digest/lock candidate changes; it does not certify the new locked build or hosted configuration.

## Hosted hardened runtime — 27 December 2026

- [FlowOps verification #5](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683): all three jobs passed for PR #1 head `d909c0968824b612e23a62d1f50ef49eba9c00a9`.
- The checkout merge SHA recorded in `image-identities.json` is `e24961338d77d30a756a07c32fb315830c157181`. The three image IDs were scanned before startup and the running IDs were compared with those scanned.
- Source contracts: 32/32 tests, locked dependency installation, syntax and exact tracked allowlist checks. Secret and source security gates passed.
- Clean PostgreSQL, core and n8n builds, actual PostgreSQL HTTP policy acceptance, scoped MCP stdio discovery/submit/replay/read, and denial of the approval tool passed.
- The actual Chromium browser extracted exactly three open tickets and excluded the closed ticket. A fresh, disposable n8n owner was provisioned; the two scoped credentials and managed authenticated workflow were imported and published. The unauthenticated webhook was denied; replay did not duplicate persisted data.
- The three browser incidents finished in the same states and with the same three audit events per record as the local acceptance table. MCP readback confirmed exact replay and no browser approvals.
- Real Chromium dashboard login, replay, approval, transient failure, retry, mobile layout and no page errors passed. The published PNG/GIF captures above remain the original local evidence, not captures from this hosted job.

### Exact scanned images and reports

| Image | Docker config ID | CycloneDX 1.7 components |
|---|---|---:|
| PostgreSQL | `sha256:2a7770cd2486275b15c838f21448fede4cd21a503244b7a9e713b514129e3bef` | 55 |
| Core | `sha256:9157e7b94d18c516ffd6b9cb09252ce54344954551da5f2e540950496f98cda6` | 122 |
| n8n | `sha256:64dbfb4f40ee03d02047e5d8e2eb34799119120612b321a2f605bdfc43f85f9b` | 1992 |

[GitHub artifact 17973484815](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683/artifacts/17973484815) contains three complete vulnerability JSON reports, three CycloneDX SBOMs and the commit/image identity record. Downloaded archive SHA-256 verified against the GitHub artifact metadata:

```text
7b2b4b5211dc0ea4d096b6158d208d7e9ecd8265147a6047a06a9343a7e9e5ef
```

The artifact expires on 10 January 2027 unless retained separately. This is checksum-backed CI evidence, not a signed provenance attestation. There were no CRITICAL or HIGH findings with a reported fix; see the complete [residual-risk review](../docs/SECURITY.md#hosted-scan-results-and-residual-risk). The release must still be tied to its own final tested revision.

## Published v1.0.0 — 27 December 2026

- [Final main run 52107530829](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52107530829) passed all three jobs on commit `7658f956bbd7b70665070f971e7d19608a865655`, after the squash merge of PR #1. All 32 tests and actual browser/runtime checks passed.
- The final runtime evidence was downloaded and checksum-verified; full vulnerability findings were compared with the accepted PR reports. No new or changed findings were detected.
- [Release verification archive](https://github.com/Mishkaaass/automation-mcp-platform/releases/download/v1.0.0/flowops-v1.0.0-linux-amd64-verification.zip) contains three runtime SBOMs, three full vulnerability reports and the exact image identity record. GitHub release asset SHA-256:

```text
caf1a19e65dac0cf7132b99df0466f8166a23fafee9612ef534604279e1f3e6a
```

- [Public v1.0.0](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0) points to the verified commit. [Main ruleset 30629609](https://github.com/Mishkaaass/automation-mcp-platform/rules/30629609) was verified active, with no bypass and the three mandatory checks.
- The original media above is unchanged. The full-stack accepted reference is Linux x86_64; native macOS/Windows compatibility instructions and full Docker Desktop integration are not verified.

## Future release conditions

- Reverify the exact final revision, active required checks and branch protection before future merges and tags.
- Retain the next release's scan evidence and compare changed findings. The current release archive is historical evidence, not continuous security monitoring or a signed provenance attestation.
- No production security certification, full cross-platform acceptance or model-driven agent execution is claimed.


## Customer support development preview (not a release)

Verified hosted run [52736405923](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52736405923), head 3d87cfdf63c8ce987da46e6874c789fb6e53b04f: all three jobs green; 55 source tests passed. Actual Chromium/MCP ownership checks and 100 concurrent offline HTTP sessions passed: 100 correct and replay-verified, 0 failed, first reply p50 1227.8 ms, p95 1564.95 ms. The separate support handoff verifier passed real n8n/PostgreSQL delivery and browser-to-worker delivery, denied cross-account access, simulated a pre-delivery outage and an abandoned lease after actual remote commit, and reconciled the same ticket in three attempts. Conflicting replay was denied. The hosted run is revision-specific, with no live model inference or production SLA claim. The original v1.0.0 evidence remains unchanged.


### Verified operations baseline

[Hosted run 52738442800](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52738442800), head `e18c5ae7d041b4d81159c1c5038a2c5bfb07022b`: all three jobs passed; 59 unit tests and 16/16 curated offline policy cases (zero model replies). 100/100 concurrent offline HTTP clients with verified replay; zero failures; p50 2538.45 ms, p95 2882.06 ms. Real n8n/PostgreSQL handoff, controlled lost acknowledgement recovery, two concurrent workers and eight delivered tickets in eight attempts passed. This remains an offline measured baseline, not AI inference throughput.

The subsequent portfolio candidate adds real model, Redis and business acceptance gates. See [portfolio guide](../docs/PORTFOLIO.md); do not infer results from unrun scripts.


### Portfolio acceptance attempt — 52743688217

The [hosted run](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52743688217), head `c0f199e0f659b3b7b5fd67a22bbbbe9401591e7a`, passed all 63 source tests, 16/16 offline cases, source security, existing integration, support handoff and actual lead/invoice/browser acceptance. The lead qualified at 100 points, duplicate intake kept one record, invoice monetary checks and approval/denial passed. Redis acceptance stopped before starting the service: Trivy reported CRITICAL CVE-2023-45853 in Debian 12 zlib1g in the Redis Bookworm image. Local model evaluation and combined video packaging were consequently skipped. [Partial evidence artifact](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52743688217/artifacts/18237569608) contains actual browser recordings and reports for completed steps. The candidate now uses the official same-version Alpine image, pinned by its Linux amd64 manifest digest, retaining both scan gates and runtime restrictions. The model gate can run independently after successful business acceptance even if Redis fails, without making the Redis failure optional. No new Redis or model pass is claimed.

### Verified live model and business acceptance — 52746819065

[Hosted run 52746819065](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52746819065), head `3c09781bdb0ff71021aa8664b371d6ac07dea364`: source and security jobs green, all existing support and business checks passed. Actual local Ollama 0.40.26, Qwen2.5 1.5B digest `65ec06548149b04c096a120e4a6da9d4017ea809c91734ea5631e89f96ddc57b`: 16/16 curated quality cases passed, 10 actual model replies and 6 deterministic abstentions, sequential service P50 578.75 ms and P95 973.43 ms (mixed model/abstention). Strict two-client HTTP burst: 2/2 actual model replies and exact replay, P50 1114.095 ms, P95 1114.37 ms. Eight-client combined burst: 8/8 correct/replay-verified, two model replies and six busy fallbacks, P95 911.09 ms. Offline 100-client HTTP run: 100/100 correct and replay-verified, zero errors, P95 1218.21 ms. Two workers delivered eight tickets in eight attempts. Actual lead and invoice n8n/PostgreSQL and operator browser approval passed. Redis still blocked before startup: zero CRITICAL findings but nine fixable HIGH BusyBox-family findings on the upstream Alpine image. [Partial artifact with actual model report and browser recordings](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52746819065/artifacts/18238742992). These are revision-specific lab measurements, not production SLA or 100-user inference throughput. Combined video packaging was skipped because the job was red.

### Full functional acceptance and remaining media dependency — 52751040306

[Run 52751040306](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52751040306), head `42ecbf3578e8c8e0863300915b91bb4ef9a5bab9`, passed source/security, the original workshop, support, real browser/MCP/n8n/PostgreSQL, business intake, and the actual Redis and Ollama gates. The patched Redis 8.2.13 image had zero CRITICAL and zero HIGH findings in its uploaded vulnerability report. Redis two-process acceptance passed cross-replica replay, restart, shared quotas, expired lease fencing and fail-closed authentication; 100 concurrent offline clients and 100 cross-replica replays passed, p95 1821.36 ms. Real local model quality: 16/16 curated cases, strict two-client inference: 2/2, p95 2480.71 ms; eight-client mixed burst: 8/8 (two real inference replies, six busy fallbacks), p95 999.48 ms. Single-process offline 100/100, zero failures, p95 1747.60 ms. The sole failing step was video packaging due to missing ffmpeg executable, not any application or security gate. [Actual reports, scans and recordings](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52751040306/artifacts/18242425104) were downloaded and the unchanged packaging script was run locally against those actual clips and reports. It produced an H.264 1280x900 MP4 (10.4 seconds), successfully decoded end-to-end and passed SHA256SUMS verification. CI now explicitly installs FFmpeg and runs an isolated synthetic packaging preflight before the expensive integration; the actual final packaging remains required. The synthetic preflight directory is never published as acceptance evidence. Fresh protected checks are still required for merge.
