import { h, actionBtn, toast, fmtTs, store } from "../ui/dom.js";
import { runJobStreaming } from "../ui/progress.js";
import { steerPanel } from "./fitness_genres.js";

const isSynced = (r) => (r.sync_status || r.syncStatus || "").toLowerCase() === "synced";

function parseRoutineDate(iso) {
  if (!iso) return null;
  const raw = String(iso).trim();
  if (!raw) return null;
  if (!raw.includes("T") && /^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    const [y, m, d] = raw.split("-").map(Number);
    return new Date(y, m - 1, d);
  }
  const d = new Date(raw);
  return isNaN(d) ? null : d;
}

function fmtRoutineStamp(iso, includeTime = false) {
  if (!iso) return "";
  const raw = String(iso).trim();
  const d = parseRoutineDate(raw);
  if (!d) return raw.slice(0, 10);
  const now = new Date();
  const isToday = d.getFullYear() === now.getFullYear()
    && d.getMonth() === now.getMonth()
    && d.getDate() === now.getDate();
  const dateOpts = d.getFullYear() !== now.getFullYear()
    ? { month: "short", day: "numeric", year: "2-digit" }
    : { month: "short", day: "numeric" };
  const dateStr = d.toLocaleDateString(undefined, dateOpts);
  if ((includeTime || isToday) && raw.includes("T")) {
    const use24 = store.get("cadence.use24h") === true || store.get("cadence.use24h") === "true";
    const timeStr = d.toLocaleTimeString([], {
      hour: use24 ? "2-digit" : "numeric",
      minute: "2-digit",
      hour12: !use24,
    });
    return `${dateStr}, ${timeStr}`;
  }
  return dateStr;
}

function isDistinctEdit(createdIso, updatedIso) {
  const uRaw = String(updatedIso || "").trim();
  if (!uRaw) return false;
  const cRaw = String(createdIso || "").trim();
  if (!cRaw) return true;
  const cDate = parseRoutineDate(cRaw);
  const uDate = parseRoutineDate(uRaw);
  if (cDate && uDate) return Math.abs(uDate - cDate) >= 60_000;
  return cRaw !== uRaw;
}

function isSameLocalDay(aIso, bIso) {
  const dA = parseRoutineDate(aIso);
  const dB = parseRoutineDate(bIso);
  if (!dA || !dB) return false;
  return dA.getFullYear() === dB.getFullYear()
    && dA.getMonth() === dB.getMonth()
    && dA.getDate() === dB.getDate();
}

function formatSetLabel(s, idx) {
  const parts = [`S${(s.index ?? idx) + 1}:`];
  const st = String(s.type || "normal").toLowerCase();
  if (st !== "normal") parts.push(st.slice(0, 1).toUpperCase());
  const lbs = s.weight_lbs ?? (typeof s.weight_kg === "number" ? Math.round(s.weight_kg * 22.0462262) / 10 : null);
  if (typeof lbs === "number") {
    const clean = Number.isInteger(lbs) ? String(lbs) : lbs.toFixed(1).replace(/\.0$/, "");
    parts.push(`${clean} lb`);
  }
  if (s.reps != null) parts.push(`× ${s.reps}`);
  else if (s.duration_seconds != null) parts.push(`${s.duration_seconds}s`);
  else if (s.distance_meters != null) parts.push(`${s.distance_meters}m`);
  return parts.join(" ");
}

function buildExercisesBody(exList, details) {
  const hasDetails = Array.isArray(details) && details.length > 0;
  const rows = hasDetails
    ? details.map((ex, i) => {
      const sup = typeof ex.superset_id === "number"
        ? h("span", { class: "fit-ex-sup" }, `Superset ${String.fromCharCode(65 + (ex.superset_id % 26))}`)
        : null;
      const rest = ex.rest_seconds > 0
        ? h("span", { class: "fit-ex-rest muted" }, `${ex.rest_seconds}s rest`)
        : null;
      const notes = ex.notes ? h("div", { class: "fit-ex-notes muted" }, ex.notes) : null;
      const sets = Array.isArray(ex.sets) && ex.sets.length
        ? h("div", { class: "fit-ex-sets" }, ...ex.sets.map((s, si) => h("span", { class: "fit-ex-set" }, formatSetLabel(s, si))))
        : null;
      return h("div", { class: "fit-ex-item" },
        h("div", { class: "fit-ex-head" },
          h("span", { class: "muted" }, `${(ex.index ?? i) + 1}.`),
          h("strong", {}, ex.title || "Exercise"),
          sup,
          rest),
        notes,
        sets);
    })
    : exList.map((name, i) => h("div", { class: "fit-ex-item" },
      h("div", { class: "fit-ex-head" },
        h("span", { class: "muted" }, `${i + 1}.`),
        h("span", {}, name))));
  return h("div", { class: "fit-ex-list" }, ...rows);
}

function routineRow(rt, strip, bridgeMode, paddingPct, fitModel, idx = 0) {
  const synced = isSynced(rt);
  const baseMins = rt.duration_minutes || 0;
  const padNum = Number(paddingPct);
  const effectivePaddedMins = baseMins > 0 && !isNaN(padNum)
    ? baseMins + Math.ceil(baseMins * (padNum / 100))
    : (rt.padded_duration_minutes || baseMins);
  const mins = effectivePaddedMins ? `${effectivePaddedMins}m` : "";
  const run = (reroll, genre) => async () => {
    const payload = {
      routine_id: rt.id,
      reroll: reroll || undefined,
      genre: genre || undefined,
      sonic_bridge_mode: bridgeMode || undefined,
      padding_pct: !isNaN(padNum) ? padNum : undefined,
      model: (fitModel && fitModel !== "default") ? fitModel : undefined
    };
    let res;
    try {
      res = await runJobStreaming("hevy_curate", payload, strip);
    } finally {
      strip.stop();
    }
    if (res && res.success) { toast(`Soundtrack ${reroll ? "refreshed" : "curated"} for ${rt.title}`); location.hash = "staged"; }
    else toast((res && res.error) || "Curation failed");
  };
  const btn = actionBtn(synced ? `Re-roll${mins ? ` (${mins})` : ""}` : `Curate Mix${mins ? ` (${mins})` : ""}`, "sm", async () => {
    btn.disabled = true;
    try { await run(synced)(); } finally { btn.disabled = false; }
  });
  const steer = steerPanel(rt.id, async (genre) => { steer.hidden = true; btn.disabled = true; try { await run(true, genre)(); } finally { btn.disabled = false; } });
  const chev = h("button", { type: "button", class: "btn sm", "aria-label": "Steer and re-roll", title: "Steer & Re-Roll Mix", onclick: () => steer.toggle() }, "▾");
  const exList = (rt.exercises || []).map((e) => (typeof e === "string" ? e : e.name || "Exercise"));
  const base = baseMins ? `${baseMins}m` : "";
  const metaParts = [];
  if (base && mins && effectivePaddedMins > baseMins) {
    const padLabel = !isNaN(padNum) ? ` + ${padNum}% buffer` : "";
    metaParts.push(h("span", {
      title: `Estimated workout duration (${base} incl. sets, rest timers & station transitions)${padLabel} → ${mins} mix`,
    }, `${base} est. → ${mins} mix`));
  } else if (base) {
    metaParts.push(h("span", {
      title: "Estimated workout duration (incl. sets, rest timers & station transitions)",
    }, `${base} est.`));
  } else if (mins) {
    metaParts.push(h("span", { title: "Target mix duration" }, `${mins} mix`));
  }

  if (rt.last_performed_at) {
    const loggedTip = `Last logged in Hevy: ${fmtTs(rt.last_performed_at)}${rt.times_completed > 0 ? ` • ${rt.times_completed} logged` : ""}`;
    metaParts.push(h("span", { title: loggedTip }, `Last taken ${fmtRoutineStamp(rt.last_performed_at)}`));
  } else {
    metaParts.push(h("span", { title: "Never logged in Hevy" }, "Never logged"));
  }

  const showCreated = Boolean(rt.created_at && String(rt.created_at).trim());
  const showEdited = isDistinctEdit(rt.created_at, rt.updated_at);
  const sameDayPair = showCreated && showEdited && isSameLocalDay(rt.created_at, rt.updated_at);
  if (showCreated) {
    metaParts.push(h("span", {
      title: `Created in Hevy: ${fmtTs(rt.created_at)}`,
    }, `Created ${fmtRoutineStamp(rt.created_at, sameDayPair)}`));
  }
  if (showEdited) {
    metaParts.push(h("span", {
      title: `Edited in Hevy: ${fmtTs(rt.updated_at)}`,
    }, `Edited ${fmtRoutineStamp(rt.updated_at, sameDayPair)}`));
  }
  if (synced && rt.playlist_pushed_at > 0) {
    const genIso = new Date(rt.playlist_pushed_at * 1000).toISOString();
    const genSameDay = showEdited && isSameLocalDay(genIso, rt.updated_at);
    metaParts.push(h("span", {
      title: `Last generated: ${fmtTs(genIso)}`,
    }, `Last generated ${fmtRoutineStamp(genIso, genSameDay)}`));
  }
  if (rt.muscle_summary) {
    metaParts.push(h("span", { title: rt.muscle_summary }, rt.muscle_summary));
  }

  const metaChildren = [];
  metaParts.forEach((node, idx) => {
    if (idx > 0) metaChildren.push(" · ");
    metaChildren.push(node);
  });
  let exBuilt = false;
  const exWrap = exList.length ? h("details", {
    class: "fit-ex",
    ontoggle: () => {
      if (exWrap.open && !exBuilt) {
        exBuilt = true;
        exWrap.append(buildExercisesBody(exList, rt.exercise_details));
      }
    }
  },
    h("summary", {},
      h("span", { class: "fit-ex-label" }, `Exercises (${exList.length})`),
      h("span", { class: "fit-ex-preview" }, "· " + exList.join(", "))),
  ) : null;
  return h("div", { class: idx >= 6 ? "fit-row deferred-fit-row" : "fit-row" },
    h("div", { class: "fit-row-main" },
      h("div", { class: "fit-row-title" },
        h("b", {}, rt.category_tag ? `[${rt.category_tag}] ${rt.title}` : (rt.title || "Routine")),
        synced ? h("span", { class: "chip sm ok" }, "✓ Synced") : h("span", { class: "chip sm accent" }, "✦ New")),
      h("div", { class: "muted small" }, ...metaChildren)),
    h("div", { class: "fit-row-actions" }, btn, chev),
    steer,
    exWrap);
}

export function routinesCard(res, strip, bridgeMode, paddingPct, fitModel) {
  const routines = res.routines || [];
  const folders = res.folders || [];
  const tags = res.category_tags || [];
  let folder = "all", filter = "all", q = "";
  const slot = h("div", { class: "fit-slot" });
  const folderSel = h("select", { "aria-label": "Folder" },
    h("option", { value: "all" }, `Folder: All (${routines.length})`),
    ...folders.map((f) => h("option", { value: "f:" + f.id }, `${f.title} (${f.routine_count})`)),
    ...tags.map((t) => h("option", { value: t.id }, `[${t.title}] (${t.routine_count})`)),
    res.unassigned_count ? h("option", { value: "none" }, `Unassigned (${res.unassigned_count})`) : null);
  const search = h("input", { type: "search", placeholder: "Search routine titles, exercises, notes…" });
  const pills = h("div", { class: "preset-pills" });
  const counts = { all: routines.length, new: routines.filter((r) => !isSynced(r)).length, synced: routines.filter(isSynced).length };
  const paint = () => {
    const needle = q.trim().toLowerCase();
    const rows = routines.filter((r) => {
      if (folder.startsWith("f:") && String(r.folder_id) !== folder.slice(2)) return false;
      if (folder.startsWith("tag:") && "tag:" + (r.category_tag || "") !== folder) return false;
      if (folder === "none" && r.folder_id != null) return false;
      if (filter === "new" && isSynced(r)) return false;
      if (filter === "synced" && !isSynced(r)) return false;
      if (!needle) return true;
      return [r.title, r.muscle_summary, r.folder_name].some((x) => (x || "").toLowerCase().includes(needle))
        || (r.exercises || []).some((e) => (typeof e === "string" ? e : e.name || "").toLowerCase().includes(needle));
    }).map((r, i) => routineRow(r, strip, bridgeMode, paddingPct, fitModel, i));
    slot.replaceChildren(...(rows.length ? rows : [h("p", { class: "muted small" }, "No routines match.")]));
    pills.replaceChildren(...[["all", "All"], ["new", "New"], ["synced", "Synced"]].map(([id, l]) =>
      h("button", { type: "button", class: `preset-pill ${filter === id ? "active" : ""}`, onclick: () => { filter = id; paint(); } }, `${l} (${counts[id]})`)));
  };
  let searchTimer = null;
  folderSel.onchange = () => { folder = folderSel.value; paint(); };
  search.oninput = () => { q = search.value; clearTimeout(searchTimer); searchTimer = setTimeout(paint, 90); };
  paint();
  return h("div", { class: "card" },
    h("div", { class: "section-header" }, h("span", { class: "icon" }, "☰"), `CONTINUUM FIT ROUTINES (${routines.length})`),
    h("div", { class: "fit-toolbar" }, folderSel, search),
    pills, slot);
}
