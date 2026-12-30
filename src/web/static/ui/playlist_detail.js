import { h, api, toast, fmtMin } from "./dom.js";
import { attachArt } from "./art_client.js";
import { openProvenanceInspector } from "../views/provenance.js";

export function idOf(x) {
  return String(x.id || x.rating_key || x.ratingKey || x.playlist_id || x.key || "");
}

export function archiveIdOf(x) {
  return String(x.archive_id || x.archiveId || idOf(x));
}

export function displayTitleOf(x, fallback = "Untitled Playlist") {
  return String(x.display_title || x.displayTitle || x.title || x.name || fallback);
}

export function sortPlaylists(items, sortField, sortAsc, isArchive = false) {
  const copy = [...items];
  copy.sort((a, b) => {
    if (sortField === "name") {
      const na = displayTitleOf(a).toLowerCase();
      const nb = displayTitleOf(b).toLowerCase();
      return sortAsc ? na.localeCompare(nb) : nb.localeCompare(na);
    }
    const da = isArchive
      ? String(a.pushed_at || a.timestamp || a.mtime || "")
      : String(a.updated_at || a.added_at || "");
    const db = isArchive
      ? String(b.pushed_at || b.timestamp || b.mtime || "")
      : String(b.updated_at || b.added_at || "");
    return sortAsc ? da.localeCompare(db) : db.localeCompare(da);
  });
  return copy;
}

export function matchesCategory(title, cat) {
  const t = String(title || "");
  if (cat === "daily") {
    return t.startsWith("[Continuum] - Flow") || t.startsWith("[Continuum] - Daily") || t === "[Continuum]" || t.startsWith("[Cadence] - Continuous") || t.startsWith("[Cadence] - Daily") || t === "[Cadence]" || t.startsWith("[Pulse Daily]");
  }
  if (cat === "ai") return t.startsWith("[Continuum AI]") || t.startsWith("[Cadence AI]") || t.startsWith("[Pulse AI]");
  if (cat === "fit") return t.startsWith("[Continuum Fit]") || t.startsWith("[Cadence Fit]") || t.startsWith("[Pulse Hevy]");
  return true;
}

export function buildSelectionToolbar({ selectMode, onToggleSelect, onFilter, countLabel, actionButtons = [], sortControls }) {
  return h("div", { class: "row between", style: "margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid var(--line)" },
    h("div", { class: "row", style: "gap:6px" },
      h("button", {
        type: "button",
        class: `btn sm ${selectMode ? "primary" : "secondary"}`,
        onclick: onToggleSelect
      }, selectMode ? "Done" : "Select"),
      selectMode ? h("div", { class: "preset-pills" },
        h("button", { type: "button", class: "preset-pill", onclick: () => onFilter("all") }, "All"),
        h("button", { type: "button", class: "preset-pill", onclick: () => onFilter("daily") }, "[Continuum]"),
        h("button", { type: "button", class: "preset-pill", onclick: () => onFilter("ai") }, "[Continuum AI]"),
        h("button", { type: "button", class: "preset-pill", onclick: () => onFilter("fit") }, "[Continuum Fit]"),
        h("button", { type: "button", class: "preset-pill", onclick: () => onFilter("none") }, "Clear")
      ) : null,
      countLabel
    ),
    h("div", { class: "row", style: "gap:6px" },
      ...(selectMode ? actionButtons : []),
      sortControls
    )
  );
}

export function parseServerBadges(x) {
  const dests = (x.destinations || []).map((s) => String(s).toLowerCase());
  const t = (x.title || x.name || "").toLowerCase();
  const badges = [];
  if (dests.includes("m3u") || x.pushed_to_server === false) {
    badges.push(h("span", { class: "server-badge m3u", style: "background:#ea580c;color:#fff" }, "M3U"));
    return badges;
  }
  if (dests.includes("plex") || (!dests.length && !t.includes("navidrome") && !t.includes("jellyfin"))) {
    badges.push(h("span", { class: "server-badge plex" }, "Plex"));
  }
  if (dests.includes("navidrome") || t.includes("navidrome")) {
    badges.push(h("span", { class: "server-badge navidrome" }, "Navidrome"));
  }
  if (dests.includes("jellyfin") || t.includes("jellyfin")) {
    badges.push(h("span", { class: "server-badge jellyfin" }, "Jellyfin"));
  }
  return badges;
}

export function parseKindBadge(x) {
  const kind = (x.kind || "").toLowerCase();
  const title = x.title || x.name || "";
  if (title.includes("Continuum Fit") || title.includes("Cadence Fit") || title.includes("Pulse Hevy")) {
    return h("span", { class: "chip sm ok" }, "Rotates by limit");
  }
  if (kind === "managed" || title.includes("Continuum AI") || title.includes("Cadence AI") || title.includes("Pulse AI")) {
    return h("span", { class: "chip sm" }, "Rotates by limit");
  }
  if (kind === "daily" || title.includes("Daily")) {
    return h("span", { class: "chip sm accent" }, "Daily Rotation");
  }
  return h("span", { class: "chip sm" }, "Kept");
}

export function extractSourcePrompt(summary) {
  const s = String(summary || "");
  const qIdx = s.indexOf('Source Prompt: "');
  if (qIdx !== -1) {
    const sub = s.slice(qIdx + 'Source Prompt: "'.length);
    const endIdx = sub.indexOf('"');
    return endIdx !== -1 ? sub.slice(0, endIdx) : sub;
  }
  const pIdx = s.indexOf("Source Prompt: ");
  if (pIdx !== -1) {
    const firstLine = s.slice(pIdx + "Source Prompt: ".length).split("\n")[0] || "";
    return firstLine.replace(/^"+|"+$/g, "").trim();
  }
  return s.trim();
}

export function renderTrackRows(r, itemFallback = {}) {
  const summaryText = r.summary || r.rationale || itemFallback.summary || "";
  const prov = r.curation_provenance || itemFallback.curation_provenance || itemFallback.provenance;
  const titleText = displayTitleOf(itemFallback, r.title || "Playlist");
  const tracks = r.tracks || itemFallback.tracks || [];

  const copyBtn = summaryText ? h("button", {
    type: "button",
    class: "btn sm",
    style: "padding:2px 8px;font-size:0.74rem",
    onclick: async (e) => {
      e.stopPropagation();
      const promptToCopy = extractSourcePrompt(summaryText);
      try {
        await navigator.clipboard.writeText(promptToCopy);
        copyBtn.textContent = "✓ Copied Prompt!";
        setTimeout(() => { copyBtn.textContent = "Copy Prompt"; }, 1600);
      } catch (err) {
        toast("Could not copy prompt");
      }
    }
  }, "Copy Prompt") : null;

  const auditBtn = prov ? h("button", {
    type: "button",
    class: "btn sm",
    style: "padding:2px 8px;font-size:0.74rem;color:var(--accent)",
    onclick: (e) => {
      e.stopPropagation();
      openProvenanceInspector(prov, titleText);
    }
  }, "Provenance Audit ↗") : null;

  const rationaleWell = summaryText ? h("div", { class: "well", style: "margin-bottom:12px" },
    h("div", { class: "row between", style: "margin-bottom:6px" },
      h("span", { style: "font-weight:700;font-size:0.72rem;letter-spacing:0.04em;color:var(--muted)" }, "AI DJ RATIONALE & SOURCE PROMPT"),
      h("div", { class: "row", style: "gap:6px" }, auditBtn, copyBtn)
    ),
    h("div", { class: "small", style: "line-height:1.45;white-space:pre-line;color:var(--text)" }, summaryText)
  ) : (auditBtn ? h("div", { class: "row between", style: "margin-bottom:10px" },
    h("span", { class: "muted small" }, "Curation telemetry available"),
    auditBtn
  ) : null);

  const trackHeader = h("div", {
    class: "row between",
    style: "margin:4px 0 6px;font-size:0.72rem;font-weight:700;letter-spacing:0.05em;color:var(--muted)"
  }, h("span", {}, `GENERATION TRACKLIST (${tracks.length})`));

  const trackNodes = tracks.length ? tracks.map((t, i) => {
    const art = h("div", { class: "art-thumb-small" }, "♫");
    attachArt(art, t.rating_key || t.server_id || t.id, 120, t.title, t.artist);
    const stars = Number(t.user_rating || 0) > 0
      ? h("span", { class: "chip sm", style: "color:var(--warn);padding:1px 5px" }, `★ ${(Number(t.user_rating) / 2).toFixed(1)}`)
      : null;

    return h("div", { class: "track", style: "padding:6px 0" },
      h("div", { class: "idx" }, String(i + 1)),
      art,
      h("div", { class: "info" },
        h("div", { class: "row", style: "gap:6px" },
          h("span", { class: "t" }, t.title || "Unknown Title"),
          t.is_sonic_bridge ? h("span", { class: "chip sm accent" }, "SONIC BRIDGE") : null,
          stars
        ),
        h("div", { class: "muted small" }, [t.artist, t.album].filter(Boolean).join(" • ")),
        t.reason ? h("div", { class: "track-reason" }, `“${t.reason}”`) : null
      ),
      h("div", { class: "muted small dur" }, fmtMin(t.duration_ms))
    );
  }) : [h("p", { class: "muted small", style: "padding:8px 0;margin:0" }, "No track details available for this playlist.")];

  return [rationaleWell, trackHeader, ...trackNodes].filter(Boolean);
}

// Wide-screen master/detail: when a pane is set, rows select into it instead of expanding inline.
let detailPane = null;
export function setDetailPane(el) { detailPane = el || null; }

// Starts master/detail mode on `host`; returns a function that moves the rendered rows into the list pane.
export function beginSplit(host, autoSelectFirst) {
  const pane = h("div", { class: "pl-detail" }, h("p", { class: "muted small" }, "Select a playlist to see its rationale and tracklist."));
  setDetailPane(pane);
  return () => {
    const list = h("div", { class: "pl-list" });
    list.append(...host.querySelectorAll(":scope > .playlist-item-wrap"));
    host.append(h("div", { class: "pl-split" }, list, pane));
    setDetailPane(null);
    const first = list.querySelector(".playlist-expand-trigger");
    if (first && autoSelectFirst) first.click();
  };
}

async function loadRows(item, fetchId) {
  if (Array.isArray(item.tracks) && item.tracks.length) return renderTrackRows(item, item);
  if (item._isQueueItem && item.id) {
    const r = await api("queue_show?id=" + encodeURIComponent(item.id));
    if (!r.success || !r.playlist) { toast(r.error || "Could not load queued tracks"); return null; }
    return renderTrackRows(r.playlist, item);
  }
  const titleParam = item && (item.title || item.name) ? "&title=" + encodeURIComponent(item.title || item.name) : "";
  const r = await api("playlist_tracks?id=" + encodeURIComponent(fetchId || archiveIdOf(item)) + titleParam);
  if (!r.success) { toast(r.error || "Could not load tracks"); return null; }
  return renderTrackRows(r, item);
}

export const SPLIT_MEDIA = "(min-width: 900px) and (min-height: 520px)";

export function watchSplitLayout(rootEl, onChange) {
  const mql = window.matchMedia(SPLIT_MEDIA);
  const handler = () => {
    if (!rootEl.isConnected) { mql.removeEventListener("change", handler); return; }
    onChange();
  };
  mql.addEventListener("change", handler);
  return mql;
}

export function createExpandablePlaylistRow({ item, fetchId, artEl, titleNode, metaNodes, actions = [], checkbox = null, deferred = false }) {
  const pane = detailPane;
  const inspectWell = h("div", { class: "playlist-inspect-well", hidden: true });
  const chevron = h("span", { class: "playlist-chevron", "aria-hidden": "true" }, "▸");
  const toggleBtn = h("button", {
    type: "button",
    class: "btn sm secondary",
    "aria-expanded": "false"
  }, "Tracks ▾");

  const rowEl = h("div", { class: "playlist-row" });
  const wrap = h("div", { class: deferred ? "playlist-item-wrap deferred-row" : "playlist-item-wrap" }, rowEl, inspectWell);

  const select = async () => {
    wrap.parentElement?.querySelectorAll(".playlist-row.selected").forEach((e) => e.classList.remove("selected"));
    rowEl.classList.add("selected");
    pane.replaceChildren(h("p", { class: "muted small" }, "Loading generation tracklist…"));
    const nodes = await loadRows(item, fetchId);
    if (!rowEl.classList.contains("selected")) return;
    const head = h("div", { class: "pl-detail-head" },
      h("h2", {}, displayTitleOf(item)),
      h("div", { class: "playlist-meta" }, ...metaNodes.filter((n) => n && n.tagName !== "BUTTON").map((n) => n.cloneNode(true))));
    pane.replaceChildren(head, ...(nodes || [h("p", { class: "muted small" }, "No details available.")]));
  };

  const toggleExpand = async () => {
    if (pane) return select();
    if (!inspectWell.hidden) {
      inspectWell.hidden = true;
      toggleBtn.classList.remove("active");
      toggleBtn.setAttribute("aria-expanded", "false");
      toggleBtn.textContent = "Tracks ▾";
      chevron.textContent = "▸";
      rowEl.classList.remove("expanded");
      return;
    }
    if (!inspectWell.dataset.loaded) {
      inspectWell.hidden = false;
      inspectWell.replaceChildren(h("p", { class: "muted small", style: "margin:0" }, "Loading generation tracklist…"));
      const nodes = await loadRows(item, fetchId);
      if (!nodes) { inspectWell.hidden = true; return; }
      inspectWell.replaceChildren(...nodes);
      inspectWell.dataset.loaded = "1";
    }
    inspectWell.hidden = false;
    toggleBtn.classList.add("active");
    toggleBtn.setAttribute("aria-expanded", "true");
    toggleBtn.textContent = "Tracks ▴";
    chevron.textContent = "▾";
    rowEl.classList.add("expanded");
  };

  toggleBtn.onclick = (e) => {
    e.stopPropagation();
    toggleExpand();
  };

  const infoTrigger = h("div", {
    class: "playlist-info playlist-expand-trigger",
    role: "button",
    tabindex: "0",
    "aria-label": `Toggle tracks for ${displayTitleOf(item)}`,
    onclick: (e) => {
      if (e.target.closest("button, a, input, label")) return;
      toggleExpand();
    },
    onkeydown: (e) => {
      if (e.target !== infoTrigger) return;
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggleExpand();
      }
    }
  },
    artEl,
    h("div", { class: "playlist-text" },
      h("div", { class: "playlist-title-line" }, chevron, titleNode),
      h("div", { class: "playlist-meta" }, ...metaNodes.filter(Boolean))
    )
  );

  const leftWrap = checkbox
    ? h("div", { class: "playlist-left-wrap" }, checkbox, infoTrigger)
    : infoTrigger;

  rowEl.append(leftWrap, h("div", { class: "playlist-actions" }, ...(pane ? [] : [toggleBtn]), ...actions.filter(Boolean)));

  return wrap;
}
