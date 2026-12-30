"use strict";
const byId = (id) => document.getElementById(id);
let credential = "";
let busy = false;

function element(tag, value, className) {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
}

async function call(path, body) {
    const headers = {"Authorization": "Bearer " + credential};
    if (body) headers["Content-Type"] = "application/json";
    const res = await fetch(path, {cache:"no-store", headers,
        ...(body ? {method:"POST",body:JSON.stringify(body)} : {})});
    const data = await res.json();
    if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Request rejected.");
    return data;
}

function render(records) {
    const root = byId("business-records");
    root.replaceChildren();
    for (const row of records) {
        const card = element("article", "", "business-record");
        card.dataset.record = row.id;
        card.append(element("h2", row.kind.toUpperCase() + " / " + row.ref),
            element("p", row.tenant + " · " + row.state, "business-state"),
            element("pre", JSON.stringify(row.result,null,2)),
            element("p", row.audit.map(event=>event.seq + " " + event.event + " (" + event.actor + ")").join(" → ")));
        if (row.kind === "invoice" && ["awaiting_approval","needs_review"].includes(row.state)) {
            const buttons = element("div","","business-row");
            for (const action of ["approve","reject"]) {
                const button = element("button", action === "approve" ? "Approve synthetic invoice" : "Reject synthetic invoice");
                button.type = "button";
                button.disabled = action === "approve" && row.state !== "awaiting_approval";
                button.addEventListener("click", async () => {
                    if (busy) return;
                    busy = true;
                    root.querySelectorAll("button").forEach(item=>item.disabled=true);
                    try {
                        await call("/api/business/records/" + row.id + "/decision", {action});
                        await refresh();
                    } catch(error) {
                        byId("business-status").textContent = error.message;
                        try { await refresh(); } catch (_) { root.replaceChildren(); }
                    } finally { busy = false; }
                });
                buttons.append(button);
            }
            card.append(buttons);
        }
        root.append(card);
    }
}

async function refresh() {
    const records = await call("/api/business/records");
    render(records);
    byId("business-status").textContent = records.length + " persisted synthetic records";
}
byId("load").addEventListener("click", async () => {
    if (busy) return;
    busy = true;
    credential = byId("operator").value;
    byId("operator").value = "";
    byId("business-records").replaceChildren();
    try { await refresh(); }
    catch (error) { credential = ""; byId("business-status").textContent = error.message; }
    finally { busy = false; }
});
byId("logout").addEventListener("click", () => {
    if (busy) return;
    credential = "";
    byId("operator").value = "";
    byId("business-records").replaceChildren();
    byId("business-status").textContent = "Session cleared.";
});
