/**
 * Safe DOM builder, local storage helpers, and form control utilities.
 * Strictly vanilla JS with no third-party libraries.
 */
import { toast } from "./toast.js";
import { explainDenied } from "./permissions.js";
export { toast };

export const $ = (id) => document.getElementById(id);

export const store = {
  get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch (e) {} },
  del(k) { try { localStorage.removeItem(k); } catch (e) {} },
};

export let KEY = store.get("cadence.key") || "";
export function setKey(k) {
  KEY = k || "";
  if (k) store.set("cadence.key", k);
  else store.del("cadence.key");
}

const API_CACHE = new Map();
const INFLIGHT_GET = new Map();
const CACHE_TTL_MS = 30000;
const LONG_TTL_MS = 120000;
const LONG_TTL_PREFIXES = ["app_settings", "models_catalog", "fit_genres", "theme_pref", "taste_profile", "vibes"];
const NO_CACHE_PREFIXES = ["jobs", "alerts", "now_playing", "ping"];
const isNoCache = (path) => NO_CACHE_PREFIXES.some((p) => path === p || path.startsWith(p + "/") || path.startsWith(p + "?"));
const ttlFor = (path) => LONG_TTL_PREFIXES.some((p) => path === p || path.startsWith(p + "?")) ? LONG_TTL_MS : CACHE_TTL_MS;

const POST_INVALIDATION = {
  playback_control: [],
  rate_track: [],
  delete_playlist: ["playlists", "archived", "status"],
  delete_archived: ["archived", "playlists", "status"],
  rate_pulse_mix: ["pulse_history", "status"],
  rate_archived_playlist: ["archived", "status"],
  rate_active_playlist: ["playlists", "status"],
  reset_mix_ratings: ["status", "playlists", "archived", "pulse_history"],
  clear_daily_pulse_history: ["pulse_history", "status"],
  skip_next_shift: ["status"],
  app_settings_update: ["app_settings", "status"],
  queue_park: ["pending", "queue", "status"],
  queue_activate: ["pending", "queue", "status"],
  queue_discard: ["queue", "status"],
  clear_pending: ["pending", "status"],
  swap_pending: ["pending", "status"],
  move_track: ["pending"],
  add_track: ["pending"],
  remove_track: ["pending"],
  swap_track: ["pending"],
  set_staged_bridges: ["pending"],
  picks_publish: ["picks_status", "playlists", "archived"],
  picks_publish_today: ["picks_status", "playlists", "archived"],
  picks_refresh_pushed: ["picks_status", "playlists"],
  picks_remove: ["picks_status", "playlists"],
  picks_prefs: ["genre_picks", "status"],
  personal_mix_publish: ["personal_mix_status", "playlists", "archived"],
  personal_mix_publish_enabled: ["personal_mix_status", "playlists", "archived"],
  personal_mix_refresh_pushed: ["personal_mix_status", "playlists"],
  personal_mix_remove: ["personal_mix_status", "playlists"],
  fit_genres_set: ["fit_genres", "fit_routine_suggestions", "status"],
  fit_routine_clear: ["fit_routine_suggestions", "hevy_routines"],
  wishlist_add: ["wishlist", "last_discoveries"],
  wishlist_remove: ["wishlist", "last_discoveries"],
  wishlist_dismiss: ["wishlist", "last_discoveries"],
  wishlist_clear_acquired: ["wishlist", "last_discoveries"],
};

export function clearApiCache(prefix = "") {
  if (!prefix) API_CACHE.clear();
  else {
    for (const k of API_CACHE.keys()) {
      if (k.startsWith(prefix)) API_CACHE.delete(k);
    }
  }
}

export async function api(path, body, opts = {}) {
  const isGet = body === undefined;
  const cacheable = isGet && !isNoCache(path);
  if (cacheable && !opts.bypassCache && API_CACHE.has(path)) {
    const entry = API_CACHE.get(path);
    if (Date.now() - entry.ts < ttlFor(path)) {
      return structuredClone(entry.data);
    }
  }

  if (isGet && !opts.bypassCache && INFLIGHT_GET.has(path)) {
    return structuredClone(await INFLIGHT_GET.get(path));
  }

  const reqOpts = { headers: { Authorization: "Bearer " + KEY } };
  if (!isGet) {
    reqOpts.method = "POST";
    reqOpts.headers["Content-Type"] = "application/json";
    reqOpts.body = JSON.stringify(body);
    const scopes = POST_INVALIDATION[path.split("?")[0]];
    if (scopes === undefined) clearApiCache();
    else scopes.forEach((p) => clearApiCache(p));
  }

  const runFetch = (async () => {
    const r = await fetch("/api/" + path, reqOpts);
    let data = {};
    try {
      data = await r.json();
    } catch (e) {
      data = { success: false, error: "Bad response" };
    }
    if (r.status === 401) {
      import("../app.js").then((m) => m.showPair("That key was not accepted."));
      throw new Error("auth");
    }
    data._status = r.status;
    if (r.status === 403) explainDenied(data);
    if (cacheable && r.status === 200) {
      API_CACHE.set(path, { data, ts: Date.now() });
    }
    return data;
  })();

  if (isGet && !opts.bypassCache) {
    INFLIGHT_GET.set(path, runFetch);
    try {
      return structuredClone(await runFetch);
    } finally {
      if (INFLIGHT_GET.get(path) === runFetch) INFLIGHT_GET.delete(path);
    }
  }
  return runFetch;
}

export async function downloadM3u(path, defaultFilename = "playlist.m3u8") {
  const reqOpts = { headers: { Authorization: "Bearer " + KEY } };
  const r = await fetch("/api/" + path, reqOpts);
  if (!r.ok) {
    let msg = "Download failed";
    try {
      const err = await r.json();
      if (err.error) msg = err.error;
    } catch (_) {}
    throw new Error(msg);
  }
  const blob = await r.blob();
  let fn = defaultFilename;
  const disp = r.headers.get("Content-Disposition");
  if (disp) {
    const fnStar = disp.match(/filename\*=UTF-8''([^;]+)/);
    const fnNorm = disp.match(/filename="?([^";]+)"?/);
    if (fnStar && fnStar[1]) fn = decodeURIComponent(fnStar[1]);
    else if (fnNorm && fnNorm[1]) fn = fnNorm[1];
  }
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = fn;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
  return { success: true, filename: fn };
}

export function playlistExportControl(opts = {}) {
  const { target = "staged", archiveId = null, title = "Playlist", isPlaylisty = false, onDone = null } = opts;
  const isStaged = target === "staged";
  const pathPrefix = isStaged ? "m3u/staged" : `m3u/archive/${encodeURIComponent(archiveId || "")}`;

  if (!isPlaylisty) {
    return actionBtn(isStaged ? "Download .m3u" : "Export .m3u", "sm", async () => {
      try {
        toast("Generating .m3u8 for Apple Music...");
        const q = isStaged ? "?archive_and_clear=1" : "";
        const r = await downloadM3u(`${pathPrefix}${q}`, `${title}.m3u8`);
        if (isStaged) clearApiCache();
        toast(`✓ Downloaded ${r.filename}` + (isStaged ? " & archived!" : ""));
        if (onDone) onDone();
      } catch (e) {
        toast(e.message || "Download failed");
      }
    });
  }

  const plifBtn = actionBtn("Send to Playlisty", "sm", async () => {
    try {
      toast("Generating .plif for Playlisty...");
      const q = isStaged ? "?format=plif&archive_and_clear=1" : "?format=plif";
      const r = await downloadM3u(`${pathPrefix}${q}`, `${title}.plif`);
      if (isStaged) clearApiCache();
      toast(`✓ Downloaded ${r.filename}` + (isStaged ? " & archived!" : ""));
      if (onDone) onDone();
    } catch (e) {
      toast(e.message || "Export failed");
    }
  });

  const icloudBtn = actionBtn("iCloud Inbox", "sm", async () => {
    try {
      toast("Saving to iCloud Playlists Inbox...");
      const body = isStaged ? { target: "staged", archive_and_clear: true } : { target: "archive", archive_id: archiveId };
      const r = await api("m3u/icloud-inbox", body);
      toast(r.success ? "✓ Queued to iCloud Playlists Inbox" + (isStaged ? " & archived!" : "") : (r.error || "Failed to save"));
      if (onDone) onDone();
    } catch (e) {
      toast(e.message || "Failed to queue");
    }
  });

  const m3uBtn = actionBtn(".m3u8", "sm", async () => {
    try {
      toast("Generating .m3u8...");
      const q = isStaged ? "?format=m3u8&archive_and_clear=1" : "?format=m3u8";
      const r = await downloadM3u(`${pathPrefix}${q}`, `${title}.m3u8`);
      if (isStaged) clearApiCache();
      toast(`✓ Downloaded ${r.filename}` + (isStaged ? " & archived!" : ""));
      if (onDone) onDone();
    } catch (e) {
      toast(e.message || "Download failed");
    }
  });

  return h("div", { class: "btn-group row", style: "gap:4px" }, plifBtn, icloudBtn, m3uBtn);
}

export function route(bypassCache = false) {
  if (bypassCache) clearApiCache();
  import("../app.js").then((m) => m.route(bypassCache));
}

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) {
    if (c != null && c !== false) {
      el.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
  }
  return el;
}

export const seg = (options, value, onpick) => h("div", { class: "seg", role: "group" },
  options.map(([v, l]) => h("button", {
    type: "button",
    "aria-pressed": String(v === value),
    onclick: () => onpick(v),
  }, l)));

export const field = (label, el, helpText) => h("div", { class: "field-group" },
  h("label", {}, label),
  el,
  helpText ? h("p", { class: "muted small caption" }, helpText) : null
);

export const num = (v, min, max, step) => h("input", {
  type: "number",
  value: String(v),
  min: String(min),
  max: String(max),
  step: String(step || 1),
  inputmode: "decimal",
});

export const optionsEl = (pairs, val) => h("select", {},
  pairs.map(([v, l]) => h("option", { value: v, selected: v === val }, l)));

export function guard(btn, fn) {
  return async () => {
    btn.disabled = true;
    try {
      await fn();
    } catch (e) {
      if (e.message !== "auth") {
        toast(e.message);
      }
    } finally {
      btn.disabled = false;
    }
  };
}

export function actionBtn(label, cls, fn, opts) {
  const b = h("button", { class: "btn " + (cls || ""), type: "button" }, label);
  if (opts && opts.disabled) b.disabled = true;
  if (opts && opts.title) b.title = opts.title;
  b.onclick = guard(b, fn);
  return b;
}

export const softly = (promise, ms, fallback) =>
  Promise.race([
    promise.catch(() => fallback),
    new Promise((res) => setTimeout(() => res(fallback), ms)),
  ]);

export const fmtMin = (ms) => {
  const s = Math.round((ms || 0) / 1000);
  return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
};

export const fmtClock = (hhmm) => {
  if (!hhmm || typeof hhmm !== "string") return hhmm || "";
  const parts = hhmm.split(":").map(Number);
  if (parts.length < 2 || isNaN(parts[0]) || isNaN(parts[1])) return hhmm;
  const use24 = store.get("cadence.use24h") === true || store.get("cadence.use24h") === "true";
  if (use24) {
    return `${String(parts[0]).padStart(2, "0")}:${String(parts[1]).padStart(2, "0")}`;
  }
  const h12 = parts[0] % 12 === 0 ? 12 : parts[0] % 12;
  const ampm = parts[0] < 12 ? "AM" : "PM";
  return `${h12}:${String(parts[1]).padStart(2, "0")} ${ampm}`;
};

export const fmtTs = (iso) => {
  const d = (typeof iso === "number" && iso > 0 && iso < 1e12) ? new Date(iso * 1000) : new Date(iso);
  if (isNaN(d)) return iso || "—";
  const use24 = store.get("cadence.use24h") === true || store.get("cadence.use24h") === "true";
  return d.toLocaleString([], { dateStyle: "short", timeStyle: "short", hour12: !use24 });
};

export function trackPicker(label) {
  const state = { key: null, title: "" };
  const chosen = h("p", { class: "muted small chosen-track" }, "No track chosen");
  const results = h("div", { class: "picker-results" });
  const input = h("input", { type: "search", placeholder: "Search your library…", autocomplete: "off" });
  const well = h("div", { class: "input-well" },
    h("span", { class: "icon" }, "🔍"),
    input
  );
  let timer;

  input.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (input.value.trim().length < 2) {
        results.replaceChildren();
        return;
      }
      const r = await api("search_tracks?query=" + encodeURIComponent(input.value.trim()));
      results.replaceChildren(
        ...(r.tracks || []).slice(0, 8).map((t) =>
          h("button", {
            type: "button",
            class: "btn sm pick",
            onclick: () => {
              state.key = t.rating_key;
              state.title = t.title;
              chosen.replaceChildren(h("span", { class: "chip sm accent" }, `Chosen: ${t.title} — ${t.artist}`));
              results.replaceChildren();
              input.value = "";
            },
          }, `${t.title} · ${t.artist}`)
        )
      );
    }, 280);
  };

  return { state, el: h("div", { class: "track-picker" }, h("label", {}, label), well, results, chosen) };
}

export function renderJudgeBullets(text) {
  const lines = String(text || "").split(/\n+/).map((l) => l.trim()).filter(Boolean);
  if (!lines.length) return null;
  const items = lines.map((line) => {
    const clean = line.replace(/^[•\-*]\s+/, "");
    const m = clean.match(/^\*\*([^*]+)\*\*:?\s*(.*)$/);
    if (m) {
      return h("li", {}, h("strong", {}, `${m[1]}: `), m[2]);
    }
    return h("li", {}, clean);
  });
  return h("ul", { class: "judge-bullets" }, ...items);
}
