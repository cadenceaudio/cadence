/**
 * Header pill for long jobs running on the server (Crate Digger, Flow, syncs, curation...).
 * Jobs keep running server-side when you switch views; this shows them from anywhere with elapsed time,
 * links back to the view that owns them, and briefly confirms when they finish.
 */
import { h, api } from "./dom.js";

const LABELS = {
  discover: ["Crate Digger", "discover"], artist_graph_sync: ["Similar graph sync", "discover"],
  daily_pulse: ["Flow", "pulse"], generate: ["AI DJ curation", "create"],
  song_path: ["Song Path", "create"], sonic_depth: ["Sonic Depth", "create"],
  push: ["Publishing", "staged"], repush_archived: ["Re-publishing", "library"],
  hevy_sync: ["Hevy sync", "fitness"], hevy_curate: ["Fit curation", "fitness"],
  library_sync: ["Library sync", "status"], jellyfin_sync: ["Jellyfin sync", "status"],
  ratings_sync: ["Ratings sync", "status"], oura_sync: ["Oura sync", "status"], whoop_sync: ["Whoop sync", "status"],
};

const labelOf = (action) => (LABELS[action] || [String(action || "Job").replace(/_/g, " "), null]);
const elapsed = (start) => {
  const s = Math.max(0, Math.round(Date.now() / 1000 - start));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

let pill = null;
let running = [];
let finished = null;      // { action, ok, until }
let pollTimer = null;
let tickTimer = null;

function ensurePill() {
  if (pill) return pill;
  const bell = document.getElementById("bell");
  if (!bell) return null;
  pill = h("button", { type: "button", class: "btn sm jobs-pill", hidden: true, "aria-live": "polite" });
  pill.onclick = () => {
    const job = running[0] || finished;
    const view = job && labelOf(job.action)[1];
    if (view) location.hash = view;
  };
  bell.before(pill);
  return pill;
}

function render() {
  const el = ensurePill();
  if (!el) return;
  if (running.length) {
    const first = running[0];
    const more = running.length > 1 ? ` +${running.length - 1}` : "";
    const phase = first.progress && first.progress.phase && first.progress.phase !== "Starting" ? ` — ${first.progress.phase}` : "";
    el.replaceChildren(h("span", { class: "jobs-spin", "aria-hidden": "true" }),
      `${labelOf(first.action)[0]}${phase} · ${elapsed(first.started)}${more}`);
    el.title = "Running in the background. Click to open its section.";
    el.hidden = false;
  } else if (finished && Date.now() < finished.until) {
    el.replaceChildren(`${finished.ok ? "✓" : "⚠"} ${labelOf(finished.action)[0]} ${finished.ok ? "finished" : "failed"}`);
    el.title = "Click to open its section.";
    el.hidden = false;
  } else {
    el.hidden = true;
  }
}

/** Fetches the job list once and keeps polling only while something is running. */
export async function refreshJobs() {
  let r;
  try { r = await api("jobs", undefined, { bypassCache: true }); } catch (e) { return; }
  const jobs = (r && r.jobs) || [];
  const nowRunning = jobs.filter((j) => j.status === "running");
  const ended = running.filter((old) => !nowRunning.some((j) => j.id === old.id));
  if (ended.length) {
    const done = jobs.find((j) => j.id === ended[0].id);
    finished = { action: ended[0].action, ok: done ? done.status === "done" : false, until: Date.now() + 8000 };
    setTimeout(render, 8100);
    document.dispatchEvent(new CustomEvent("cadence:job-finished", { detail: done || ended[0] }));
  }
  running = nowRunning;
  render();
  // One steady interval while anything runs (a chained setTimeout gets throttled in background tabs).
  if (running.length && !pollTimer) pollTimer = setInterval(refreshJobs, 3000);
  if (!running.length && pollTimer) { clearInterval(pollTimer); pollTimer = null; }
  if (running.length && !tickTimer) tickTimer = setInterval(render, 1000);
  if (!running.length && tickTimer) { clearInterval(tickTimer); tickTimer = null; }
}

/** The first running job whose action matches any name in `actions`. */
export async function runningAnyJob(actions) {
  const wanted = new Set(Array.isArray(actions) ? actions : [actions]);
  let r;
  try { r = await api("jobs", undefined, { bypassCache: true }); } catch (e) { return null; }
  const job = ((r && r.jobs) || []).find((j) => wanted.has(j.action) && j.status === "running") || null;
  if (job && !running.some((j) => j.id === job.id)) refreshJobs();  // keep the header pill in step
  return job;
}

/** The running job for `action`, if any (e.g. to re-attach progress when a view opens). */
export function runningJob(action) {
  return runningAnyJob([action]);
}
