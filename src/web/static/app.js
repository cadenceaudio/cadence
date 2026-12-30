"use strict";

import { $, store, h, toast, api, KEY, setKey, fmtTs } from "./ui/dom.js";
import { TABS, nav, initShortcuts, setHeadlessAdmin } from "./ui/router.js";
import { refreshJobs } from "./ui/jobs_indicator.js";
import { initNowPlaying, hideNowPlaying, setRemoteViewActive } from "./ui/now_playing.js";
import { skeletonCard } from "./ui/skeleton.js";
import { canEdit, setCanEdit, READ_ONLY_HINT } from "./ui/permissions.js";
import { initHeaderMenu } from "./ui/header_menu.js";

import { renderCreateView } from "./views/create.js";
import { renderStagedView } from "./views/staged.js";
import { renderPulseView } from "./views/pulse.js";
import { renderPlaylistsView } from "./views/playlists.js";
import { renderDiscoverView } from "./views/discover.js";
import { renderPicksView } from "./views/genres.js";
import { renderFitnessView } from "./views/fitness.js";
import { renderShootoutView } from "./views/shootout.js";
import { renderSettingsView, renderSettingsSection } from "./views/settings.js";
import { renderConnectionsView } from "./views/connections.js";
import { renderStatusView } from "./views/status.js";
import { renderPreviewView } from "./views/preview.js";
import { renderRemoteView, unmountRemoteView, setLastNonRemoteRoute } from "./views/remote.js";

export { api };

const VIEW_RENDERERS = {
  create: renderCreateView,
  staged: renderStagedView,
  preview: renderPreviewView,
  remote: renderRemoteView,
  pulse: renderPulseView,
  library: renderPlaylistsView,
  picks: renderPicksView,
  discover: renderDiscoverView,
  fitness: renderFitnessView,
  shootout: renderShootoutView,
  settings: renderSettingsView,
  "settings-ai": renderSettingsSection("ai"),
  "settings-cadence": renderSettingsSection("cadence"),
  "settings-fitness": renderSettingsSection("fitness"),
  "settings-theme": renderSettingsSection("theme"),
  "settings-vault": renderSettingsSection("vault"),
  "settings-help": renderSettingsSection("help"),
  connections: renderConnectionsView,
  status: renderStatusView,
};

export function showPair(msg) {
  document.body.classList.remove("remote-mode");
  setRemoteViewActive(false);
  unmountRemoteView();
  hideNowPlaying();
  $("app").hidden = true;
  $("pair").hidden = false;
  $("pairErr").textContent = msg || "";
  setKey("");
}

// ---- Themes ---------------------------------------------------------------------
let THEMES = [];

function applyTheme() {
  const currentId = store.get("cadence.theme");
  const t = THEMES.find((x) => x.id === currentId) || THEMES[0];
  const root = document.documentElement;
  const s = root.style;
  const mode = store.get("cadence.mode") || "auto";
  root.dataset.mode = mode;

  const isLight = mode === "light" ||
    (mode === "auto" && window.matchMedia && window.matchMedia("(prefers-color-scheme: light)").matches);

  if (t) {
    const modeBlock = isLight ? (t.light || {}) : (t.dark || {});

    if (isLight && t.mono) {
      s.setProperty("--accent", "#14151a");
      s.setProperty("--accent2", "#646872");
    } else {
      const acc = modeBlock.accent || t.accent;
      if (acc) s.setProperty("--accent", acc);
      const acc2 = t.accent2;
      if (acc2) s.setProperty("--accent2", acc2);
    }

    const canvas = modeBlock.canvas;
    if (canvas) {
      s.setProperty("--canvas", canvas);
      s.setProperty("--bg", canvas);
    } else {
      s.removeProperty("--canvas");
      s.removeProperty("--bg");
    }

    const sidebar = modeBlock.sidebar;
    if (sidebar) s.setProperty("--sidebar", sidebar);
    else s.removeProperty("--sidebar");

    const card = modeBlock.card || (!isLight ? t.surface : null);
    if (card) s.setProperty("--surface", card);
    else s.removeProperty("--surface");

    const border = modeBlock.border || (!isLight ? (t.cardBorder || t.card_border) : null);
    if (border) s.setProperty("--card-border", border);
    else s.removeProperty("--card-border");

    const badge = modeBlock.badge_fill || (!isLight ? (t.badgeFill || t.badge_fill) : null);
    if (badge) s.setProperty("--badge-fill", badge);
    else s.removeProperty("--badge-fill");

    const well = modeBlock.well;
    if (well) s.setProperty("--well", well);
    else s.removeProperty("--well");

    const txt = modeBlock.text || t.text;
    if (txt) s.setProperty("--text", txt);
    else s.removeProperty("--text");

    if (t.card_radius != null) {
      s.setProperty("--r-card", `${t.card_radius}px`);
      s.setProperty("--r", `${t.card_radius}px`);
    } else if (t.shape === "sharp") {
      s.setProperty("--r-card", "4px");
      s.setProperty("--r", "4px");
    } else if (t.shape === "native") {
      s.setProperty("--r-card", "10px");
      s.setProperty("--r", "10px");
    } else {
      s.removeProperty("--r-card");
      s.removeProperty("--r");
    }

    if (t.control_radius != null) {
      s.setProperty("--r-control", `${t.control_radius}px`);
    } else if (t.shape === "sharp") {
      s.setProperty("--r-control", "4px");
    } else if (t.shape === "native") {
      s.setProperty("--r-control", "8px");
    } else {
      s.removeProperty("--r-control");
    }

    if (t.label_style === "normal") {
      s.setProperty("--label-tracking", "normal");
    } else {
      s.removeProperty("--label-tracking");
    }

    if (t.icon) s.setProperty("--icon-color", t.icon);
  }

  const effectiveCanvas = getComputedStyle(root).getPropertyValue("--canvas").trim() || (isLight ? "#f5f5f5" : "#0a0a0b");
  const tc = document.querySelector("meta[name=theme-color]");
  if (tc) tc.content = effectiveCanvas;
  const isMono = t && (t.mono || t.isMonochrome);
  if (isMono) root.dataset.mono = "true"; else delete root.dataset.mono;
  s.setProperty("--on-accent", isMono ? (isLight ? "#fff" : "#000") : (isLight ? "#fff" : "#111"));
}

function populateThemeSelect() {
  const sel = $("theme");
  sel.replaceChildren();
  THEMES.forEach((t) => sel.append(h("option", { value: t.id }, t.name)));
  sel.value = store.get("cadence.theme") || (THEMES[0] && THEMES[0].id) || "";
  $("mode").value = store.get("cadence.mode") || "auto";
  sel.onchange = () => { store.set("cadence.theme_manual", "1"); store.set("cadence.theme", sel.value); applyTheme(); };
  $("mode").onchange = () => { store.set("cadence.mode", $("mode").value); applyTheme(); };
  applyTheme();
}

async function loadThemeTable() {
  try { THEMES = await (await fetch("/themes.json")).json(); } catch (e) { THEMES = []; }
  populateThemeSelect();
}

async function syncThemePref() {
  try {
    const pref = await api("theme_pref");
    if (pref && pref.success) {
      store.set("cadence.use24h", Boolean(pref.use_24h));
      if (pref.theme_id) {
        const idx = THEMES.findIndex((t) => t.id === pref.theme_id);
        const obj = { id: pref.theme_id, name: pref.name || "Custom Palette", accent: pref.accent, accent2: pref.accent2, surface: pref.surface, cardBorder: pref.card_border, badgeFill: pref.badge_fill, shape: pref.shape, card_radius: pref.card_radius, control_radius: pref.control_radius, label_style: pref.label_style, mono: pref.mono, light: pref.light, dark: pref.dark };
        if (idx >= 0) THEMES[idx] = { ...THEMES[idx], ...obj };
        else THEMES.unshift(obj);
        if (!store.get("cadence.theme_manual")) store.set("cadence.theme", pref.theme_id);
      }
      populateThemeSelect();
    }
  } catch (e) {}
}

// ---- Routing & View Caching -----------------------------------------------------
let activeRouteId = "";
let routeSeq = 0;
const VIEW_DOM_CACHE = new Map();

export function clearViewCache() {
  VIEW_DOM_CACHE.clear();
}

export async function route(bypassCache = false) {
  if (window.__cadenceJobLeftView) {  // a background job finished after the user left its section
    window.__cadenceJobLeftView = false;
    return;
  }
  refreshJobs();  // cheap; catches jobs started elsewhere (another device, before a reload)
  let id = location.hash.replace("#", "").split("?")[0];
  if (!id) {
    let p = {};
    try { p = await api("pending"); } catch (e) { if (e.message === "auth") return; }
    id = p.has_pending ? "library" : "create";
  }

  let navId = id;
  if (id === "staged" || id === "shootout" || id === "preview") {
    navId = "library";
  }

  const isRemote = id === "remote";
  if (!isRemote) { setLastNonRemoteRoute(id); unmountRemoteView(); }
  document.body.classList.toggle("remote-mode", isRemote);
  setRemoteViewActive(isRemote);

  activeRouteId = id;
  const seq = ++routeSeq;
  nav(navId);
  const tabItem = TABS.find((t) => t[0] === navId) || TABS[0];
  document.title = isRemote ? "Continuum Remote" : ("Continuum — " + (navId.startsWith("settings") ? "Settings" : tabItem[1]));

  const view = $("view");
  const cached = (!bypassCache && !isRemote) ? VIEW_DOM_CACHE.get(id) : null;
  let rendered = false;
  let skeletonTimer = null;
  if (cached) {
    view.replaceChildren(cached);
  } else {
    // Delay skeleton by 120ms so fast/cached transitions paint immediately with zero clobber race.
    skeletonTimer = setTimeout(() => {
      if (!rendered && routeSeq === seq) view.replaceChildren(skeletonCard(3));
    }, 120);
  }

  try {
    let el;
    if (id === "shootout") {
      el = await renderPlaylistsView(3);
    } else {
      const renderer = VIEW_RENDERERS[id] || renderCreateView;
      el = await renderer();
    }
    rendered = true;
    if (skeletonTimer) clearTimeout(skeletonTimer);
    if (routeSeq === seq && activeRouteId === id) {
      if (!isRemote) VIEW_DOM_CACHE.set(id, el);
      view.replaceChildren(el);
    }
  } catch (e) {
    rendered = true;
    if (skeletonTimer) clearTimeout(skeletonTimer);
    if (e.message !== "auth" && routeSeq === seq) {
      view.replaceChildren(
        h("div", { class: "card" },
          h("p", { class: "err" }, "Something went wrong: " + e.message)
        )
      );
    }
  }
  if (routeSeq === seq) view.focus({ preventScroll: true });
}

// ---- Alerts ---------------------------------------------------------------------
let alertSeen = parseFloat(store.get("cadence.alertsSeen") || "0") || 0;
// Persisted (not just in-memory) so a page reload doesn't re-toast an alert already shown once.
let alertsToasted = parseFloat(store.get("cadence.alertsToasted") || "0") || 0;
const ALERT_TOAST_MAX_AGE_S = 600; // don't toast something that happened a while ago, e.g. before a reload

async function pollAlerts() {
  if (!KEY || $("app").hidden) return;
  let r;
  try { r = await api("alerts?since=" + alertSeen); } catch (e) { return; }
  if (!r.success) return;
  const n = (r.alerts || []).length;
  $("bell").hidden = n === 0;
  $("bellCount").textContent = n ? String(n) : "";
  const latest = n ? r.alerts[0] : null;
  if (latest && latest.ts > alertsToasted) {
    alertsToasted = latest.ts;
    store.set("cadence.alertsToasted", String(alertsToasted));
    if (Date.now() / 1000 - latest.ts < ALERT_TOAST_MAX_AGE_S) toast(latest.text);
  }
}

window.addEventListener("cadence:alerts-updated", (ev) => { const ts = Number(ev.detail?.seenTs || Date.now() / 1000); if (ts > alertSeen) { alertSeen = ts; store.set("cadence.alertsSeen", String(alertSeen)); } $("bell").hidden = true; $("bellCount").textContent = ""; pollAlerts(); });

// ---- Authentication & Boot ------------------------------------------------------
function extractCredential(v) {
  v = (v || "").trim();
  try { const j = JSON.parse(v); if (j && j.key) return String(j.key); } catch (e) {}
  const m = v.match(/[#&](key|code)=([^&\s"]+)/);
  return m ? decodeURIComponent(m[2]) : v;
}

async function submitCredential(v) {
  v = extractCredential(v);
  if (/^[A-Za-z2-9]{4}-?[A-Za-z2-9]{4}$/.test(v)) {
    const r = await fetch("/api/pair", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ code: v })
    });
    const d = await r.json().catch(() => ({}));
    if (!d.success) { showPair(d.error || "Pairing failed"); return false; }
    setKey(d.token);
  } else {
    setKey(v);
  }
  return true;
}

let jobsTimer = null, alertsTimer = null;
async function boot2() {
  if (!KEY) return showPair("");
  let ping;
  try { ping = await api("ping"); } catch (e) { return; }
  if (!ping.success) return showPair(ping.error || "");

  $("pair").hidden = true;
  $("app").hidden = false;
  setCanEdit(ping.can_edit); setHeadlessAdmin(Boolean(ping.headless_admin));
  const hostEl = $("host");
  hostEl.className = "chip ok sm";
  hostEl.title = canEdit() ? "" : READ_ONLY_HINT;
  hostEl.replaceChildren(
    h("span", { style: "display:inline-block;width:6px;height:6px;border-radius:50%;background:#34c759;margin-right:4px" }),
    (ping.name || "Connected") + (canEdit() ? "" : " · Read-only")
  );

  syncThemePref();
  route();
  initNowPlaying();
  refreshJobs();  // shows jobs already running (started before a reload, or from another device)
  clearInterval(jobsTimer);
  jobsTimer = setInterval(refreshJobs, 30000);
  pollAlerts();
  clearInterval(alertsTimer);
  alertsTimer = setInterval(pollAlerts, 30000);
}

async function boot() {
  await loadThemeTable();
  initShortcuts();

  const m = location.hash.match(/key=([^&]+)/);
  const c = location.hash.match(/code=([^&]+)/);
  if (m) {
    setKey(decodeURIComponent(m[1]));
    history.replaceState(null, "", location.pathname);
  }

  $("remoteBtn").onclick = () => { location.hash = "remote"; };
  initHeaderMenu();
  $("bell").onclick = () => { location.hash = "connections"; };
  $("logout").onclick = async () => {
    if (!confirm("Sign out of this browser? To sign back in you need the pairing key from iCloud Drive or a new pairing code from the Mac.")) return;
    try { await api("logout", {}); } catch (e) {}
    showPair("You are signed out of this browser.");
  };

  $("pairForm").onsubmit = async (e) => {
    e.preventDefault();
    const v = $("pairKey").value.trim();
    if (await submitCredential(v)) boot2();
  };

  if (c) {
    history.replaceState(null, "", location.pathname);
    if (await submitCredential(decodeURIComponent(c[1]))) return boot2();
  }

  boot2();
}

// Condense the pinned header once the page has scrolled a little (hysteresis avoids flicker).
let _scrolled = false;
window.addEventListener("scroll", () => {
  const y = window.scrollY;
  const next = _scrolled ? y > 20 : y > 80;
  if (next !== _scrolled) { _scrolled = next; document.body.classList.toggle("scrolled", next); }
}, { passive: true });

window.addEventListener("hashchange", () => {
  if (KEY && !$("app").hidden) route();
});

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyTheme);

boot();
