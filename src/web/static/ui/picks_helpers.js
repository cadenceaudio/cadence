import { h, api, toast, store, fmtMin } from "./dom.js";
import { getCoverArtUrl } from "./art_client.js";
import { canEdit, READ_ONLY_HINT } from "./permissions.js";

const SVG_NS = "http://www.w3.org/2000/svg";

export const SERVERS = [["plex", "Plex"], ["navidrome", "Navidrome"], ["jellyfin", "Jellyfin"]];

/** Servers switched on and configured (at most two are used at a time). */
export const activeServers = (st) => SERVERS.filter(([id]) => st["enable_" + id] && st[id + "_configured"]).slice(0, 2);

export const normalizeGenre = (raw) => String(raw || "").replace(/\u2011/g, "-").trim().toLowerCase();

function dayKey(d) {
  return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
}

/** Compact relative/short date label matching Mac's PicksMixDateFormatter.shortLabel. */
export function shortDateLabel(epoch) {
  const n = Number(epoch || 0);
  if (!n || n <= 0) return null;
  const date = new Date(n * 1000);
  if (isNaN(date)) return null;
  const now = new Date();
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (dayKey(date) === dayKey(now)) return "Today";
  if (dayKey(date) === dayKey(yesterday)) return "Yesterday";
  const sameYear = date.getFullYear() === now.getFullYear();
  return date.toLocaleDateString([], sameYear ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
}

/** Full localized date+time tooltip matching Mac's PicksMixDateFormatter.fullTooltip. */
export function fullDateTooltip(epoch) {
  const n = Number(epoch || 0);
  if (!n || n <= 0) return null;
  const date = new Date(n * 1000);
  if (isNaN(date)) return null;
  const use24 = store.get("cadence.use24h") === true || store.get("cadence.use24h") === "true";
  return date.toLocaleString([], { dateStyle: "medium", timeStyle: "short", hour12: !use24 });
}

export function tileFooterText(trackText, epochs, fallbackEpoch) {
  const valid = (epochs || []).map(Number).filter((n) => n > 0);
  const latest = valid.length ? Math.max(...valid) : 0;
  const label = latest ? shortDateLabel(latest) : null;
  if (label) return `${trackText} • ${label}`;
  if (epochs && epochs.length) return `${trackText} • On server`;
  const fbLabel = fallbackEpoch ? shortDateLabel(fallbackEpoch) : null;
  if (fbLabel) return `${trackText} • ${fbLabel}`;
  return trackText;
}

function noteIcon() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "18");
  svg.setAttribute("height", "18");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  for (const [tag, attrs] of [["path", { d: "M9 18V6l10-2v12" }], ["circle", { cx: "6.5", cy: "18", r: "2.5" }],
                              ["circle", { cx: "16.5", cy: "16", r: "2.5" }]]) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
  }
  return svg;
}

/** Shared 4-column track row used by both Genre Picks and Personal Mixes. */
export function pickMixTrackRow(t, i) {
  const art = h("span", { class: "pick-art", "aria-hidden": "true" }, noteIcon());
  if (t.rating_key) {
    getCoverArtUrl(t.rating_key, 80, "", "", true).then((u) => {
      if (!u) return;
      const img = h("img", { alt: "", width: 36, height: 36 });
      img.onload = () => art.replaceChildren(img);
      img.src = u;
    });
  }
  const sub = [t.artist, t.album].filter(Boolean).join(" • ");
  const stars = Number(t.user_rating || 0) > 0
    ? h("span", { class: "chip sm", style: "color:var(--warn);padding:1px 5px;margin-left:6px" }, `★ ${(Number(t.user_rating) / 2).toFixed(1)}`)
    : null;
  const durText = Number(t.duration_ms || 0) > 0 ? fmtMin(t.duration_ms) : (t.year ? String(t.year) : "");

  return h("div", { class: "track", style: "padding:6px 0" },
    h("div", { class: "idx" }, String(i + 1)),
    art,
    h("div", { class: "info" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        h("span", { class: "t", title: t.title }, t.title || "Unknown Title"),
        stars
      ),
      h("div", { class: "muted small", title: sub }, sub)
    ),
    h("div", { class: "muted small dur" }, durText)
  );
}

/** Labelled Off/Weekly/Daily selector for pushed playlist auto-refresh, gated on Edit permission. */
export function refreshPushedSelect(settingKey, current, label = "Refresh pushed", onChange = null) {
  let prev = current || "off";
  const sel = h("select", {
    "aria-label": label,
    disabled: !canEdit(),
    title: canEdit() ? "Automatically updates existing pushed playlists in place after your morning schedule time." : READ_ONLY_HINT,
    onchange: async (e) => {
      const val = e.target.value;
      const res = await api("app_settings_update", { values: { [settingKey]: val } });
      if (res && res.success !== false) {
        prev = val;
        toast(`${label}: ${val}`);
        if (typeof onChange === "function") onChange(val);
      } else {
        sel.value = prev;
        toast((res && res.error) || "Could not save");
      }
    },
  }, [["off", "Off"], ["weekly", "Weekly"], ["daily", "Daily"]].map(([v, lbl]) =>
    h("option", { value: v, selected: prev === v }, lbl)));
  return h("label", { class: "picks-tint muted small" }, `${label}:`, sel);
}
