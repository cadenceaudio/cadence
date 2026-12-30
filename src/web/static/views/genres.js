import { h, api, toast } from "../ui/dom.js";
import { getCoverArtUrl } from "../ui/art_client.js";
import { applyArtTint } from "../ui/art_tint.js";
import { canEdit, READ_ONLY_HINT } from "../ui/permissions.js";
import {
  activeServers, normalizeGenre, shortDateLabel, fullDateTooltip,
  tileFooterText, pickMixTrackRow, refreshPushedSelect,
} from "../ui/picks_helpers.js";
import { renderPersonalMixesBody } from "./personal_mixes.js";

const contextChips = (c) => [c.daypart, c.season, c.condition, c.readiness && `${c.readiness} readiness`]
  .filter(Boolean).map((t) => h("span", { class: "chip sm" }, t));

/** Small labelled select that saves one numeric app setting, gated on Edit permission. */
function settingSelect(label, key, options, current, after) {
  let prev = String(current ?? options[0]);
  const sel = h("select", {
    "aria-label": label,
    disabled: !canEdit(),
    title: canEdit() ? "" : READ_ONLY_HINT,
    onchange: async (e) => {
      const res = await api("app_settings_update", { values: { [key]: Number(e.target.value) } });
      if (res && res.success !== false) {
        prev = e.target.value;
        toast(`${label}: ${e.target.value}`);
        after();
      } else {
        sel.value = prev;
        toast((res && res.error) || "Could not save");
      }
    },
  }, options.map((v) => h("option", { value: v, selected: v === current }, String(v))));
  return h("label", { class: "picks-tint muted small" }, `${label}:`, sel);
}

/** Checkbox that saves ENABLE_PICKS_AUTOPUBLISH, gated on Edit permission. */
function autopublishToggle(current) {
  const box = h("input", {
    type: "checkbox",
    checked: current || false,
    disabled: !canEdit(),
    onchange: async (e) => {
      const on = e.target.checked;
      const res = await api("app_settings_update", { values: { ENABLE_PICKS_AUTOPUBLISH: on } });
      if (res && res.success !== false) toast(on ? "Auto-publish daily: on" : "Auto-publish daily: off");
      else { box.checked = !on; toast((res && res.error) || "Could not save"); }
    },
  });
  return h("label", {
    class: "picks-tint muted small",
    title: canEdit() ? "Once a day after your morning schedule time, sends today's #1 rotating pick to your active server(s). Off by default." : READ_ONLY_HINT,
  }, box, "Auto-publish daily");
}

function sendButtons(pick, status, onDone) {
  const active = activeServers(status);
  if (!active.length) return [];
  const sendTo = async (btns, targets) => {
    btns.forEach((b) => { b.disabled = true; });
    const results = [];
    for (const [id, label] of targets) {
      const res = await api("picks_publish", { genre: pick.genre, target: id });
      results.push([label, res && res.success, res && res.error]);
    }
    btns.forEach((b) => { b.disabled = false; });
    const ok = results.filter((r) => r[1]).map((r) => r[0]);
    const bad = results.filter((r) => !r[1]);
    toast(bad.length ? `${bad[0][0]}: ${bad[0][2] || "send failed"}` : `Sent ${pick.genre} to ${ok.join(" and ")}`);
    onDone();
  };
  const btns = [];
  const make = (label, targets, primary) => {
    const b = h("button", { type: "button", class: "btn sm" + (primary ? " primary" : ""),
      title: "Replaces your single [Continuum] - Picks playlist" }, label);
    b.onclick = () => sendTo(btns, targets);
    btns.push(b);
    return b;
  };
  if (active.length === 1) return [make(`Send to ${active[0][1]}`, active, true)];
  return [make("Send to both", active, true), ...active.map((t) => make(t[1], [t], false))];
}

function publishTodayButton(topPick, onDone) {
  const btn = h("button", { type: "button", class: "btn sm", title: `Sends today's #1 pick (${topPick.genre}) to your active server(s)` },
    "Publish today's pick");
  btn.onclick = async () => {
    btn.disabled = true;
    const res = await api("picks_publish_today", {});
    btn.disabled = false;
    toast(res && res.success ? `Published ${res.genre} to ${(res.sent_to || []).join(" and ")}` : ((res && res.error) || "Publish failed"));
    if (res && res.success && onDone) onDone();
  };
  return btn;
}

/** "On server:" strip showing all currently pushed Picks with pushed dates, newest first. */
function buildPushedStrip(picks, status, serverMap, onSelectGenre) {
  const grouped = new Map();
  for (const [id, label] of activeServers(status)) {
    for (const entry of (serverMap[id] || [])) {
      const key = normalizeGenre(entry.genre);
      if (!key) continue;
      const display = String(entry.genre || "").replace(/\u2011/g, "-").trim();
      if (!grouped.has(key)) grouped.set(key, { key, genre: display, entries: [] });
      grouped.get(key).entries.push({ id, label, entry });
    }
  }
  const items = [...grouped.values()].map((g) => {
    const epochs = g.entries.map((x) => Number(x.entry.pushed_at || 0)).filter((n) => n > 0);
    return { ...g, latest: epochs.length ? Math.max(...epochs) : 0 };
  }).sort((a, b) => (b.latest !== a.latest ? b.latest - a.latest : a.genre.localeCompare(b.genre)));
  if (!items.length) return null;

  return h("div", { class: "picks-on-server row" },
    h("span", { class: "muted small", style: "font-weight:600" }, "On server:"),
    ...items.map((item) => {
      const dl = shortDateLabel(item.latest);
      const text = dl ? `✓ ${item.genre} • ${dl}` : `✓ ${item.genre}`;
      const tooltip = "Last pushed to server:\n" + item.entries.map((e) =>
        `${e.label}: ${fullDateTooltip(e.entry.pushed_at) || "date unknown"}`
      ).join("\n");
      const match = picks.find((p) => normalizeGenre(p.genre) === item.key);
      return h("button", {
        type: "button",
        class: "chip sm accent",
        title: tooltip,
        onclick: () => { if (match) onSelectGenre(match.genre); },
      }, text);
    }));
}

/** Renders where a Picks playlist lives, with Update dates and Remove buttons per server. */
function placementRow(pick, status, serverMap, onRefreshStatus) {
  const active = activeServers(status);
  if (!active.length) return h("div", {});
  const targetNorm = normalizeGenre(pick.genre);
  return h("div", { class: "picks-placement row" }, ...active.map(([id, label]) => {
    const rows = serverMap[id] || [];
    const match = rows.find((p) => normalizeGenre(p.genre) === targetNorm);
    const others = rows.filter((p) => normalizeGenre(p.genre) !== targetNorm);

    let text;
    if (match) {
      const d = shortDateLabel(match.pushed_at);
      text = d ? `On ${label} • Updated ${d}` : `On ${label}`;
      if (others.length) text += ` (+${others.length} other${others.length === 1 ? "" : "s"})`;
    } else if (rows.length) {
      text = `Not on ${label} (${rows.length} other${rows.length === 1 ? "" : "s"})`;
    } else {
      text = `Not on ${label}`;
    }

    const tooltip = !rows.length
      ? `No Picks playlist on ${label}`
      : `Last updated on ${label}:\n` + rows.map((r) => `${r.genre || "Picks"} — ${fullDateTooltip(r.pushed_at) || "date unknown"}`).join("\n");

    const chip = h("span", { class: "chip sm" + (match ? " accent" : ""), title: tooltip }, text);
    if (!rows.length) return h("span", { class: "picks-place" }, chip);

    const rmLabel = match ? `Remove from ${label}` : `Remove all from ${label}`;
    const rm = h("button", {
      type: "button", class: "btn sm",
      disabled: !canEdit(),
      title: canEdit() ? (match ? `Delete ${pick.genre} Picks playlist from ${label}` : `Delete all Picks playlists from ${label}`) : READ_ONLY_HINT,
    }, rmLabel);
    rm.onclick = async () => {
      const promptMsg = match
        ? `Delete the ${pick.genre} Picks playlist from ${label}?`
        : `Delete all Picks playlists from ${label}?`;
      if (!window.confirm(promptMsg)) return;
      rm.disabled = true;
      const r = await api("picks_remove", match ? { target: id, genre: pick.genre } : { target: id });
      toast(r && r.success ? `Removed from ${label}` : ((r && r.error) || "Remove failed"));
      await onRefreshStatus();
    };
    return h("span", { class: "picks-place" }, chip, rm);
  }));
}

function preview(pick, prefs, reload, status, serverMap, onRefreshStatus) {
  const setPref = async (key, on) => {
    const list = new Set(prefs[key] || []);
    on ? list.add(pick.genre) : list.delete(pick.genre);
    const res = await api("picks_prefs", { [key]: [...list] });
    toast(res.success ? (key === "pinned" ? (on ? "Pinned" : "Unpinned") : "Hidden from Picks") : (res.error || "Could not save"));
    if (res.success) reload();
  };
  const pinned = (prefs.pinned || []).includes(pick.genre);
  const queued = prefs.next_continuous_genre === pick.genre;
  const toggleQueue = async () => {
    const next = queued ? "" : pick.genre;
    const keys = queued ? [] : (pick.tracks || []).map((t) => String(t.rating_key || "")).filter(Boolean);
    const res = await api("picks_prefs", next ? { next_continuous_genre: next, next_continuous_keys: keys } : { next_continuous_genre: "" });
    toast(res.success ? (next ? `Queued "${pick.genre}" for next Continuous run` : "Cleared Continuous seed") : (res.error || "Could not save"));
    if (res.success) reload();
  };
  const box = h("div", { class: "pick-preview" });
  const first = (pick.tracks || [])[0];
  if (first && first.rating_key) {
    getCoverArtUrl(first.rating_key, 80).then((u) => {
      if (!u) return;
      const img = new Image();
      img.onload = () => applyArtTint(box, img);
      img.src = u;
    });
  }
  box.append(
    h("div", { class: "row", style: "justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px" },
      h("div", {}, h("b", {}, pick.genre), " ", h("span", { class: "muted small" },
        `${pick.track_count} tracks, ${pick.artist_count} artists` + (pick.parent ? `, in ${pick.parent}` : ""))),
      h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
        ...sendButtons(pick, status, onRefreshStatus),
        h("button", {
          type: "button",
          class: "btn sm" + (queued ? " primary" : ""),
          title: "Seed the next Continuous Daily Pulse run with tracks from this pick",
          onclick: toggleQueue,
        }, queued ? "Queued for Continuous ✓" : "Use in next Continuous"),
        h("button", { type: "button", class: "btn sm", onclick: () => setPref("pinned", !pinned) }, pinned ? "Unpin" : "Pin"),
        h("button", { type: "button", class: "btn sm", onclick: () => setPref("hidden", true) }, "Hide"))),
    placementRow(pick, status, serverMap, onRefreshStatus),
    h("div", { class: "pick-list" }, (pick.tracks || []).map(pickMixTrackRow)));
  return box;
}

export async function renderPicksSection() {
  const body = h("div", {});
  const card = h("div", { class: "card picks-card" }, body);
  let mode = "genres";

  const load = async (isRefresh = false) => {
    if (mode === "personal") {
      body.replaceChildren(h("p", { class: "muted" }, "Loading Personal Mixes…"));
      const st = await api("status");
      const status = (st && (st.status || st)) || {};
      const pmBody = h("div", {});
      const activeNames = activeServers(status).map(([, label]) => label);
      const pmDesc = activeNames.length
        ? `Listening-aware mixes built from your library and play history. Updates in place on ${activeNames.join(" and ")}.`
        : "Listening-aware mixes built from your library and play history. Enable a music server in Settings to publish.";
      body.replaceChildren(
        h("div", { class: "row", style: "justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:10px" },
          h("div", {}, h("b", { style: "font-size:1.05rem" }, "Personal Mixes"),
            h("p", { class: "muted small", style: "margin:2px 0 0" }, pmDesc)),
          h("div", { class: "row", style: "gap:6px" },
            h("button", { type: "button", class: "btn sm", onclick: () => { mode = "genres"; load(false); } }, "Genre Picks"),
            h("button", { type: "button", class: "btn sm primary", onclick: () => load(false) }, "Personal Mixes"))),
        pmBody);
      await renderPersonalMixesBody(pmBody, status);
      return;
    }

    body.replaceChildren(h("p", { class: "muted" }, "Choosing picks for right now…"));
    const [res, psRes, st] = await Promise.all([
      api(isRefresh === true ? "genre_picks?refresh=1" : "genre_picks", undefined, { bypassCache: isRefresh === true }),
      api("picks_status", undefined, { bypassCache: isRefresh === true }).catch(() => ({})),
      api("status"),
    ]);
    const status = (st && (st.status || st)) || {};
    if (!res || res.success === false) {
      body.replaceChildren(h("p", { class: "err" }, (res && res.error) || "Could not load Picks"));
      return;
    }

    let serverMap = (psRes && psRes.servers) || {};
    const picks = res.picks || [];
    let selected = picks[0] ? picks[0].genre : null;
    const stripSlot = h("div", {});
    const detail = h("div", {});
    const grid = h("div", { class: "picks-grid" });

    const refreshServerStatus = async () => {
      const next = await api("picks_status", undefined, { bypassCache: true }).catch(() => ({}));
      serverMap = (next && next.servers) || {};
      show();
    };

    const show = () => {
      const strip = buildPushedStrip(picks, status, serverMap, (g) => { selected = g; show(); });
      stripSlot.replaceChildren(...(strip ? [strip] : []));
      grid.replaceChildren(...picks.map((p) => {
        const pNorm = normalizeGenre(p.genre);
        const matching = activeServers(status).map(([id, label]) => {
          const entry = (serverMap[id] || []).find((e) => normalizeGenre(e.genre) === pNorm);
          return entry ? { label, entry } : null;
        }).filter(Boolean);
        const footer = tileFooterText(`${p.track_count} tracks`, matching.map((m) => m.entry.pushed_at), Math.floor(Date.now() / 1000));
        const suffix = matching.length
          ? "\n" + matching.map((m) => `Last updated on ${m.label}: ${fullDateTooltip(m.entry.pushed_at) || "pushed"}`).join(" • ")
          : "";
        return h("button", {
          type: "button", class: "pick-tile", "aria-pressed": String(p.genre === selected),
          title: `${p.genre}: ${p.reason}${suffix}`,
          onclick: () => { selected = p.genre; show(); },
        },
        h("div", { class: "pick-rail-info" },
          h("span", { class: "pick-name" }, p.genre),
          h("span", { class: "muted small pick-why" }, p.reason)),
        h("span", { class: "muted small pick-count" + (matching.length ? " on-server" : "") }, footer));
      }));
      const cur = picks.find((p) => p.genre === selected);
      if (cur) detail.replaceChildren(preview(cur, res, load, status, serverMap, refreshServerStatus));
      else detail.replaceChildren();
    };

    const hasPushed = Object.values(serverMap).some((arr) => Array.isArray(arr) && arr.length > 0);
    const updatePushedBtn = hasPushed ? h("button", {
      type: "button", class: "btn sm",
      title: "Rebuilds and updates all existing Picks playlists on your servers in place",
      onclick: async (e) => {
        const b = e.currentTarget;
        b.disabled = true;
        const r = await api("picks_refresh_pushed", {});
        b.disabled = false;
        toast(r && r.success ? `Updated ${r.refreshed || 0} pushed Picks playlist(s)` : ((r && r.error) || "Update failed"));
        await refreshServerStatus();
      },
    }, "Update pushed") : null;

    const all = h("details", { class: "picks-all" },
      h("summary", {}, `All genres (${(res.all_genres || []).length})`),
      h("div", { class: "row", style: "flex-wrap:wrap;gap:6px;margin-top:8px" },
        (res.all_genres || []).map((g) => h("span", {
          class: "chip sm" + (g.eligible ? "" : " muted"),
          title: g.eligible ? "" : `Needs ${(res.settings || {}).tracks || 50}+ tracks from 8+ artists to be a pick`,
        }, `${g.genre} ${g.tracks}`))));

    body.replaceChildren(
      h("div", { class: "row", style: "justify-content:space-between;gap:8px;flex-wrap:wrap" },
        h("div", {}, h("b", { style: "font-size:1.05rem" }, "Picks"),
          h("p", { class: "muted small", style: "margin:2px 0 0" },
            "Genres chosen for right now from your library. Nothing is added to your server unless you send one.")),
        h("div", { class: "picks-tools" },
          h("div", { class: "picks-tools-group" },
            h("button", { type: "button", class: "btn sm primary", onclick: () => { mode = "genres"; } }, "Genre Picks"),
            h("button", { type: "button", class: "btn sm", onclick: () => { mode = "personal"; load(false); } }, "Personal Mixes"),
            ...contextChips(res.context || {})),
          h("div", { class: "picks-tools-group" },
            settingSelect("Tracks", "PICKS_TRACK_COUNT", [25, 50, 75, 100], (res.settings || {}).tracks, load),
            settingSelect("Keep", "PICKS_KEEP", [1, 2, 3, 4, 5], (res.settings || {}).keep, () => {}),
            autopublishToggle((res.settings || {}).autopublish),
            refreshPushedSelect("PICKS_REFRESH_PUSHED", (res.settings || {}).refresh_pushed || "off"),
            updatePushedBtn,
            ...(activeServers(status).length && picks.length ? [publishTodayButton(picks[0], refreshServerStatus)] : []),
            h("button", { type: "button", class: "btn sm", onclick: () => load(true) }, "Refresh")))),
      ...(res.note ? [h("p", { class: "muted" }, res.note)] : []),
      h("div", { class: "picks-split" },
        h("div", { class: "picks-rail" }, stripSlot, grid, all),
        detail));
    show();
  };

  await load();
  return card;
}

export async function renderPicksView() {
  return h("div", {}, await renderPicksSection());
}
