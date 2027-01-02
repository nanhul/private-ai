"use strict";
// Telemetry is optional. Failed or unsupported readings must not interrupt chat.
(() => {
  const turns = document.getElementById("turns");
  const workspace = document.getElementById("workspace");
  if (!turns || !workspace) return;
  const panel = document.createElement("details");
  panel.className = "runtime-status";
  panel.open = true;
  const summary = document.createElement("summary");
  summary.textContent = "Lokaler Systemstatus";
  const values = document.createElement("dl");
  const note = document.createElement("p");
  note.className = "muted";
  note.textContent = "Kontextreserve und Tokenrate beziehen sich auf den letzten abgeschlossenen Modellaufruf. Die Reserve ist eine Schätzung.";
  panel.append(summary, values, note);
  turns.before(panel);
  const number = new Intl.NumberFormat("de-DE", {maximumFractionDigits: 1});
  const display = value => typeof value === "number" && Number.isFinite(value) ? number.format(value) : "Unbekannt";
  function show(data) {
    values.replaceChildren();
    function row(name, value) {
      const term = document.createElement("dt"), detail = document.createElement("dd");
      term.textContent = name; detail.textContent = value; values.append(term, detail);
    }
    const gpus = Array.isArray(data.gpus) ? data.gpus : [];
    if (!gpus.length) row("GPU / VRAM", "Keine NVIDIA-Messwerte verfügbar");
    for (const gpu of gpus) {
      row(gpu.name || "GPU", "Auslastung " + display(gpu.load_percent) + " % · VRAM " +
        display(gpu.used_mib) + " / " + display(gpu.total_mib) + " MiB");
    }
    row("Geladene Kontextlänge", display(data.context_length) + (data.context_length == null ? "" : " Tokens"));
    row("Geschätzte Kontextreserve", display(data.estimated_headroom) + (data.estimated_headroom == null ? "" : " Tokens"));
    row("Tokenrate", display(data.tokens_per_second) + (data.tokens_per_second == null ? "" : " Tokens/s"));
    row("Letzter Modellaufruf", data.last_generation_seconds_ago == null ? "Keine Messung" :
      "Vor " + display(data.last_generation_seconds_ago) + " s");
  }
  let busy = false;
  async function refresh() {
    if (busy || workspace.hidden || document.hidden || !panel.open) return;
    busy = true;
    try {
      const response = await fetch("/api/runtime-status", {cache: "no-store"});
      if (!response.ok) throw Error("Status unavailable");
      show(await response.json());
    } catch (_) {
      values.replaceChildren();
      const message = document.createElement("dd");
      message.textContent = "Systemstatus derzeit nicht verfügbar."; values.append(message);
    } finally { busy = false; }
  }
  panel.addEventListener("toggle", refresh);
  setInterval(refresh, 10000);
})();
