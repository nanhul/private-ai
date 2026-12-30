"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const script = fs.readFileSync(path.join(__dirname, "../thunderbird/options.js"), "utf8");

function fixture(settings, fail = false) {
  const elements = new Map(), calls = [];
  const document = {getElementById(id) {
    if (!elements.has(id)) elements.set(id, {addEventListener() {}});
    return elements.get(id);
  }};
  const browser = {storage: {local: {get: async () => settings, set: async () => {}}}};
  const context = vm.createContext({document, browser, setTimeout, clearTimeout,
    bridgeKeys: async token => ({derived: token === "synthetic-token"}),
    bridgeRequest: async (...args) => { calls.push(args); if (fail) throw Error("failed");
      return {epoch: "a".repeat(32)}; }});
  vm.runInContext(script, context);
  return {elements, calls};
}

test("connection test uses a validated loopback challenge", async () => {
  const f = fixture({bridgeToken: "synthetic-token", assistantPort: 8767});
  await f.elements.get("testConnection").onclick();
  assert.equal(f.calls[0][0], "http://127.0.0.1:8767");
  assert.equal(f.calls[0][2], "/bridge/challenge");
  assert.match(f.elements.get("status").textContent, /Connected/);
});

test("invalid ports and failed authentication never reveal the token", async () => {
  const invalid = fixture({bridgeToken: "synthetic-token", assistantPort: 80});
  await invalid.elements.get("testConnection").onclick();
  assert.equal(invalid.calls.length, 0);
  const failed = fixture({bridgeToken: "synthetic-token", assistantPort: 8765}, true);
  await failed.elements.get("testConnection").onclick();
  assert.match(failed.elements.get("status").textContent, /failed/);
  assert.doesNotMatch(failed.elements.get("status").textContent, /synthetic-token/);
});
