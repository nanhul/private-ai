"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const web = path.join(__dirname, "../web");
const html = fs.readFileSync(path.join(web, "index.html"), "utf8");
const script = fs.readFileSync(path.join(web, "app.js"), "utf8");
const markdown = fs.readFileSync(path.join(web, "markdown.js"), "utf8");

function fixture(state = {actions: [], turns: [], conversations: [], policies: {}, index: {}, bridge_connected: true}, chatResponse) {
  const elements = new Map(), listeners = new Map(), requests = [];
  class Element {
    constructor(tag) {
      this.tag = tag;
      this.children = [];
      this.attributes = {};
      this.dataset = {};
      this.classList = {toggle() {}};
    }
    get childNodes() { return this.children; }
    querySelector() { return null; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    setAttribute(name, value) { this.attributes[name] = value; }
    querySelectorAll() { return []; }
    focus() { this.focused = true; }
  }
  for (const match of html.matchAll(/\bid="([^"]+)"/g)) elements.set(match[1], new Element("element"));
  const document = {
    hidden: false,
    getElementById(id) {
      if (!elements.has(id)) throw Error("Unknown element: " + id);
      return elements.get(id);
    },
    createElement: tag => new Element(tag),
    createTextNode: text => ({textContent: text}),
    addEventListener(name, fn) { listeners.set("document:" + name, fn); }
  };
  const location = {hash: ""};
  const window = {addEventListener(name, fn) { listeners.set(name, fn); }};
  let confirmed = true;
  const fetch = async (url, options) => {
    if (url === "/api/session") return new Promise(() => {});
    requests.push({url, options});
    if (url === "/api/chat/stream" && chatResponse) return chatResponse();
    const data = url.startsWith("/api/state?")
      ? state
      : {status: "denied"};
    return {ok: true, status: 200, json: async () => data};
  };
  const storage = new Map();
  const sessionStorage = {getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value)};
  const context = vm.createContext({document, window, location, fetch, sessionStorage, crypto: require("node:crypto").webcrypto,
    confirm: () => confirmed, alert() {}, setInterval() {}, URL, TextDecoder,
    requestAnimationFrame: fn => setTimeout(fn, 0), cancelAnimationFrame: clearTimeout});
  vm.runInContext(markdown, context);
  vm.runInContext(script, context);
  return {context, elements, requests, location, listeners, storage, setConfirm(value) { confirmed = value; }};
}

test("new chats are isolated and previous chats remain selectable", async () => {
  const f = fixture({actions: [], turns: [], conversations: [{id: "legacy", updated: 1700000000}],
    policies: {}, index: {}, bridge_connected: false});
  const first = f.storage.get("private-ai-conversation");
  assert.match(first, /^[0-9a-f]{32}$/);
  await f.context.refreshState();
  assert.equal(f.elements.get("bridgeHelp").hidden, false);
  assert.equal(f.elements.get("chatHistory").children[1].value, "legacy");
  await f.elements.get("newChat").onclick();
  const second = f.storage.get("private-ai-conversation");
  assert.notEqual(first, second);
  f.elements.get("chatHistory").value = "legacy";
  await f.elements.get("chatHistory").onchange();
  assert.equal(f.storage.get("private-ai-conversation"), "legacy");
  assert.ok(f.requests.some(r => r.url === "/api/state?conversation=legacy"));
});

test("submitting shows the message immediately and renders the streamed answer", async () => {
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  const f = fixture(undefined, () => pending);
  f.elements.get("message").value = "Hallo";
  const submitted = f.elements.get("chatForm").onsubmit({preventDefault() {}});
  assert.equal(f.elements.get("message").value, "");
  assert.equal(f.elements.get("turns").children[0].children[1].textContent, "Hallo");
  assert.equal(f.elements.get("send").textContent, "Folgefrage vormerken");
  const bytes = new TextEncoder().encode('{"type":"delta","text":"## Grüße"}\n{"type":"done","message":"## Grüße"}\n');
  const body = new ReadableStream({start(controller) {
    for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
    controller.close();
  }});
  release({ok: true, body});
  await submitted;
  assert.equal(f.elements.get("send").disabled, false);
  assert.ok(f.requests.some(r => r.url === "/api/chat/stream"));
});

function streamed(events) {
  const bytes = new TextEncoder().encode(events.map(e => JSON.stringify(e) + "\n").join(""));
  return {ok: true, body: new ReadableStream({start(c) { c.enqueue(bytes); c.close(); }})};
}

test("follow-up waits for the current response and is sent sequentially", async () => {
  let release, calls = 0;
  const pending = new Promise(resolve => { release = resolve; });
  const f = fixture(undefined, () => ++calls === 1 ? pending : streamed([{type: "done", message: "Zwei"}]));
  f.elements.get("message").value = "Eins";
  const first = f.elements.get("chatForm").onsubmit({preventDefault() {}});
  f.elements.get("message").value = "Danach";
  await f.elements.get("chatForm").onsubmit({preventDefault() {}});
  assert.equal(calls, 1);
  assert.equal(f.elements.get("queuedFollowup").hidden, false);
  assert.equal(f.elements.get("queuedText").textContent, "Danach");
  release(streamed([{type: "done", message: "Eins fertig"}]));
  await first;
  assert.equal(calls, 2);
  assert.deepEqual(f.requests.filter(r => r.url === "/api/chat/stream").map(r => JSON.parse(r.options.body).message), ["Eins", "Danach"]);
  assert.equal(f.elements.get("queuedFollowup").hidden, true);
});

test("tool activity shows running and final status, including historical errors", () => {
  const f = fixture();
  const view = f.context.appendTurn("assistant", "Antwort");
  f.context.toolActivity(view, {type: "tool", name: "search_messages", state: "running"});
  assert.equal(view.activity.details.open, true);
  f.context.toolActivity(view, {type: "tool", name: "search_messages", state: "error", message: "Zeitüberschreitung"});
  assert.equal(view.activity.items.length, 1);
  assert.match(view.activity.items[0].node.textContent, /Fehlgeschlagen.*Zeitüberschreitung/);
  const historical = f.context.appendTurn("assistant", "Fehler", [
    {type: "tool", name: "list_tags", state: "success"}
  ]);
  assert.match(historical.activity.items[0].node.textContent, /Erledigt/);
});

test("an unconfirmed network failure keeps the question visible across refreshes", async () => {
  const f = fixture(undefined, () => { throw Error("Verbindung unterbrochen"); });
  f.elements.get("message").value = "Frage bleibt";
  await f.elements.get("chatForm").onsubmit({preventDefault() {}});
  await f.context.refreshState();
  const turns = f.elements.get("turns").children;
  assert.equal(turns[0].children[1].textContent, "Frage bleibt");
  assert.match(turns[1].children[1].children[0].children[0].textContent, /Übertragung nicht bestätigt/);
});

test("panes support mouse and keyboard navigation", () => {
  const f = fixture();
  f.elements.get("tab-queue").onclick();
  assert.equal(f.elements.get("pane-chat").hidden, true);
  assert.equal(f.elements.get("pane-queue").hidden, false);
  assert.equal(f.elements.get("tab-queue").attributes["aria-selected"], "true");
  assert.equal(f.location.hash, "queue");
  let prevented = false;
  f.elements.get("tab-queue").onkeydown({key: "ArrowRight", preventDefault() { prevented = true; }});
  assert.equal(prevented, true);
  assert.equal(f.elements.get("pane-admin").hidden, false);
  assert.equal(f.elements.get("tab-admin").focused, true);
  assert.equal(f.elements.get("tab-queue").tabIndex, -1);
});

test("denial requires confirmation and sends the exact action version", async () => {
  const f = fixture();
  vm.runInContext('csrf = "synthetic-csrf";', f.context);
  const action = {id: "synthetic-action", version: 3};
  f.setConfirm(false);
  await f.context.deny(action);
  assert.equal(f.requests.length, 0);
  f.setConfirm(true);
  await f.context.deny(action);
  const request = f.requests.find(r => r.url === "/api/deny");
  assert.ok(request);
  assert.deepEqual(JSON.parse(request.options.body), action);
  assert.equal(request.options.headers["X-CSRF-Token"], "synthetic-csrf");
  assert.equal(f.requests.some(r => r.url === "/api/approve"), false);
});

test("generic pending actions show their arguments before approval", () => {
  const f = fixture();
  const parent = {children: [], append(...children) { this.children.push(...children); }};
  const action = {function: "classify_message", status: "pending",
    args: {reference: "demo:1", labels: ["Invoice"]}};
  f.context.describe(action, parent, []);
  const info = parent.children[0];
  assert.equal(info.children[0].textContent, "Vorgeschlagene Argumente:");
  assert.deepEqual(JSON.parse(info.children[1].textContent), action.args);
});
