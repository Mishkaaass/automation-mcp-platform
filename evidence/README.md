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

## Pending evidence

- Validate the subsequent hash-locked, digest-pinned release candidate on hosted CI; the earlier revised runtime is already accepted locally.
- Run the hosted secret, source, dependency/image scans and full browser-to-n8n-to-MCP workflow, including the new disposable owner configuration. No hosted result exists yet.
- The operator dashboard browser acceptance passed locally; its screenshots were not supplied and are not included in this capture set.
- Complete platform verification, image digest pins, transitive dependency hashes, SBOM and protected release checks before claiming stable release.

Historical native HTTP checks and original source tests were real, but they do not prove the revised hosted job or macOS/Windows support. See [release checklist](../docs/RELEASE-CHECKLIST.md).
