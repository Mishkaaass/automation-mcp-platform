"use strict";
const $ = (id) => document.getElementById(id);
let token = null;
let pending = null;
let busy = false;
let signedIn = false;
let ticketsEnabled = false;
let lastTicket = null;
const form = $("chat-form");
const input = $("question");
const messages = $("messages");

function bubble(text, role, meta = "") {
    const node = document.createElement("div");
    node.className = "bubble " + role;
    node.textContent = text;
    if (meta) {
        const source = document.createElement("span");
        source.className = "source";
        source.textContent = meta;
        node.append(source);
    }
    messages.append(node);
    while (messages.childElementCount > 129) messages.firstElementChild.remove();
    messages.scrollTop = messages.scrollHeight;
}

function setBusy(value) {
    busy = value;
    $("send").disabled = value;
    $("reset").disabled = value;
    $("login").disabled = value;
    $("demo-code").disabled = value;
    $("open-ticket").disabled = value;
    $("ticket-status").disabled = value;
    $("ticket-category").disabled = value;
    document.querySelectorAll("[data-question]").forEach((button) => { button.disabled = value; });
}

async function api(path, options = {}) {
    const response = await fetch(path, {cache: "no-store", ...options});
    const result = await response.json();
    if (!response.ok) {
        const err = new Error(typeof result.detail === "string" ? result.detail : "Request failed.");
        err.status = response.status;
        throw err;
    }
    return result;
}

async function metrics() {
    try {
        const data = await api("/api/status");
        $("service").textContent = data.configured_mode === "ollama"
            ? "Local model configured · bounded inference with policy fallback"
            : "Offline knowledge-base mode · no AI model connected";
        $("demo-login").hidden = !data.orders_enabled;
        ticketsEnabled = data.tickets_enabled;
        $("ticket-actions").hidden = !(signedIn && ticketsEnabled);
        $("metrics").textContent = JSON.stringify(data, null, 2);
    } catch (_) {
        $("service").textContent = "Service status unavailable";
    }
}

async function newChat(code = null) {
    if (busy) return;
    setBusy(true);
    token = null;
    pending = null;
    $("error").textContent = "";
    signedIn = false;
    lastTicket = null;
    $("ticket-actions").hidden = true;
    $("ticket-status").hidden = true;
    $("ticket-info").textContent = "";
    $("account-status").textContent = "No active session";
    $("track-demo").hidden = true;
    $("track-demo").dataset.question = "";
    $("demo-code").value = "";
    messages.replaceChildren();
    input.value = "";
    try {
        const data = code === null
            ? await api("/api/session", {method: "POST"})
            : await api("/api/session/demo", {method: "POST",
                headers: {"Content-Type": "application/json"}, body: JSON.stringify({code})});
        token = data.token;
        signedIn = Boolean(data.label);
        $("ticket-actions").hidden = !(signedIn && ticketsEnabled);
        $("account-status").textContent = data.label ? "Signed in: " + data.label : "Guest session";
        if (data.example_order) {
            $("track-demo").dataset.question = "Track order " + data.example_order;
            $("track-demo").hidden = false;
        }
        bubble(data.label ? "Signed in. Ask about policies or track your own demo order." :
            "Welcome! Ask me a question about our published shop policies.", "assistant");
    } catch (error) {
        $("error").textContent = error.message + " Use New chat to retry.";
    } finally {
        setBusy(false);
        void metrics();
    }
}

form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const question = input.value.trim();
    if (!question) return;
    if (!token) {
        $("error").textContent = "Start a new chat first.";
        return;
    }
    setBusy(true);
    $("error").textContent = "";
    if (!pending || pending.question !== question) {
        pending = {request_id: crypto.randomUUID(), question};
        bubble(question, "customer");
    }
    try {
        const answer = await api("/api/chat", {
            method: "POST",
            headers: {"Content-Type": "application/json", "Authorization": "Bearer " + token},
            body: JSON.stringify(pending)
        });
        const sources = answer.sources.map((source) => source.title).join(" · ");
        bubble(answer.answer, "assistant", (sources ? "Sources: " + sources + " | " : "") + "Mode: " + answer.mode);
        if (answer.ticket) {
            lastTicket = answer.ticket.id;
            $("ticket-info").textContent = answer.ticket.id + " · " + answer.ticket.state;
            $("ticket-status").hidden = false;
        }
        if (input.value.trim() === question) input.value = "";
        pending = null;
    } catch (error) {
        if (error.status === 401) {
            token = null;
            pending = null;
            signedIn = false;
            lastTicket = null;
            $("ticket-actions").hidden = true;
            $("ticket-status").hidden = true;
            $("ticket-info").textContent = "";
            $("account-status").textContent = "Session expired";
            $("track-demo").hidden = true;
            messages.replaceChildren();
            $("error").textContent = "Session expired. Start a new chat.";
        } else {
            $("error").textContent = error.message + " Resend the unchanged question to retry the same request ID.";
        }
    } finally {
        setBusy(false);
        void metrics();
    }
});
$("reset").addEventListener("click", () => { void newChat(); });
$("demo-login").addEventListener("submit", (event) => {
    event.preventDefault();
    if (!busy) void newChat($("demo-code").value.trim());
});
document.querySelectorAll("[data-question]").forEach((button) => {
    button.addEventListener("click", () => {
        input.value = button.dataset.question;
        form.requestSubmit();
    });
});
$("open-ticket").addEventListener("click", () => {
    if (!busy && signedIn && ticketsEnabled) {
        input.value = "Open support ticket for " + $("ticket-category").value;
        form.requestSubmit();
    }
});
$("ticket-status").addEventListener("click", () => {
    if (!busy && signedIn && lastTicket) {
        input.value = "Ticket status " + lastTicket;
        form.requestSubmit();
    }
});
void newChat();
