"use strict";
// Render a small Markdown subset using DOM nodes. Raw HTML is always text.
function renderMarkdown(root, source) {
  const node = (tag, text) => {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    return el;
  };
  function inline(parent, text, depth = 0) {
    if (depth > 4) { parent.append(document.createTextNode(text)); return; }
    const pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|\[[^\]\n]+\]\([^\s)]+\))/g;
    let end = 0, match;
    while ((match = pattern.exec(text))) {
      if (match.index > end) parent.append(document.createTextNode(text.slice(end, match.index)));
      const token = match[0];
      if (token.startsWith("`")) parent.append(node("code", token.slice(1, -1)));
      else if (token.startsWith("**") || token.startsWith("__")) {
        const el = node("strong"); inline(el, token.slice(2, -2), depth + 1); parent.append(el);
      } else if (token.startsWith("*")) {
        const el = node("em"); inline(el, token.slice(1, -1), depth + 1); parent.append(el);
      } else {
        const link = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(token);
        let url;
        try { url = new URL(link[2]); } catch (_) {}
        if (url && ["https:", "http:"].includes(url.protocol) && !url.username && !url.password) {
          const el = node("a"); el.href = url.href; el.target = "_blank"; el.rel = "noopener noreferrer";
          inline(el, link[1], depth + 1); parent.append(el);
        } else parent.append(document.createTextNode(token));
      }
      end = pattern.lastIndex;
    }
    if (end < text.length) parent.append(document.createTextNode(text.slice(end)));
  }
  const lines = String(source || "").replace(/\r\n?/g, "\n").split("\n");
  const fence = line => /^\s*(```+|~~~+)/.exec(line);
  const heading = line => /^\s*(#{1,6})\s+(.+)$/.exec(line);
  const list = line => /^\s*([-*+]|\d+\.)\s+(.+)$/.exec(line);
  const quote = line => /^\s*>\s?(.*)$/.exec(line);
  const cells = line => line.trim().replace(/^\||\|$/g, "").split("|").map(x => x.trim());
  const tableRule = line => line && line.includes("|") && cells(line).every(x => /^:?-{3,}:?$/.test(x));
  const block = i => fence(lines[i]) || heading(lines[i]) || list(lines[i]) || quote(lines[i]) ||
    (lines[i].includes("|") && tableRule(lines[i + 1]));
  root.replaceChildren();
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    const f = fence(line), h = heading(line), l = list(line), q = quote(line);
    if (f) {
      const code = []; i++;
      while (i < lines.length && !(fence(lines[i]) && fence(lines[i])[1][0] === f[1][0] &&
          fence(lines[i])[1].length >= f[1].length)) code.push(lines[i++]);
      if (i < lines.length) i++;
      const pre = node("pre"); pre.append(node("code", code.join("\n"))); root.append(pre);
    } else if (h) {
      const el = node("h" + h[1].length); inline(el, h[2]); root.append(el); i++;
    } else if (l) {
      const ordered = /\d/.test(l[1][0]), el = node(ordered ? "ol" : "ul");
      if (ordered) el.start = parseInt(l[1], 10);
      while (i < lines.length) {
        const item = list(lines[i]);
        if (!item || /\d/.test(item[1][0]) !== ordered) break;
        const li = node("li"); inline(li, item[2]); el.append(li); i++;
      }
      root.append(el);
    } else if (q) {
      const el = node("blockquote");
      while (i < lines.length && quote(lines[i])) {
        if (el.childNodes.length) el.append(node("br"));
        inline(el, quote(lines[i++])[1]);
      }
      root.append(el);
    } else if (line.includes("|") && tableRule(lines[i + 1])) {
      const table = node("table"), head = node("thead"), body = node("tbody");
      const row = (values, tag) => {
        const tr = node("tr");
        for (const value of values) { const td = node(tag); inline(td, value); tr.append(td); }
        return tr;
      };
      head.append(row(cells(line), "th")); i += 2;
      while (i < lines.length && lines[i].trim() && lines[i].includes("|")) body.append(row(cells(lines[i++]), "td"));
      table.append(head, body); const wrap = node("div"); wrap.className = "markdown-table";
      wrap.append(table); root.append(wrap);
    } else {
      const p = node("p"); inline(p, line); i++;
      while (i < lines.length && lines[i].trim() && !block(i)) {
        p.append(node("br")); inline(p, lines[i++]);
      }
      root.append(p);
    }
  }
}
