const test = require("node:test");
const assert = require("node:assert/strict");
const { filterQueueActions, installQueueFilter } = require("../web/queue-filter.js");

test("hiding completed actions retains pending, executing, uncertain and unknown statuses", () => {
  const actions = ["pending", "executing", "uncertain", "success", "failed", "denied", "future"]
    .map(status => ({ status }));
  assert.deepEqual(filterQueueActions(actions, true).map(a => a.status),
    ["pending", "executing", "uncertain", "future"]);
  assert.deepEqual(filterQueueActions(actions, false), actions);
  assert.equal(actions.length, 7);
});

function fakeWindow(saved, storageFails = false) {
  const elements = [];
  const container = { replaceChildren(...children) { this.children = children; } };
  const document = {
    readyState: "complete",
    getElementById(id) { return id === "queueFilters" ? container : null; },
    createElement(tag) {
      const el = { tag, append(...children) { this.children = children; },
        addEventListener(type, handler) { this.handlers = { [type]: handler }; } };
      elements.push(el);
      return el;
    },
    createTextNode(text) { return { text }; }
  };
  const storage = {
    getItem() { if (storageFails) throw Error("blocked"); return saved; },
    setItem(key, value) { if (storageFails) throw Error("blocked"); saved = value; }
  };
  const events = [];
  return { document, localStorage: storage, Event: class { constructor(type) { this.type = type; } },
    dispatchEvent(event) { events.push(event.type); }, elements, events, saved: () => saved };
}

test("toggle restores preference, updates filter and notifies the queue", () => {
  const win = fakeWindow("false");
  installQueueFilter(win);
  const checkbox = win.elements.find(el => el.tag === "input");
  assert.equal(checkbox.checked, false);
  assert.equal(win.filterQueueActions([{ status: "success" }]).length, 1);
  checkbox.checked = true;
  checkbox.handlers.change();
  assert.equal(win.filterQueueActions([{ status: "success" }]).length, 0);
  assert.equal(win.saved(), "true");
  assert.deepEqual(win.events, ["queuefilterchange"]);
});

test("storage errors leave the toggle usable", () => {
  const win = fakeWindow(null, true);
  installQueueFilter(win);
  const checkbox = win.elements.find(el => el.tag === "input");
  assert.equal(checkbox.checked, true);
  checkbox.checked = false;
  checkbox.handlers.change();
  assert.equal(win.filterQueueActions([{ status: "success" }]).length, 1);
});
