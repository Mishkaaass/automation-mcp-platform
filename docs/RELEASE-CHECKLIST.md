# Release gates — v1.0.0

Published on 27 December 2026. [Release](https://github.com/Mishkaaass/automation-mcp-platform/releases/tag/v1.0.0) · [Exact final main verification](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52107530829) · [Active ruleset](https://github.com/Mishkaaass/automation-mcp-platform/rules/30629609). This checklist records the completed release; repeat the relevant gates on each future release revision.

This repository is an engineering lab, not a production service. Do not mark a stable release or claim all security gates passed from a local unit-test transcript.

## Before staging publication

- [x] Original Linux full workflow accepted; four fictional captures reviewed.
- [x] Review package excludes private `.lab`, `.venv`, raw database and credentials.
- [x] Reviewed source tests passed in authoring environment (27 tests).
- [x] Apply the reviewed source to the target checkout and rerun all 27 tests.
- [x] Rebuild only the owned core, retest actual HTTP and MCP, and rerun both browser exercises. Existing volumes retained. Dashboard acceptance passed; its captures are not published.
- [x] Check the source allowlist (`PACKAGE-FILES.txt`); verify no private files, secret values or local network overrides are tracked. Do not use `git add .` from an unreviewed directory.
- [x] Stage the repository privately and run GitHub-hosted source, secret, dependency/image and actual integration checks. Do not make it public on failed checks.

## Before a stable release

- [x] Pin the n8n registry digest from the locally tested image and the Python base digest observed in the successful build; PostgreSQL was already pinned.
- [x] Verify all exact candidate images in hosted CI and review complete vulnerability reports for PR head `d909c0968824` ([run 52102753683](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683)).
- [x] Resolve transitive wheel SHA-256 locks for CPython 3.14 Linux x86_64 runtime, source tests and hosted browser tooling.
- [x] Verify clean hosted builds and installs with these locks. Other native platforms remain unverified and use direct requirements.
- [x] Record full scanner counts and review remaining HIGH findings and lab-only controls for the accepted revision in [SECURITY.md](SECURITY.md#hosted-scan-results-and-residual-risk). No claim of non-exploitability. Critical and fixable-high gates must not be bypassed.
- [x] Produce SBOMs and checksum-verified evidence for the tested PR revision (see [evidence ledger](../evidence/README.md)). No signed provenance claim.
- [x] Re-run all three required jobs on the exact final main revision `7658f956bbd7b70665070f971e7d19608a865655`; compare the full reports with the reviewed PR and retain the final main reports. [Verification archive](https://github.com/Mishkaaass/automation-mcp-platform/releases/download/v1.0.0/flowops-v1.0.0-linux-amd64-verification.zip).
- [x] Activate main ruleset 30629609 with no bypass, PR-only squash merging and all three required GitHub Actions checks. The private bootstrap merge was explicitly authorized because the account's private-repository plan did not support rulesets; public protection was enabled before tagging.
- [x] Explicitly mark native macOS and Windows instructions unverified; keep full Docker Desktop integration out of the supported scope until the bridge design is accepted.
- [x] Publish `v1.0.0` on the exact reviewed main commit with release notes and the checksum-verified evidence archive; [update the profile](https://github.com/Mishkaaass) using the original reviewed GIF.

No external accounts, model-driven agents, production actions, or durable external workers are included in the current lab. These are roadmap features, not hidden release claims.
