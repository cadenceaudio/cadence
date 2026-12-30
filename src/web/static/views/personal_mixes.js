import { h, api, toast } from "../ui/dom.js";
import { getCoverArtUrl } from "../ui/art_client.js";
import { applyArtTint } from "../ui/art_tint.js";
import { canEdit, READ_ONLY_HINT } from "../ui/permissions.js";
import {
  activeServers, shortDateLabel, fullDateTooltip,
  tileFooterText, pickMixTrackRow, refreshPushedSelect,
} from "../ui/picks_helpers.js";

const AUTO_KEYS = {
  rediscover: "PERSONAL_MIX_AUTO_REDISCOVER",
  daily_mix: "PERSONAL_MIX_AUTO_DAILY_MIX",
  on_repeat: "PERSONAL_MIX_AUTO_ON_REPEAT",
  fresh_arrivals: "PERSONAL_MIX_AUTO_FRESH_ARRIVALS",
  bass_beats: "PERSONAL_MIX_AUTO_BASS_BEATS",
};

const AUTO_FLAG_FIELD = {
  rediscover: "auto_rediscover",
  daily_mix: "auto_daily_mix",
  on_repeat: "auto_on_repeat",
  fresh_arrivals: "auto_fresh_arrivals",
  bass_beats: "auto_bass_beats",
};

let dailyMixOffset = 0;

export async function renderPersonalMixesBody(container, status) {
  container.replaceChildren(h("p", { class: "muted" }, "Building Personal Mixes…"));
  const mixPath = dailyMixOffset > 0 ? `personal_mixes?offset=${dailyMixOffset}` : "personal_mixes";
  const [res, pmStatus] = await Promise.all([
    api(mixPath),
    api("personal_mix_status").catch(() => ({})),
  ]);
  if (!res || res.success === false) {
    container.replaceChildren(h("p", { class: "err" }, (res && res.error) || "Could not load Personal Mixes"));
    return;
  }
  const mixes = res.mixes || [];
  const settings = res.settings || {};
  let serverMap = (pmStatus && pmStatus.servers) || {};
  const active = activeServers(status);
  let selectedId = mixes[0] ? mixes[0].id : null;

  const grid = h("div", { class: "picks-grid" });
  const stripSlot = h("div", {});
  const detail = h("div", {});

  const refreshServerStatus = async () => {
    const next = await api("personal_mix_status", undefined, { bypassCache: true }).catch(() => ({}));
    serverMap = (next && next.servers) || {};
    renderGrid();
    renderDetail();
  };

  const renderStrip = () => {
    const grouped = new Map();
    for (const [id, label] of active) {
      for (const entry of (serverMap[id] || [])) {
        const mixObj = mixes.find((x) => x.id === entry.mix_id);
        const display = (mixObj && mixObj.label) || entry.title || entry.mix_id;
        if (!grouped.has(entry.mix_id)) grouped.set(entry.mix_id, { id: entry.mix_id, label: display, entries: [] });
        grouped.get(entry.mix_id).entries.push({ id, label, entry });
      }
    }
    const items = [...grouped.values()].map((g) => {
      const epochs = g.entries.map((x) => Number(x.entry.pushed_at || 0)).filter((n) => n > 0);
      return { ...g, latest: epochs.length ? Math.max(...epochs) : 0 };
    }).sort((a, b) => (b.latest !== a.latest ? b.latest - a.latest : a.label.localeCompare(b.label)));
    if (!items.length) { stripSlot.replaceChildren(); return; }
    stripSlot.replaceChildren(h("div", { class: "picks-on-server row" },
      h("span", { class: "muted small", style: "font-weight:600" }, "On server:"),
      ...items.map((item) => {
        const dl = shortDateLabel(item.latest);
        const text = dl ? `✓ ${item.label} • ${dl}` : `✓ ${item.label}`;
        const tooltip = "Last updated on server:\n" + item.entries.map((e) =>
          `${e.label}: ${fullDateTooltip(e.entry.pushed_at) || "date unknown"}`
        ).join("\n");
        const chip = h("button", {
          type: "button", class: "chip sm accent",
          title: `${tooltip}\n\nClick to select mix`,
          onclick: () => { selectedId = item.id; renderGrid(); renderDetail(); },
        }, text);
        return chip;
      })));
  };

  const renderDetail = () => {
    const m = mixes.find((x) => x.id === selectedId);
    if (!m) { detail.replaceChildren(); return; }
    const autoKey = AUTO_KEYS[m.id];
    const autoOn = Boolean(settings[AUTO_FLAG_FIELD[m.id]]);

    const sendBtns = active.length && m.ready ? [
      ...(active.length > 1 ? [(() => {
        const b = h("button", { type: "button", class: "btn sm primary" }, "Publish to All");
        b.onclick = async () => {
          b.disabled = true;
          const r = await api("personal_mix_publish", { mix_id: m.id });
          b.disabled = false;
          toast(r && r.success ? `Published ${m.label} to ${(r.sent_to || []).join(" and ")}` : ((r && r.error) || "Publish failed"));
          await refreshServerStatus();
        };
        return b;
      })()] : []),
      ...active.map(([id, label]) => {
        const b = h("button", { type: "button", class: "btn sm" + (active.length === 1 ? " primary" : "") }, `Send to ${label}`);
        b.onclick = async () => {
          b.disabled = true;
          const r = await api("personal_mix_publish", { mix_id: m.id, target: id });
          b.disabled = false;
          toast(r && r.success ? `Sent ${m.label} to ${label}` : ((r && r.error) || "Send failed"));
          await refreshServerStatus();
        };
        return b;
      }),
    ] : [];

    const placementChips = active.map(([id, label]) => {
      const match = (serverMap[id] || []).find((e) => e.mix_id === m.id);
      const d = match ? shortDateLabel(match.pushed_at) : null;
      const chipText = match ? (d ? `On ${label} • Updated ${d}` : `On ${label}`) : `Not on ${label}`;
      const fullWhen = match ? fullDateTooltip(match.pushed_at) : null;
      const tooltip = match
        ? (fullWhen ? `${m.title} — last updated on ${label}: ${fullWhen}` : `${m.title} is on ${label}`)
        : `${m.title} is not on ${label}`;
      const chip = h("span", { class: "chip sm" + (match ? " accent" : ""), title: tooltip }, chipText);
      if (!match) return h("span", { class: "picks-place" }, chip);
      const rm = h("button", {
        type: "button", class: "btn sm",
        disabled: !canEdit(),
        title: canEdit() ? `Delete ${m.title} from ${label}` : READ_ONLY_HINT,
      }, `Remove from ${label}`);
      rm.onclick = async () => {
        if (!window.confirm(`Delete ${m.title} from ${label}?`)) return;
        rm.disabled = true;
        const r = await api("personal_mix_remove", { mix_id: m.id, target: id });
        toast(r && r.success ? `Removed from ${label}` : ((r && r.error) || "Remove failed"));
        await refreshServerStatus();
      };
      return h("span", { class: "picks-place" }, chip, rm);
    });

    const autoBox = h("input", {
      type: "checkbox",
      checked: autoOn,
      disabled: !canEdit(),
      onchange: async (e) => {
        const val = e.target.checked;
        const r = await api("app_settings_update", { values: { [autoKey]: val } });
        if (r && r.success !== false) {
          settings[AUTO_FLAG_FIELD[m.id]] = val;
          toast(`${m.label} auto-publish: ${val ? "on" : "off"}`);
          renderGrid();
        } else {
          autoBox.checked = !val;
          toast((r && r.error) || "Could not save");
        }
      },
    });

    const box = h("div", { class: "pick-preview" });
    const first = (m.tracks || [])[0];
    if (first && first.rating_key) {
      getCoverArtUrl(first.rating_key, 80).then((u) => {
        if (!u) return;
        const img = new Image();
        img.onload = () => applyArtTint(box, img);
        img.src = u;
      });
    }
    const badgesRow = (m.badges || []).length
      ? h("div", { class: "row", style: "gap:6px;flex-wrap:wrap;margin-bottom:8px" },
          m.badges.map((b) => h("span", { class: "chip sm" }, b)))
      : null;

    const autoCadence = (m.id === "daily_mix" || settings.refresh_pushed !== "daily") ? "Weekly" : "Daily";
    box.append(
      h("div", { class: "row", style: "justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:8px" },
        h("div", {}, h("b", {}, m.title), " ", h("span", { class: "muted small" }, m.subtitle || "")),
        h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
          h("label", {
            class: "picks-tint muted small",
            title: canEdit() ? `Automatically updates ${m.title} (${autoCadence.toLowerCase()}, after your morning schedule time)` : READ_ONLY_HINT,
          }, autoBox, `Auto-publish (${autoCadence})`),
          ...sendBtns)),
      h("div", { class: "picks-placement row", style: "margin-bottom:8px" }, ...placementChips),
      badgesRow,
      h("div", { class: "pick-list" }, (m.tracks || []).map(pickMixTrackRow)));
    detail.replaceChildren(box);
  };

  const renderGrid = () => {
    renderStrip();
    grid.replaceChildren(...mixes.map((m) => {
      const matching = active.map(([id, label]) => {
        const entry = (serverMap[id] || []).find((e) => e.mix_id === m.id);
        return entry ? { label, entry } : null;
      }).filter(Boolean);
      const baseFooter = m.ready ? `${m.track_count} tracks` : "Not enough tracks";
      const footer = tileFooterText(baseFooter, matching.map((x) => x.entry.pushed_at), Math.floor(Date.now() / 1000));
      const suffix = matching.length
        ? "\n" + matching.map((x) => `Last updated on ${x.label}: ${fullDateTooltip(x.entry.pushed_at) || "pushed"}`).join(" • ")
        : "";
      const autoOn = Boolean(settings[AUTO_FLAG_FIELD[m.id]]);
      return h("button", {
        type: "button", class: "pick-tile", "aria-pressed": String(m.id === selectedId),
        title: `${m.title}: ${m.subtitle || ""}${suffix}`,
        onclick: () => { selectedId = m.id; renderGrid(); renderDetail(); },
      },
      h("div", { class: "pick-rail-info" },
        h("div", { class: "row", style: "gap:4px;align-items:center" },
          h("span", { class: "pick-name" }, m.label),
          autoOn ? h("span", { class: "muted small", title: "Auto-publish enabled", style: "color:var(--accent)" }, "↻") : null),
        h("span", { class: "muted small pick-why" }, m.subtitle || "")),
      h("span", { class: "muted small pick-count" + (matching.length ? " on-server" : "") }, footer));
    }));
  };

  const hasPushed = Object.values(serverMap).some((arr) => Array.isArray(arr) && arr.length > 0);
  const updatePushedBtn = hasPushed ? h("button", {
    type: "button", class: "btn sm",
    title: "Rebuilds and updates all existing Personal Mix playlists on your servers in place",
    onclick: async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      const r = await api("personal_mix_refresh_pushed", {});
      b.disabled = false;
      toast(r && r.success ? `Updated ${r.refreshed || 0} pushed Personal Mix(es)` : ((r && r.error) || "Update failed"));
      await refreshServerStatus();
    },
  }, "Update pushed") : null;

  const rotateBtn = h("button", {
    type: "button", class: "btn sm",
    title: "Rotate Daily Mix weekly anchor",
    onclick: () => { dailyMixOffset += 1; renderPersonalMixesBody(container, status); },
  }, "Rotate Daily Mix");

  const refreshBtn = h("button", {
    type: "button", class: "btn sm",
    title: "Refresh preview mixes only (does not modify playlists on your servers)",
    onclick: () => renderPersonalMixesBody(container, status),
  }, "Refresh");

  const signalChips = (res.history_sources || []).length
    ? h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
        res.history_sources.map((src) => h("span", { class: "chip sm" }, src)))
    : h("span", {});

  container.replaceChildren(
    ...(res.note ? [h("p", { class: "muted" }, res.note)] : []),
    h("div", { class: "row", style: "justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px" },
      signalChips,
      h("div", { class: "row picks-tools" },
        refreshPushedSelect("PERSONAL_MIX_REFRESH_PUSHED", settings.refresh_pushed || "off", "Refresh pushed", (val) => {
          settings.refresh_pushed = val;
          renderDetail();
        }),
        updatePushedBtn, rotateBtn, refreshBtn)),
    h("div", { class: "picks-split" },
      h("div", { class: "picks-rail" }, stripSlot, grid),
      detail));
  renderGrid();
  renderDetail();
}
