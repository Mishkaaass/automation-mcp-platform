# Release gates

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
- [ ] Re-run all required jobs on the exact final head, review changed findings and retain the final main run's reports before tagging.
- [ ] Apply branch protections/rulesets and require the verified workflow check names for the exact head. Confirm no unintended bypass.
- [x] Explicitly mark native macOS and Windows instructions unverified; keep full Docker Desktop integration out of the supported scope until the bridge design is accepted.
- [ ] Tag the reviewed commit; publish the release notes, then update the GitHub profile with the real repository and media.

No external accounts, model-driven agents, production actions, or durable external workers are included in the current lab. These are roadmap features, not hidden release claims.
