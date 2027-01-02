"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

class Node {
  constructor(tag, text = "") { this.tag = tag; this.textContent = text; this.children = []; }
  get childNodes() { return this.children; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
}
const document = {createElement: tag => new Node(tag), createTextNode: text => new Node("#text", text)};
const context = vm.createContext({document, URL});
vm.runInContext(fs.readFileSync(path.join(__dirname, "../web/markdown.js"), "utf8"), context);
function render(text) { const root = new Node("root"); context.renderMarkdown(root, text); return root; }
function all(node) { return [node, ...node.children.flatMap(all)]; }

test("renders common Markdown blocks and inline formatting", () => {
  const nodes = all(render("## Überblick\n\n- **Rechnung**\n- `Code`\n\n| A | B |\n| --- | --- |\n| x | y |\n\n> Hinweis\n\n```js\n<x>\n```"));
  for (const tag of ["h2", "ul", "li", "strong", "code", "table", "th", "td", "blockquote", "pre"])
    assert.ok(nodes.some(n => n.tag === tag), tag);
  assert.ok(nodes.some(n => n.tag === "code" && n.textContent === "<x>"));
});

test("treats HTML and unsafe links as text and permits safe links", () => {
  const nodes = all(render('<img src=x onerror=alert(1)> [bad](javascript:alert) [good](https://example.com/) [credentials](https://user@example.com/)'));
  assert.equal(nodes.some(n => n.tag === "img" || n.tag === "script"), false);
  const links = nodes.filter(n => n.tag === "a");
  assert.equal(links.length, 1);
  assert.equal(links[0].href, "https://example.com/");
  assert.equal(links[0].rel, "noopener noreferrer");
  assert.ok(nodes.some(n => n.textContent.includes("<img")));
});
