# Release gates

This repository is an engineering lab, not a production service. Do not mark a stable release or claim all security gates passed from a local unit-test transcript.

## Before staging publication

- [x] Original Linux full workflow accepted; four fictional captures reviewed.
- [x] Review package excludes private `.lab`, `.venv`, raw database and credentials.
- [x] Reviewed source tests passed in authoring environment (27 tests).
- [x] Apply the reviewed source to the target checkout and rerun all 27 tests.
- [x] Rebuild only the owned core, retest actual HTTP and MCP, and rerun both browser exercises. Existing volumes retained. Dashboard acceptance passed; its captures are not published.
- [ ] Check the source allowlist (`PACKAGE-FILES.txt`); verify no private files, secret values or local network overrides are tracked. Do not use `git add .` from an unreviewed directory.
- [ ] Stage the repository privately and run GitHub-hosted source, secret, dependency/image and actual integration checks. Do not make it public on failed checks.

## Before a stable release

- [x] Pin the n8n registry digest from the locally tested image and the Python base digest observed in the successful build; PostgreSQL was already pinned.
- [ ] Verify all exact candidate images in hosted CI and review complete vulnerability reports.
- [x] Resolve transitive wheel SHA-256 locks for CPython 3.14 Linux x86_64 runtime, source tests and hosted browser tooling.
- [ ] Verify clean hosted builds and installs with these locks. Other native platforms remain unverified and use direct requirements.
- [ ] Review all scanner results, including unfixable high findings. Critical and fixable-high gates must not be bypassed.
- [ ] Produce an SBOM and release evidence for the exact scanned artifact; no claim of signed provenance until an actual artifact is generated and verified.
- [ ] Apply branch protections/rulesets and require the verified workflow check names for the exact head. Confirm no unintended bypass.
- [ ] Test native macOS and Windows instructions or explicitly mark them unverified; keep full Docker Desktop integration out of the supported scope until the bridge design is accepted.
- [ ] Tag the reviewed commit; publish the release notes, then update the GitHub profile with the real repository and media.

No external accounts, model-driven agents, production actions, or durable external workers are included in the current lab. These are roadmap features, not hidden release claims.
