# Operator workshop — phase 01

## Native state machine

Start the native lab, connect with its operator token. Create a healthy incident and inspect its three ordered audit events. Create a degraded one, reject it; no attempt is recorded. Create a transient one, replay it and verify that only three events remain. Approve: the first simulated attempt is recorded as retryable. Retry: the same incident becomes completed, with two attempts and nine events. Refresh or restart the native lab and inspect the persisted incident. No worker service or real infrastructure action exists yet; the bounded synthetic operation and its audit are committed together.

## n8n — authenticated webhook

Run `.venv/bin/python scripts/workshop.py --build` for a new Linux checkout, or `.venv/bin/python scripts/workshop.py` to resume an existing stack. Close any older local-access terminal before running it. The launcher waits for the owned containers, holds the local access context and verifies the real PostgreSQL HTTP and MCP contracts. For first-time n8n setup, open `http://localhost:15678/` and create the local owner account if requested. Return to the terminal and press Enter. Do not create credentials or import the workflow manually; no cloud account or public API key is required.

The scoped server CLI imports the two local Header Auth credentials and the versioned `workflows/01-incident-intake.json` template. Credential values are passed over stdin and written only to a private temporary file inside the owned container for import; the script never prints them. It refuses a conflicting workflow or changed managed graph, checks that imports exist before publishing and waits for the actual authenticated webhook to respond. Existing working workflows are retained. The local authenticated webhook was accepted on Linux on 27 December 2026; a clean hosted owner setup and authenticated workflow passed on 27 December 2026 in [run 52102753683](https://github.com/Mishkaaass/automation-mcp-platform/actions/runs/52102753683). See [official CLI documentation](https://docs.n8n.io/hosting/cli-commands/). Never use this administrative launcher against a production or shared instance.

When `READY` appears, inspect the real workflow in n8n. The first node receives a header-authenticated POST. The second forwards its JSON body to the fixed internal `http://core:8080/api/incidents`. The verification rejects unauthenticated requests, submits the same synthetic incident twice and checks the stored row independently. It expects source `n8n`, state `awaiting_approval` and three events. Open the dashboard and approve or reject the synthetic incident; compare its audit trail with the workflow graph. Keep the terminal open while using local access. Ctrl+C closes only the relay, not the containers.

For an independent replay, run `.venv/bin/python scripts/lab.py n8n-verify` in another terminal while local access is open. If setup fails, do not disable authentication or delete the n8n volume. The launcher will not overwrite credentials or existing workflow definitions.

## MCP — tool discovery and least privilege

With the full stack running, `.venv/bin/python scripts/lab.py mcp` launches an actual SDK client and stdio server inside the backend container. It discovers exactly three tools: `list_incidents`, `get_incident`, `submit_incident`. It submits the same synthetic incident twice, checks the pending approval result, and requests a nonexistent approval tool to verify rejection. The API separately tests that the MCP token cannot approve. No model is required for this deterministic test. MCP transport here is stdio, not an unauthenticated public HTTP server; n8n-to-MCP and MCP-to-n8n integration are later phases.

In native mode, install `requirements-integration.txt` into the same venv and run `.venv/bin/python scripts/lab.py mcp --native` from a second terminal. No model or PostgreSQL connection is needed for that probe.

## Browser acceptance

Install Playwright in the project venv (`python -m pip install playwright==1.66.1` and `python -m playwright install chromium` using the venv interpreter), then run `python scripts/verify_browser.py` while the local access process is running (or use `python scripts/local_access.py --browser` when no other relay is active). Use `--executable` only for an approved installed Chromium. The test performs actual operator login, creation, replay, approval, transient failure and retry through the real UI, checks mobile overflow and saves screenshots under `.lab/browser/`. Check captures for secrets before sharing. This dashboard-specific acceptance and the separate service-desk browser pipeline passed both in the earlier operator acceptance and in hosted run 52102753683.


## Browser to n8n to MCP — phase 02

1. Install `requirements-browser.txt` in the existing project venv and install Chromium with that interpreter's `-m playwright install chromium`. No root or OS settings changes are part of the launcher.
2. Run `.venv/bin/python scripts/browser_workshop.py --headed`. Watch the fresh browser filter the fictional inbox to open tickets, visit their detail pages, and extract reference/classification fields. Closed tickets are excluded. No n8n requests or incident writes occur in preview mode.
3. Close any older FlowOps relay terminal with Ctrl+C. Run `.venv/bin/python scripts/browser_workshop.py --run --headed --serve` to submit through the actual authenticated n8n workflow. The normal local owner setup may still be required once. Do not disable authentication to get past a setup failure.
4. The pipeline expects one healthy incident to be completed and two incidents to await operator approval. It calls the existing MCP server's read-only tool over stdio inside the core container. It submits the same records again, reads them through MCP again and requires exact equality, including audit events. Only after this succeeds is `result.json` written. The batch's screenshots and `plan.json` are retained in `.lab/browser-batch-BATCH_ID/`. Open the dashboard to inspect the three incidents; decisions remain manual.
5. If interrupted after the batch ID was printed, use `.venv/bin/python scripts/browser_workshop.py --run --resume BATCH_ID --serve` to reuse that private plan and its IDs. It refuses a changed plan, a completed result, or a mismatch in state (for example, if an operator already approved an incident). This is idempotent replay, not a general durable workflow engine or all-or-nothing batch transaction.

The browser is a separate temporary profile, uses a fixed loopback-only fixture, blocks other page requests and never receives credentials. The pipeline has no external site, real customer data, shell tool, browser MCP server or automatic approval. The original integrated path passed on the operator’s Linux host on 27 December 2026. Offline tests model the contract; the revised target-host rebuild and integrated browser acceptance passed; the hosted run still needs verification. See the [verification ledger](../evidence/README.md).
