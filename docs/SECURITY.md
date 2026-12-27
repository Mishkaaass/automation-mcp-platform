# Security boundaries

Local disposable lab only. Synthetic incidents, no real customer data, real repair, billing, mail, cloud or external account connections. Three separate API credentials: operator can inspect/create/decide, n8n can only create, MCP can inspect/create. Webhook credential and n8n encryption key are separate. Values are random and stored in ignored `.lab/environment`, mode 0600 on POSIX. Never upload this directory, Docker inspect output, credentials or raw n8n execution history. Docker administrators can read container environments; this is not a production secrets manager. Windows filesystem ACLs are not automatically hardened.

Host access to the operator interface and n8n uses fixed loopback listeners; both Compose networks remain internal and the database has no published port. The Linux access helper checks ownership, exact service membership, direct bridge routes, endpoint health and port bindings, and only relays to the two fixed owned service ports. It refuses port conflicts and does not alter Docker or host network configuration. It is not a general proxy, an authentication layer, or a production gateway. Stop it before recreating containers or changing networks; endpoint identity is checked at startup, not continuously. The host itself can still reach container IPs and containers may reach services bound to their bridge gateway. This is a local network boundary, not a hardened multi-tenant sandbox. The local n8n owner can edit workflows; never grant access to untrusted users, add real credentials or disable controls. Code, command, SSH and local file nodes are excluded in the candidate configuration. Do not rely on that list alone as proof of sandboxing. No host or Docker socket mounts. No remote MCP listener. The local HTTP transport is not TLS/OAuth; those belong to later scope.

The health condition is supplied by the synthetic exercise. No claim of actual host monitoring. The state machine requires prior human approval and records transitions atomically. Audit data is not tamper-proof against database or host administrators. Scope limits do not establish protection against all prompt injections; no LLM is enabled in phase 1.

Use only approved unused subnets. The launcher checks local Docker allocations and host routes before writing an IPAM-only override; it cannot know networks behind remote routers. No network prune, volume delete, host Wi-Fi/VPN changes or automatic sudo. Docker builds and package downloads need permitted outbound access. Do not expose the local workshop to the Internet.

The three locally built lab images use digest-pinned upstream bases. The Python runtime and hosted tools use SHA-256 wheel locks; the n8n replacement dependencies use integrity-locked npm trees. The original Linux operator exercise passed on 27 December 2026, including the reviewed rebuild. The hardened three-service stack subsequently passed the real GitHub-hosted integration and scanner gates in [run 52102753683](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683). These results are revision-specific, not a production-security certification. The fixed n8n 3.7.6 derivative is not vendor-certified; the package overrides were exercised by the workshop, not by every n8n feature. The local native direct dependency path and other operating systems are not covered by the hosted release lock verification. 

Third-party references: [n8n releases](https://github.com/n8n-io/n8n/releases), [n8n license](https://docs.n8n.io/sustainable-use-license/), [MCP SDK](https://github.com/modelcontextprotocol/python-sdk), [MCP 1.30.0](https://pypi.org/project/mcp/1.30.0/). This project does not redistribute n8n or offer a hosted n8n service. All third-party licenses remain applicable.

## Browser workshop boundary

The phase-02 browser fixture binds only to IPv4 loopback on an ephemeral port. It serves a fixed set of GET-only synthetic pages with a restrictive CSP. The fresh Playwright context blocks service workers and non-allowlisted page requests, and disables downloads; this is a lab boundary, not a general browser sandbox guarantee. The automation extracts only validated references/classifications, not instructions or credentials. Only the existing authenticated local n8n webhook receives the planned records, with a stable batch-specific idempotency key. The readback client uses the existing restricted MCP tools and never requests approval. A run may partially submit records before a failure; the saved private plan allows replay. Never place real account sessions, production URLs or secrets in this exercise.


## Post-review hardening and hosted CI

The request boundary now checks a single bounded Content-Length, requires JSON, consumes no more than 4096 bytes into its own buffer and rejects mismatched declarations. Transport-level enforcement, connection limits and upstream protections still matter. This is not a denial-of-service guarantee.

The GitHub-hosted integration job creates a random disposable n8n owner password, discards it and retains only its bcrypt hash in a private ignored file. The owner overlay is included only when the designated repository, GitHub Actions and a GitHub-hosted runner are all identified. It never changes a local n8n owner and does not disable login or webhook authentication. Compose gets the hash from the process environment, not a checked-in value. This uses the documented [n8n environment-managed owner feature](https://docs.n8n.io/deploy/host-n8n/configure-n8n/manage-settings-using-environment-variables). The hosted owner setup, credential imports, authenticated publication and replay passed against the hardened n8n image in run 52102753683. Never activate the overlay on a persistent/shared instance.

Source and image scans use all-critical and fixable-high gates; unfixable high findings still need explicit review, not an automatic assertion of safety. A clean scan is not a security certification. See [release checklist](RELEASE-CHECKLIST.md).

## Hosted scan results and residual risk

Observed 27 December 2026 at PR head `d909c0968824b612e23a62d1f50ef49eba9c00a9` ([run 52102753683](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683)). The checked-out PR merge commit recorded by the scanner was `e24961338d77d30a756a07c32fb315830c157181`. See the [artifact ledger](../evidence/README.md#hosted-hardened-runtime--27-december-2026) for exact image IDs and archive checksum.

| Runtime image | CRITICAL | HIGH with reported fix | HIGH without reported fix | MEDIUM | LOW | UNKNOWN |
|---|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 0 | 0 | 0 | 0 | 0 | 0 |
| Core (Debian 13.8) | 0 | 0 | 53 | 83 | 68 | 29 |
| n8n | 0 | 0 | 1 | 3 | 1 | 0 |

Counts are package-level findings from the complete scanner JSON, not distinct vulnerability IDs. Core has 16 distinct HIGH IDs across 53 findings. A blank fixed version means the scanner did not report one for the inspected package/image; it does not prove no upstream patch exists. This project neither marks these findings as false positives nor suppresses them.

| Residual HIGH group | Package-level findings | Workshop controls and limits |
|---|---:|---|
| util-linux family (four IDs) | 36 | Core runs as UID/GID 10001, drops ALL capabilities, uses no-new-privileges and read-only rootfs. It does not offer mounting, namespace or host administration. These controls reduce exposure; they do not prove exploitability absent. |
| dpkg, ACL | 2 | No runtime package installation workflow or untrusted packages are accepted. Core has no host volume and uses bounded temporary storage. |
| glibc | 2 | Core accepts only bounded structured inputs and has no Internet-facing endpoint. A native library issue can still affect an application process; isolation is not a fix. |
| ncurses | 4 | The core's normal API/MCP path does not expose terminal UI functionality to external users. |
| SQLite | 6 | Full stack uses PostgreSQL with fixed, parameterized queries and synthetic inputs. Native SQLite mode is a separate local-only exercise. No imported databases or arbitrary SQL interface. |
| systemd/udev, Perl | 3 | Core is an application container, not a systemd host; no home management or untrusted archive handling is part of the workshop. |
| promzard in n8n (CVE-2026-127109) | 1 | Community package installation is disabled; the workshop imports only a fixed, authenticated two-node workflow. n8n remains non-root, capability-restricted and reachable locally only. Its trusted owner can edit workflows; do not give access to untrusted people. |

The remaining MEDIUM, LOW and UNKNOWN results are retained in the full report, including fixable lower-severity npm findings. No claim of per-CVE non-exploitability is made. The declared policy blocks every CRITICAL and fixable HIGH finding and has not been weakened. Residual risk is suitable only for the intended disposable, single-operator, synthetic-data teaching scope; do not use this as a production or externally exposed service. Re-scan before use or release, review new vendor patches and upgrade through tested changes. If the isolation assumptions do not hold, do not run the lab.

The project distributes its own source and build recipes, not n8n binaries or prebuilt derivative images. Third-party terms remain applicable; no redistribution or production-use rights are asserted by this review.
