import { h, $ } from "./dom.js";
import { detectAndSetLocation, resetLocationToHome } from "./location_ctl.js";
import { tabIcon } from "./icons.js";
import { isAdvancedExperience } from "./experience_mode.js";

import { canEdit } from "./permissions.js";

let _headlessAdmin = false;
export function setHeadlessAdmin(enabled) {
  _headlessAdmin = Boolean(enabled);
}

export const TABS = [
  ["create", "AI DJ & Shootout", "✦"],
  ["pulse", "Flow", "☼"],
  ["fitness", "Fit", "♡"],
  ["picks", "Picks", "♪"],
  ["discover", "Crate Digger", "✧"],
  ["library", "Playlists & Archive", "☰"],
  ["settings", "Smart Setup", "⚙"],
  ["connections", "Remote Access", "⌁"],
  ["status", "System Status", "◉"],
];

// Mac-style primary tabs; the last one groups the settings-area routes behind a sidebar.
const SETTINGS_GROUP = ["settings", "settings-ai", "settings-cadence", "settings-fitness", "settings-theme", "connections", "status", "settings-vault", "settings-help"];
const SUBNAV_GROUPS = ["SOURCES & CURATION", "AUTOMATION & APPEARANCE", "SYSTEM & PLATFORM"];
const SUBNAV = [
  [0, "settings", "Music Sources & Sync", "Media Servers, Graphs & Sync", "settings-sources"],
  [0, "settings-ai", "AI Curators & Models", "Gemini, ChatGPT & Claude Keys", "settings-ai"],
  [0, "settings-cadence", "Flow & Guardrails", "Schedule, Weather & Genres", "settings-cadence"],
  [0, "settings-fitness", "Fitness & Biometrics", "Baselines, Wearables & Resistance", "settings-fitness"],
  [1, "settings-theme", "Theme Studio & Palettes", "Live preview, custom colors & tokens", "settings-theme"],
  [1, "connections", "Remote Web Access", "Browser control, pairing & history", "settings-connections"],
  [2, "status", "Diagnostics & Logs", "Providers, jobs & system status", "settings-status"],
  [2, "settings-vault", "Vault & Backups", "Headless credentials & backups", "settings-status"],
  [2, "settings-help", "Help & Setup Guide", "Ecosystem Guide, Setup & Docs", "settings-help"],
];

export function nav(cur) {
  const n = $("nav");
  if (!n) return;
  n.replaceChildren();
  const inSettings = SETTINGS_GROUP.includes(cur);
  const isAdvanced = isAdvancedExperience();
  const primary = TABS.filter((t) => !SETTINGS_GROUP.includes(t[0]) || t[0] === "settings");
  primary.forEach(([id, label, ico]) => {
    const isSettings = id === "settings";
    const active = isSettings ? inSettings : id === cur;
    const displayLabel = isSettings ? "Settings" : (id === "create" && !isAdvanced ? "AI DJ" : label);
    n.append(
      h("button", {
        type: "button",
        "aria-current": active ? "page" : null,
        onclick: () => { location.hash = id; },
      }, tabIcon(id, ico), h("span", { class: "nav-label" }, displayLabel))
    );
  });
  const sub = $("subnav");
  if (!sub) return;
  sub.hidden = !inSettings;
  document.body.classList.toggle("has-subnav", inSettings);
  if (!inSettings) return;
  const modeKey = `${isAdvanced ? "adv" : "ess"}-${_headlessAdmin && canEdit() ? "adm" : "std"}`;
  if (sub.dataset.built === "1" && sub.dataset.mode === modeKey) {
    for (const btn of sub.querySelectorAll("button[data-route]")) {
      if (btn.dataset.route === cur) btn.setAttribute("aria-current", "page");
      else btn.removeAttribute("aria-current");
    }
    return;
  }
  sub.replaceChildren();
  let lastGroup = -1;
  SUBNAV.filter(([, id]) => (isAdvanced || id !== "status") && (id !== "settings-vault" || (_headlessAdmin && canEdit()))).forEach(([grp, id, label, caption, iconId]) => {
    if (grp !== lastGroup) { lastGroup = grp; sub.append(h("div", { class: "sub-group" }, SUBNAV_GROUPS[grp])); }
    sub.append(
      h("button", { type: "button", "data-route": id, "aria-current": id === cur ? "page" : null, onclick: () => { location.hash = id; } },
        tabIcon(iconId || id, "•"),
        h("span", { class: "sub-text" }, h("b", {}, label), h("small", {}, caption)))
    );
  });
  sub.dataset.built = "1";
  sub.dataset.mode = modeKey;
}

export function initShortcuts() {
  window.addEventListener("keydown", (e) => {
    // Ignore input fields
    const target = e.target;
    if (target && (target.tagName === "INPUT" || target.tagName === "SELECT" || target.tagName === "TEXTAREA" || target.isContentEditable)) {
      if (e.key === "Escape") target.blur();
      return;
    }

    // Command palette Cmd+K / Ctrl+K
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      openCommandPalette();
      return;
    }

    // Quick tab switches with 1..9, 0
    if (!e.metaKey && !e.ctrlKey && !e.altKey) {
      const num = parseInt(e.key, 10);
      if (!isNaN(num)) {
        const idx = num === 0 ? 9 : num - 1;
        if (TABS[idx]) {
          e.preventDefault();
          location.hash = TABS[idx][0];
        }
      } else if (e.key === "r" || e.key === "R") {
        e.preventDefault();
        import("../app.js").then((m) => {
          m.clearViewCache();
          import("./dom.js").then((d) => d.clearApiCache());
          m.route(true);
        });
      } else if (e.key === "?") {
        e.preventDefault();
        openShortcutsModal();
      }
    }
  });
}

export function openCommandPalette() {
  import("./sheet.js").then(({ showSheet, hideSheet }) => {
    const input = h("input", {
      type: "search",
      class: "palette-search",
      placeholder: "Search tabs, settings, and commands…",
      autofocus: true,
    });
    const list = h("div", { class: "palette-list" });

    const items = [
      ...TABS.map(([id, label]) => ({
        title: `Go to ${label}`,
        category: "Navigation",
        action: () => { location.hash = id; hideSheet(); },
      })),
      { title: "Generate Flow", category: "Actions", action: () => { location.hash = "pulse"; hideSheet(); } },
      { title: "Review Staged Mix", category: "Actions", action: () => { location.hash = "staged"; hideSheet(); } },
      { title: "Compare & Review Staged (A/B)", category: "Actions", action: () => { location.hash = "preview"; hideSheet(); } },
      { title: "Picks", category: "Actions", action: () => { location.hash = "picks"; hideSheet(); } },
      { title: "Crate Digger (Discover)", category: "Actions", action: () => { location.hash = "discover"; hideSheet(); } },
      { title: "A/B Shootout Lab", category: "Actions", action: () => { location.hash = "shootout"; hideSheet(); } },
      { title: "Sync Library", category: "Sync", action: () => { location.hash = "status"; hideSheet(); } },
      { title: "Settings & AI Models", category: "Settings", action: () => { location.hash = "settings"; hideSheet(); } },
      { title: "Use My Location (24h Travel Override)", category: "Actions", action: () => { hideSheet(); detectAndSetLocation(); } },
      { title: "Reset Weather Location to Home", category: "Actions", action: () => { hideSheet(); resetLocationToHome(); } },
      { title: "Help & Setup Guide", category: "Settings", action: () => { location.hash = "settings-help"; hideSheet(); } },
    ];

    const render = (query) => {
      const q = query.trim().toLowerCase();
      const filtered = q ? items.filter((it) => it.title.toLowerCase().includes(q) || it.category.toLowerCase().includes(q)) : items;
      list.replaceChildren(
        ...filtered.map((it) =>
          h("button", {
            type: "button",
            class: "palette-item",
            onclick: it.action,
          },
            h("span", { class: "palette-item-title" }, it.title),
            h("span", { class: "chip sm" }, it.category)
          )
        )
      );
    };

    input.oninput = () => render(input.value);
    render("");

    showSheet("Command Palette", h("div", { class: "palette-wrap" }, input, list));
    setTimeout(() => input.focus(), 50);
  });
}

export function openShortcutsModal() {
  import("./sheet.js").then(({ showSheet }) => {
    const table = h("table", { class: "shortcuts-table" },
      h("tr", {}, h("th", {}, "1 – 9, 0"), h("td", {}, "Jump directly to tab 1 through 10")),
      h("tr", {}, h("th", {}, "Cmd+K / Ctrl+K"), h("td", {}, "Open Command Palette")),
      h("tr", {}, h("th", {}, "R"), h("td", {}, "Refresh current view")),
      h("tr", {}, h("th", {}, "?"), h("td", {}, "Show keyboard shortcuts")),
      h("tr", {}, h("th", {}, "Esc"), h("td", {}, "Close modal or dismiss focus"))
    );
    showSheet("Keyboard Shortcuts", table);
  });
}
