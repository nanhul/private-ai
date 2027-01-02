"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {webcrypto} = require("node:crypto");

const source = fs.readFileSync(path.join(__dirname, "../thunderbird/background.js"), "utf8")
  .replace(/\npoll\(\);\s*$/, "\n");

function fixture() {
  const messages = Array.from({length: 245}, (_, i) => ({
    id: i + 1, folder: {id: i % 2 ? "junk" : "inbox", accountId: "local"},
    headerMessageId: `synthetic-${i}`, subject: `Message ${i}`,
    author: i % 3 ? "alice@example.invalid" : "bob@example.invalid",
    date: new Date(2027, 0, 2, 0, i), tags: []
  }));
  const queries = [];
  const browser = {
    accounts: {get: async () => ({type: "imap"})},
    storage: {local: {get: async () => ({allowRemoteBodies: false})}},
    messages: {
      query: async info => {
        queries.push(info);
        const selected = messages.filter(m => (!info.folderId || m.folder.id === info.folderId) &&
          (!info.author || m.author.toLowerCase().includes(info.author.toLowerCase())) &&
          (!info.fromDate || m.date >= info.fromDate) && (!info.toDate || m.date < info.toDate));
        return page(selected, 0);
      },
      continueList: async id => page(id.messages, id.offset),
      getFull: async () => { throw Error("Remote body access must stay disabled"); }
    }
  };
  function page(rows, offset) {
    const end = offset + 17;
    return {messages: rows.slice(offset, end), id: end < rows.length ? {messages: rows, offset: end} : null};
  }
  const context = vm.createContext({browser, crypto: webcrypto, Date});
  vm.runInContext(source, context);
  return {context, messages, queries};
}

test("live search traverses pages and folders for different senders without fetching remote bodies", async () => {
  const {context, messages} = fixture();
  for (const sender of ["alice@example.invalid", "bob@example.invalid"]) {
    for (const folder of [null, "inbox", "junk"]) {
      let cursor = null, found = [], pages = 0;
      do {
        const result = await context.search({query: sender, folder_id: folder, limit: 15, cursor});
        found.push(...result.messages.map(m => m.subject));
        cursor = result.cursor;
        assert.ok(++pages < 1000, "cursor must terminate");
      } while (cursor);
      const expected = messages.filter(m => m.author === sender && (!folder || m.folder.id === folder));
      assert.deepEqual(found.sort(), expected.map(m => m.subject).sort());
    }
  }
});

test("a cursor cannot be reused for a different query or folder", async () => {
  const {context} = fixture();
  const first = await context.search({query: "alice@example.invalid", folder_id: "inbox", limit: 1});
  assert.ok(first.cursor);
  await assert.rejects(context.search({query: "bob@example.invalid", folder_id: "inbox", limit: 1,
    cursor: first.cursor}), /cursor/i);
});

test("sender and inclusive local dates reach Thunderbird and cover every page", async () => {
  const {context, messages, queries} = fixture();
  messages.push({...messages[0], id: 999, subject: "Yesterday", date: new Date(2027, 0, 1, 23, 59)});
  messages.push({...messages[0], id: 1000, subject: "Tomorrow", date: new Date(2027, 0, 3)});
  let cursor = null, found = [];
  do {
    const result = await context.search({query: "", sender: "bob@example.invalid", from_date: "2027-01-02",
      to_date: "2027-01-02", folder_id: null, limit: 15, cursor});
    found.push(...result.messages.map(m => m.subject));
    cursor = result.cursor;
  } while (cursor);
  assert.equal(queries[0].author, "bob@example.invalid");
  assert.equal(+queries[0].fromDate, +new Date(2027, 0, 2) - 1);
  assert.equal(queries[0].toDate.getDate(), 3);
  assert.equal(found.length, 82);
  assert.ok(!found.includes("Yesterday") && !found.includes("Tomorrow"));
  await assert.rejects(context.search({query: "", from_date: "2027-02-30", limit: 15}), /date/i);
});
