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

## Remaining release conditions

- Reverify the exact final revision, active required checks and branch protection before merge/tag.
- Retain the final release's scanner artifacts and verify their checksum. Do not publish credentials, local state or third-party image binaries.
- Native macOS/Windows and Docker Desktop full-stack acceptance remain unverified and outside the accepted hosted Linux scope.
- No production security certification, signed provenance or AI-model execution is claimed.
