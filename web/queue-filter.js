"use strict";

// Hide only known terminal outcomes. Uncertain actions need human attention.
(function () {
  const completed = new Set(["success", "failed", "denied"]);
  const storageKey = "private-ai.hide-completed";

  function filterQueueActions(actions, hideCompleted) {
    return hideCompleted ? actions.filter(action => !completed.has(action.status)) : actions.slice();
  }

  function installQueueFilter(win) {
    let hideCompleted = true;
    try {
      const saved = win.localStorage.getItem(storageKey);
      if (saved === "false") hideCompleted = false;
    } catch (_) {
      // The toggle still works when browser storage is unavailable.
    }

    win.filterQueueActions = actions => filterQueueActions(actions, hideCompleted);

    function mount() {
      const container = win.document.getElementById("queueFilters");
      if (!container) return;
      const label = win.document.createElement("label");
      const checkbox = win.document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = hideCompleted;
      label.append(checkbox, win.document.createTextNode(" Abgeschlossene Aktionen ausblenden"));
      const hint = win.document.createElement("small");
      hint.textContent = "Offene, laufende und unklare Aktionen bleiben sichtbar.";
      container.replaceChildren(label, hint);

      checkbox.addEventListener("change", () => {
        hideCompleted = checkbox.checked;
        try {
          win.localStorage.setItem(storageKey, String(hideCompleted));
        } catch (_) {
          // Preference persistence is optional.
        }
        win.dispatchEvent(new win.Event("queuefilterchange"));
      });
    }

    if (win.document.readyState === "loading") {
      win.document.addEventListener("DOMContentLoaded", mount, { once: true });
    } else {
      mount();
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { filterQueueActions, installQueueFilter };
  }
  if (typeof window !== "undefined") installQueueFilter(window);
})();
