import { h, api, toast, actionBtn } from "./dom.js";

export function renderStagedRefineBar(isLocalOnline, onUpdated) {
  if (!isLocalOnline) return null;
  const input = h("input", {
    type: "text",
    class: "input",
    placeholder: "Refine with Local LLM (e.g. swap out 90s tracks, lift energy)...",
    style: "flex:1;min-width:200px",
  });
  const refineBtn = actionBtn("Refine (Local)", "sm primary", async () => {
    const instruction = (input.value || "").trim();
    if (!instruction) return toast("Enter a refinement instruction");
    refineBtn.disabled = true;
    try {
      const res = await api("refine_staged", { instruction });
      if (res?.success) {
        toast(res.summary || "Playlist refined");
        input.value = "";
        onUpdated?.();
      } else {
        toast(res?.error || "Refinement failed");
      }
    } finally {
      refineBtn.disabled = false;
    }
  });
  const undoBtn = actionBtn("Undo", "sm", async () => {
    const res = await api("undo_refine_staged", {});
    if (res?.success) {
      toast("Restored previous staged playlist");
      onUpdated?.();
    } else {
      toast(res?.error || "Nothing to undo");
    }
  });
  return h(
    "div",
    { class: "card", style: "margin:8px 0;padding:10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
    input,
    refineBtn,
    undoBtn
  );
}

export function renderAskLibraryCard(isLocalOnline) {
  if (!isLocalOnline) return null;
  const input = h("input", {
    type: "text",
    class: "input",
    placeholder: "Ask My Library (e.g. chill jazz under 100 BPM unplayed 6 months)...",
    style: "flex:1;min-width:220px",
  });
  const resultsBox = h("div", { style: "margin-top:8px" });
  const searchBtn = actionBtn("Ask Library", "sm primary", async () => {
    const query = (input.value || "").trim();
    if (!query) return toast("Enter a search query");
    searchBtn.disabled = true;
    resultsBox.replaceChildren(h("span", { class: "muted" }, "Compiling filters…"));
    try {
      const res = await api("nl_search", { query, limit: 25 });
      if (!res?.success) {
        resultsBox.replaceChildren(h("span", { class: "muted" }, res?.error || "Search failed"));
        return;
      }
      const f = res.filters || {};
      const chips = [];
      if (f.bpm_min || f.bpm_max) chips.push(`BPM ${f.bpm_min || "?"}-${f.bpm_max || "?"}`);
      if (f.era_start || f.era_end) chips.push(`${f.era_start || "?"}-${f.era_end || "?"}`);
      if ((f.genres || []).length) chips.push(f.genres.join(", "));
      if ((f.moods || []).length) chips.push(f.moods.join(", "));
      if (f.unplayed_days) chips.push(`Unplayed >${f.unplayed_days}d`);
      const chipRow = h("div", { style: "display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px" },
        ...chips.map((c) => h("span", { class: "chip sm" }, c)),
        h("span", { class: "muted", style: "font-size:12px" }, `${res.count || 0} matches`)
      );
      const list = h("div", { style: "display:flex;flex-direction:column;gap:4px;max-height:220px;overflow:auto" },
        ...(res.tracks || []).slice(0, 20).map((t) =>
          h("div", { style: "font-size:12px;display:flex;justify-content:space-between;gap:8px" },
            h("span", {}, `${t.artist || "Unknown"} — ${t.title || "Untitled"}`),
            h("span", { class: "muted" }, [t.year, t.bpm ? `${Math.round(t.bpm)} BPM` : ""].filter(Boolean).join(" · "))
          )
        )
      );
      resultsBox.replaceChildren(chipRow, list);
    } finally {
      searchBtn.disabled = false;
    }
  });
  return h(
    "div",
    { class: "card", style: "margin-bottom:12px" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:center;margin-bottom:8px" },
      h("strong", {}, "Ask My Library"),
      h("span", { class: "chip sm ok" }, "Local LLM")
    ),
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap" }, input, searchBtn),
    resultsBox
  );
}

export function renderWeeklyDigestCard(digestRes, onRefresh) {
  const m = digestRes?.metrics || {};
  const r = m.ratings || {};
  const refreshBtn = actionBtn("Refresh Digest", "sm", async () => {
    refreshBtn.disabled = true;
    try {
      const fresh = await api("weekly_digest", { days: 7, force: true });
      onRefresh?.(fresh);
    } finally {
      refreshBtn.disabled = false;
    }
  });
  const chips = h("div", { style: "display:flex;gap:6px;flex-wrap:wrap;margin:6px 0" },
    h("span", { class: "chip sm" }, `${m.mix_count || 0} mixes (7d)`),
    h("span", { class: "chip sm" }, `👍 ${r.up || 0} · 👌 ${r.ok || 0} · 👎 ${r.down || 0}`),
    h("span", { class: "chip sm" }, `${m.unplayed_high_rated_count || 0} unplayed 4–5★ gems`)
  );
  const body = digestRes?.narrative
    ? h("div", { style: "white-space:pre-line;font-size:13px;line-height:1.45;margin-top:6px" }, digestRes.narrative)
    : h("div", { class: "muted", style: "font-size:12px;margin-top:6px" }, "Enable & start Local LLM for AI-synthesized weekly insights.");
  return h(
    "div",
    { class: "card" },
    h("div", { style: "display:flex;justify-content:space-between;align-items:center" },
      h("strong", {}, "Weekly Listening & Curation Digest"),
      refreshBtn
    ),
    chips,
    body
  );
}
