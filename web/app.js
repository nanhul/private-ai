"use strict";
const $ = id => document.getElementById(id);
let csrf = "", lastActions = "", editing = false, selected = new Set(), settingsLoaded = false;
let refreshInFlight = null, lastTurns = "";
let lastConversations = "", chatBusy = false;
let activeChatView = null;
let queuedFollowup = null;
const unconfirmedTurns = new Map();
function newConversationId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, "0")).join("");
}
function savedConversation() {
  try {
    const saved = sessionStorage.getItem("private-ai-conversation");
    if (saved && /^(legacy|[0-9a-f]{32})$/.test(saved)) return saved;
  } catch (_) {}
  return newConversationId();
}
let conversation = savedConversation();
function selectConversation(id) {
  conversation = id;
  try { sessionStorage.setItem("private-ai-conversation", id); } catch (_) {}
  lastTurns = ""; lastConversations = "";
}
selectConversation(conversation);
function renderConversations(items) {
  const key = JSON.stringify([conversation, items]);
  if (key === lastConversations) return;
  const select = $("chatHistory");
  select.replaceChildren();
  const entries = [{id: conversation}, ...items.filter(item => item.id !== conversation)];
  for (const item of entries) {
    const label = item.id === conversation ? "Aktueller Chat" : item.id === "legacy" ? "Früherer Chat" :
      "Chat vom " + new Date(item.updated * 1000).toLocaleString("de-DE");
    const option = el("option", label); option.value = item.id; select.append(option);
  }
  select.value = conversation;
  lastConversations = key;
}
const previews = new Map();
const paneNames = ["chat", "queue", "admin"];
const policyNames = {
  list_folders: "Ordner auflisten", search_messages: "E-Mails suchen",
  read_message: "E-Mails lesen", list_tags: "Tags auflisten",
  change_tags: "E-Mail-Tags ändern", create_tag: "Tags erstellen",
  classify_message: "E-Mails klassifizieren"
};
const policyValues = {auto: "Automatisch", approval: "Freigabe erforderlich", disabled: "Deaktiviert"};
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined) n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
function notice(s) { $("notice").textContent = s || ""; }
function toolActivity(view, event) {
  if (!event || event.type !== "tool" || typeof event.name !== "string" ||
      !["running", "success", "error"].includes(event.state)) return;
  if (!view.activity) {
    const details = el("details", undefined, "tool-activity");
    const summary = el("summary", "Werkzeugaktivität");
    const list = el("ul");
    details.append(summary, list);
    view.turn.append(details);
    view.activity = {details, list, items: []};
  }
  const activity = view.activity;
  let item = event.state === "running" ? null : [...activity.items].reverse()
    .find(x => x.name === event.name && x.state === "running");
  if (!item) {
    item = {name: event.name, node: el("li")};
    activity.items.push(item); activity.list.append(item.node);
  }
  item.state = event.state;
  const label = policyNames[event.name] || ({list_pending_actions: "Offene Aktionen ansehen",
    stage_action: "Aktion vorbereiten", stage_batch: "Aktionen vorbereiten",
    edit_pending_action: "Vorschlag bearbeiten", remove_pending_action: "Vorschlag entfernen"})[event.name] || event.name;
  const state = {running: "Läuft …", success: "Erledigt", error: "Fehlgeschlagen"}[event.state];
  item.node.textContent = label + " · " + state + (event.message ? " · " + event.message : "");
  if (event.state === "running") activity.details.open = true;
}
function appendTurn(role, content, activity = []) {
  const turn = el("div", undefined, "turn " + role);
  const body = el("div", undefined, role === "assistant" ? "markdown" : "");
  turn.append(el("strong", role === "user" ? "Du" : "Private AI"), body);
  if (role === "assistant") renderMarkdown(body, content);
  else body.textContent = content;
  $("turns").append(turn);
  $("turns").scrollTop = $("turns").scrollHeight;
  const view = {turn, body};
  if (role === "assistant") for (const event of activity || []) toolActivity(view, event);
  return view;
}
async function streamChat(message, id, onEvent) {
  const response = await fetch("/api/chat/stream", {method: "POST",
    headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
    body: JSON.stringify({message, conversation: id})});
  if (!response.ok) {
    if (response.status === 401) {
      csrf = ""; $("workspace").hidden = true; $("login").hidden = false;
      $("mode").textContent = ""; throw Error("Bitte melde dich erneut an.");
    }
    const data = await response.json().catch(() => ({}));
    throw Error(data.error || data.detail || "Die Anfrage konnte nicht gesendet werden.");
  }
  if (!response.body) throw Error("Der Antwortstream ist nicht verfügbar.");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "", done = false;
  try {
    while (true) {
      const part = await reader.read();
      buffer += decoder.decode(part.value, {stream: !part.done});
      const lines = buffer.split("\n"); buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") {
          const error = Error(event.message || "Die Antwort wurde unterbrochen.");
          error.persisted = event.persisted === true;
          throw error;
        }
        if (event.type === "done") done = true;
        onEvent(event);
      }
      if (part.done) break;
    }
    if (buffer.trim() || !done) throw Error("Die Antwort wurde unterbrochen.");
  } finally {
    if (!done) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
function button(text, fn, cls) {
  const b = el("button", text, cls);
  b.type = "button";
  b.onclick = () => Promise.resolve().then(fn).catch(e => notice(e.message));
  return b;
}
function selectPane(name, focus = false) {
  if (!paneNames.includes(name)) name = "chat";
  for (const pane of paneNames) {
    const active = pane === name;
    $("pane-" + pane).hidden = !active;
    $("tab-" + pane).setAttribute("aria-selected", String(active));
    $("tab-" + pane).tabIndex = active ? 0 : -1;
  }
  if (focus) $("tab-" + name).focus();
}
for (const name of paneNames) {
  $("tab-" + name).onclick = () => {
    selectPane(name);
    location.hash = name;
  };
  $("tab-" + name).onkeydown = event => {
    const index = paneNames.indexOf(name);
    let next;
    if (event.key === "ArrowRight") next = (index + 1) % paneNames.length;
    if (event.key === "ArrowLeft") next = (index + paneNames.length - 1) % paneNames.length;
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = paneNames.length - 1;
    if (next === undefined) return;
    event.preventDefault();
    selectPane(paneNames[next], true);
    location.hash = paneNames[next];
  };
}
window.addEventListener("hashchange", () => selectPane(location.hash.slice(1)));
selectPane(location.hash.slice(1));
async function api(path, body) {
  const res = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (res.status === 401 && path !== "login") {
    csrf = "";
    $("workspace").hidden = true;
    $("login").hidden = false;
    $("mode").textContent = "";
    throw Error("Bitte melde dich erneut an.");
  }
  const data = await res.json();
  if (!res.ok) throw Error(data.error || data.detail || "Die Anfrage ist fehlgeschlagen.");
  return data;
}
function describe(a, parent, controls, auto = true) {
  const info = el("div", undefined, "action-info");
  parent.append(info);
  const technical = el("details");
  technical.append(el("summary", "Technische Details"), el("pre", JSON.stringify(a.args, null, 2)));
  parent.append(technical);
  if (a.function === "create_tag") {
    info.append(el("p", "Tag erstellen: " + a.args.name + " (" + a.args.color + ")"));
    return;
  }
  if (a.function !== "change_tags" || a.status !== "pending") {
    if (a.status === "pending") {
      info.append(el("p", "Vorgeschlagene Argumente:"), el("pre", JSON.stringify(a.args, null, 2)));
    }
    return;
  }
  for (const c of controls) c.disabled = true;
  const key = a.id + ":" + a.version;
  async function load() {
    info.replaceChildren(el("p", "E-Mail-Details werden geladen …", "muted"));
    try {
      if (!previews.has(key)) previews.set(key, api("preview", {id: a.id, version: a.version}));
      const p = await previews.get(key);
      if (!p.tags_known) throw Error("Ein vorgeschlagener Tag existiert nicht mehr.");
      info.replaceChildren(
        el("strong", p.subject),
        el("div", "Von: " + p.sender),
        el("div", "Ordner: " + (p.folder || "Nicht verfügbar")),
        el("div", "Datum: " + (p.date ? new Date(p.date).toLocaleString("de-DE") : "Nicht verfügbar")),
        el("p", "Tags hinzufügen: " + (p.add.join(", ") || "Keine")),
        el("p", "Tags entfernen: " + (p.remove.join(", ") || "Keine"))
      );
      for (const c of controls) c.disabled = false;
    } catch (e) {
      previews.delete(key);
      info.replaceChildren(el("p", "Vorschlag nicht überprüfbar. " + e.message),
        button("Details erneut laden", load, "secondary"));
    }
  }
  if (auto) load();
  else info.append(button("E-Mail-Details laden", load, "secondary"));
}
async function approve(items) {
  if (!items.length) return notice("Wähle zuerst offene Aktionen aus.");
  const errors = [];
  for (let i = 0; i < items.length; i += 200) {
    const r = await api("approve", {actions: items.slice(i, i + 200)});
    errors.push(...r.results.filter(x => x.error).map(x => x.error));
  }
  notice(errors.join(" · ") || "Freigegeben. Die Ausführung wurde gestartet.");
  selected.clear();
  lastActions = "";
  await refresh();
}
async function deny(a) {
  if (!confirm("Diesen Vorschlag ablehnen? Er wird nicht ausgeführt.")) return;
  await api("deny", {id: a.id, version: a.version});
  selected.delete(a.id + ":" + a.version);
  previews.delete(a.id + ":" + a.version);
  notice("Vorschlag abgelehnt. Es wurde nichts ausgeführt.");
  lastActions = "";
  await refresh();
}
function actionTitle(a) {
  return a.function === "change_tags" ? "E-Mail-Tags ändern" :
    a.function === "create_tag" ? "Thunderbird-Tag erstellen" : (policyNames[a.function] || a.function);
}
function actionStatus(status) {
  return ({pending: "Offen", executing: "Wird ausgeführt", success: "Erfolgreich",
    failed: "Fehlgeschlagen", uncertain: "Ergebnis unklar", denied: "Abgelehnt"})[status] || status;
}
function renderActions(actions) {
  const root = $("actions");
  root.replaceChildren();
  const queueActions = window.filterQueueActions ? window.filterQueueActions(actions) : actions;
  const valid = new Set(actions.filter(a => a.status === "pending").map(a => a.id + ":" + a.version));
  selected = new Set([...selected].filter(k => valid.has(k)));
  for (const k of previews.keys()) if (!valid.has(k)) previews.delete(k);
  if (!queueActions.length) root.append(el("p", "Keine passenden Aktionen vorhanden.", "empty"));
  let autoPreviews = 0;
  for (const a of queueActions) {
    const card = el("article", undefined, "card");
    const key = a.id + ":" + a.version;
    card.append(el("strong", actionTitle(a)), el("span", actionStatus(a.status), "badge"));
    if (a.status !== "pending") describe(a, card, []);
    if (a.result !== null && a.result !== undefined) {
      const result = el("details");
      result.append(el("summary", "Ergebnisdetails"), el("pre", JSON.stringify(a.result, null, 2)));
      card.append(result);
    }
    if (a.status === "pending") {
      const label = el("label", undefined, "select-action"), box = el("input");
      box.type = "checkbox";
      box.checked = selected.has(key);
      box.onchange = () => box.checked ? selected.add(key) : selected.delete(key);
      label.append(box, document.createTextNode(" Auswählen"));
      const approveButton = button("Freigeben und ausführen", () => approve([{id: a.id, version: a.version}]));
      describe(a, card, [box, approveButton], autoPreviews++ < 5);
      const toolbar = el("div", undefined, "toolbar");
      toolbar.append(label, approveButton, button("Ablehnen", () => deny(a), "danger"));
      toolbar.append(button("Bearbeiten", () => {
        if (editing) return;
        editing = true;
        const area = el("textarea");
        area.rows = 6;
        area.value = JSON.stringify(a.args, null, 2);
        area.setAttribute("aria-label", "Argumente der offenen Aktion");
        const save = button("Änderung speichern", async () => {
          await api("edit", {id: a.id, version: a.version, arguments: JSON.parse(area.value)});
          previews.delete(key);
          editing = false; lastActions = ""; await refresh();
        });
        const cancel = button("Abbrechen", async () => {
          editing = false; lastActions = ""; await refresh();
        }, "secondary");
        card.append(area, save, cancel);
      }, "secondary"));
      toolbar.append(button("Aus Warteschlange entfernen", async () => {
        if (!confirm("Diesen offenen Vorschlag entfernen?")) return;
        await api("edit", {id: a.id, version: a.version, remove: true});
        lastActions = ""; await refresh();
      }, "secondary"));
      card.append(toolbar);
    }
    root.append(card);
  }
  const chatRoot = $("chatActions");
  chatRoot.replaceChildren();
  const pending = actions.filter(x => x.status === "pending");
  if (pending.length) {
    chatRoot.append(el("h3", "Offene Vorschläge"));
    chatRoot.append(button("Zur Aktionswarteschlange (" + pending.length + ")", () => {
      selectPane("queue", true); location.hash = "queue";
    }, "secondary"));
  }
  for (const a of pending.slice(0, 3)) {
    const card = el("article", undefined, "card");
    card.append(el("strong", actionTitle(a)));
    const approveButton = button("Freigeben", () => approve([{id: a.id, version: a.version}]));
    describe(a, card, [approveButton], true);
    const toolbar = el("div", undefined, "toolbar");
    toolbar.append(approveButton, button("Ablehnen", () => deny(a), "danger"));
    card.append(toolbar);
    chatRoot.append(card);
  }
}
async function refreshState() {
  const requestedConversation = conversation;
  const s = await api("state?conversation=" + encodeURIComponent(requestedConversation));
  if (requestedConversation !== conversation) return refreshState();
  $("login").hidden = true;
  $("workspace").hidden = false;
  $("mode").textContent = s.demo ? "Synthetische Testdaten" : s.bridge_connected ?
    "Thunderbird verbunden" : "Thunderbird nicht verbunden";
  $("mode").classList.toggle("connected", !!s.bridge_connected);
  $("bridgeHelp").hidden = !!s.demo || !!s.bridge_connected;
  renderConversations(s.conversations || []);
  $("indexStatus").textContent = JSON.stringify(s.index);
  const local = unconfirmedTurns.get(requestedConversation) || [];
  const remaining = local.filter(entry => !s.turns.some(t => t.role === "user" && t.content === entry.message &&
    t.id && !entry.knownIds.has(t.id)));
  if (remaining.length) unconfirmedTurns.set(requestedConversation, remaining);
  else unconfirmedTurns.delete(requestedConversation);
  const visibleTurns = [...s.turns, ...remaining.flatMap(entry => [
    {role: "user", content: entry.message},
    {role: "assistant", content: "Übertragung nicht bestätigt. Prüfe den Verlauf, bevor du die Nachricht erneut sendest."}
  ])];
  const turnsKey = JSON.stringify(visibleTurns);
  if (!activeChatView && turnsKey !== lastTurns) {
    const turns = $("turns");
    turns.replaceChildren();
    if (!visibleTurns.length) turns.append(el("p", "Noch keine Nachrichten.", "empty"));
    for (const t of visibleTurns) {
      appendTurn(t.role === "user" ? "user" : "assistant", t.content, t.activity);
    }
    lastTurns = turnsKey;
  }
  const key = JSON.stringify(s.actions);
  if (!editing && key !== lastActions) { renderActions(s.actions); lastActions = key; }
  if (!settingsLoaded) {
    $("model").value = s.model;
    $("contextLength").value = String(s.context_length || 16384);
    $("days").value = s.retention_days;
    $("precision").value = s.decision_precision;
    $("mbox").value = JSON.stringify(s.local_mbox || {}, null, 2);
    $("policies").replaceChildren();
    for (const [name, value] of Object.entries(s.policies)) {
      const label = el("label", policyNames[name] || name), select = el("select");
      select.dataset.name = name;
      for (const v of (["change_tags", "create_tag"].includes(name) ? ["approval", "disabled"] :
          ["auto", "approval", "disabled"])) {
        const opt = el("option", policyValues[v]); opt.value = v; select.append(opt);
      }
      select.value = value;
      label.append(select);
      $("policies").append(label);
    }
    settingsLoaded = true;
  }
}
function refresh() {
  if (!refreshInFlight) {
    refreshInFlight = refreshState().finally(() => { refreshInFlight = null; });
  }
  return refreshInFlight;
}
window.addEventListener("queuefilterchange", () => {
  lastActions = "";
  if (csrf) refresh().catch(e => notice(e.message));
});
$("loginForm").onsubmit = async e => {
  e.preventDefault();
  try {
    const r = await api("login", {token: $("token").value});
    csrf = r.csrf; $("token").value = ""; await refresh();
  } catch (err) { alert(err.message); }
};
function updateChatControls() {
  $("send").disabled = !!queuedFollowup;
  $("send").textContent = chatBusy ? "Folgefrage vormerken" : "Senden";
  $("newChat").disabled = $("chatHistory").disabled = chatBusy || !!queuedFollowup;
  $("queuedFollowup").hidden = !queuedFollowup;
  $("queuedText").textContent = queuedFollowup || "";
  $("queuedStatus").textContent = chatBusy ? "Wird nach der laufenden Antwort gesendet." :
    "Die vorige Antwort wurde unterbrochen. Du kannst die Folgefrage jetzt senden oder bearbeiten.";
  $("sendQueued").hidden = chatBusy || !queuedFollowup;
}
async function runChat(message) {
  const knownIds = new Set(JSON.parse(lastTurns || "[]").map(t => t.id));
  chatBusy = true; updateChatControls();
  $("turns").querySelector(".empty")?.remove();
  appendTurn("user", message);
  activeChatView = appendTurn("assistant", "");
  activeChatView.turn.classList.toggle("streaming", true);
  activeChatView.body.textContent = "Antwort wird vorbereitet …";
  let text = "", frame = null, completed = false;
  const paint = () => {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    const turns = $("turns");
    const atBottom = turns.scrollHeight - turns.scrollTop - turns.clientHeight < 48;
    if (activeChatView) renderMarkdown(activeChatView.body, text);
    if (atBottom) turns.scrollTop = turns.scrollHeight;
  };
  try {
    notice("");
    await streamChat(message, conversation, event => {
      if (event.type === "status" || event.type === "reset") {
        if (frame !== null) cancelAnimationFrame(frame);
        frame = null;
        text = ""; activeChatView.body.textContent = event.message || "Antwort wird vorbereitet …";
      } else if (event.type === "tool") {
        toolActivity(activeChatView, event);
      } else if (event.type === "delta") {
        text += event.text;
        if (frame === null) frame = requestAnimationFrame(paint);
      } else if (event.type === "done") { text = event.message; paint(); }
    });
    completed = true;
    activeChatView = null; lastTurns = "";
    if (refreshInFlight) await refreshInFlight.catch(() => {});
    await refresh().catch(err => notice(err.message));
  }
  catch (err) {
    if (!err.persisted) {
      const entries = unconfirmedTurns.get(conversation) || [];
      entries.push({message, knownIds}); unconfirmedTurns.set(conversation, entries);
    }
    if (activeChatView) {
      if (frame !== null) cancelAnimationFrame(frame);
      activeChatView.body.textContent = text ? text + "\n\nAntwort unterbrochen." : "Nachricht konnte nicht abgeschlossen werden.";
    }
    notice(err.message);
    lastTurns = "";
    activeChatView = null;
    if (refreshInFlight) await refreshInFlight.catch(() => {});
    await refresh().catch(() => {});
  }
  finally {
    if (frame !== null) cancelAnimationFrame(frame);
    if (activeChatView) activeChatView.turn.classList.toggle("streaming", false);
    activeChatView = null; chatBusy = false;
    updateChatControls();
  }
  if (completed && queuedFollowup) {
    const next = queuedFollowup; queuedFollowup = null;
    await runChat(next);
  }
}
$("message").onkeydown = e => {
  if (e.key === "Enter" && e.ctrlKey && !e.isComposing && !e.repeat) {
    e.preventDefault();
    $("chatForm").requestSubmit();
  }
};
$("chatForm").onsubmit = async e => {
  e.preventDefault();
  const message = $("message").value.trim();
  if (!message || queuedFollowup) return;
  $("message").value = "";
  if (chatBusy) { queuedFollowup = message; updateChatControls(); return; }
  await runChat(message);
};
$("editQueued").onclick = () => {
  if (!queuedFollowup) return;
  const draft = $("message").value;
  $("message").value = queuedFollowup + (draft ? "\n" + draft : "");
  queuedFollowup = null; updateChatControls(); $("message").focus();
};
$("sendQueued").onclick = async () => {
  if (chatBusy || !queuedFollowup) return;
  const next = queuedFollowup; queuedFollowup = null;
  await runChat(next);
};
$("newChat").onclick = async () => {
  if (chatBusy) return;
  selectConversation(newConversationId());
  $("turns").replaceChildren(el("p", "Noch keine Nachrichten.", "empty"));
  await refresh().catch(e => notice(e.message));
};
$("chatHistory").onchange = async () => {
  if (chatBusy) return;
  selectConversation($("chatHistory").value);
  $("turns").replaceChildren();
  await refresh().catch(e => notice(e.message));
};
$("approveBatch").onclick = () => approve([...selected].map(k => {
  const [id, version] = k.split(":"); return {id, version: Number(version)};
})).catch(e => notice(e.message));
$("selectAll").onclick = () => {
  for (const box of $("actions").querySelectorAll('input[type="checkbox"]')) {
    if (box.disabled) continue;
    box.checked = true; box.dispatchEvent(new Event("change"));
  }
};
$("refresh").onclick = () => refresh().catch(e => notice(e.message));
$("settingsForm").onsubmit = async e => {
  e.preventDefault();
  try {
    const policies = {};
    for (const s of $("policies").querySelectorAll("select")) policies[s.dataset.name] = s.value;
    await api("settings", {policies, model: $("model").value, context_length: Number($("contextLength").value), decision_precision: $("precision").value,
      retention_days: Number($("days").value), local_mbox: JSON.parse($("mbox").value)});
    settingsLoaded = false; await refresh(); notice("Einstellungen gespeichert.");
  } catch (err) { notice(err.message); }
};
$("clearHistory").onclick = async () => {
  if (!confirm("Alle Chatverläufe und abgeschlossenen Aktionen löschen?")) return;
  try {
    const r = await api("cleanup", {}); await refresh();
    if (!r.webui_cleared) notice("Open-WebUI-Verlauf konnte nicht vollständig gelöscht werden.");
  } catch (e) { notice(e.message); }
};
$("buildIndex").onclick = async () => {
  if (!confirm("Lesbare E-Mail-Texte in den lokalen Index kopieren? Das kann viel Speicherplatz benötigen.")) return;
  try { await api("index", {operation: "start"}); await refresh(); } catch (e) { notice(e.message); }
};
$("clearIndex").onclick = async () => {
  if (!confirm("Den lokalen E-Mail-Index löschen?")) return;
  try { await api("index", {operation: "clear"}); await refresh(); } catch (e) { notice(e.message); }
};
api("session").then(r => { csrf = r.csrf; return refresh(); }).catch(() => {});
setInterval(() => {
  if (csrf && !document.hidden) refresh().catch(() => {});
}, 4000);
document.addEventListener("visibilitychange", () => {
  if (csrf && !document.hidden) refresh().catch(() => {});
});
