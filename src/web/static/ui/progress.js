import { h, store } from "./dom.js";
import { refreshJobs } from "./jobs_indicator.js";

const STAGES = [
  { id: 0, title: "Atmospheric & Biometrics", icon: "✦", match: ["weather", "readiness", "health", "oura"] },
  { id: 1, title: "Catalog & Sonic Bridges", icon: "♫", match: ["sonic", "similar", "candidate", "bridge", "pool"] },
  { id: 2, title: "Narrative Synthesis", icon: "⚙", match: ["gemini", "openai", "claude", "chatgpt", "llm", "ai provider", "prompt", "judge", "shootout"] },
  { id: 3, title: "Provenance & Mastering", icon: "⚡", match: ["master", "volume", "loudness", "provenance", "normaliz"] },
  { id: 4, title: "Publishing", icon: "✓", match: ["publish", "push", "creating playlist", "upsert"] },
];

export function progressBlock() {
  const chip = h("span", { class: "chip accent" }, "Starting");
  const msg = h("span", { class: "muted small" }, "");
  const fill = h("i");
  const el = h("div", { hidden: true, class: "progress" },
    h("div", { class: "row" }, chip, msg),
    h("div", { class: "bar" }, fill)
  );

  el.update = (job) => {
    const p = (job && job.progress) || {};
    chip.textContent = p.phase || "Working";
    msg.textContent = p.message || "";
    if (typeof p.pct === "number") {
      fill.style.animation = "none";
      fill.style.marginLeft = "0";
      fill.style.width = Math.max(3, p.pct) + "%";
    } else {
      fill.style.animation = "";
      fill.style.width = "";
      fill.style.marginLeft = "";
    }
  };
  return el;
}

export function curationProgressStrip(host) {
  let startTime = Date.now();
  let timerId = null;

  const timerText = h("span", { class: "elapsed-time" }, "0s");
  const stepChips = STAGES.map((s) =>
    h("span", { class: `synth-step synth-step-${s.id}`, "data-step": String(s.id) },
      h("span", { class: "step-ico" }, s.icon),
      s.title
    )
  );

  const detailText = h("div", { class: "synth-detail muted small" }, "Initializing acoustic environment…");
  const waveBar = h("div", { class: "synth-wave-bar" }, h("div", { class: "synth-wave-shimmer" }));

  const container = h("div", { class: "card curation-synthesis-card", hidden: true },
    h("div", { class: "row between" },
      h("div", { class: "chip accent" }, "AI Synthesis in progress"),
      timerText
    ),
    h("div", { class: "synth-steps-row" }, ...stepChips),
    detailText,
    waveBar
  );

  container.start = () => {
    startTime = Date.now();
    container.hidden = false;
    stepChips.forEach((c) => c.classList.remove("active", "done"));
    stepChips[0].classList.add("active");
    clearInterval(timerId);
    timerId = setInterval(() => {
      const elapsed = Math.round((Date.now() - startTime) / 1000);
      timerText.textContent = `${elapsed}s`;
    }, 1000);
  };

  container.stop = () => {
    clearInterval(timerId);
    container.hidden = true;
  };

  container.update = (job) => {
    if (!job) return;
    if (container.hidden) container.start();
    const p = job.progress || {};
    const text = (p.message || p.phase || "").toLowerCase();
    detailText.textContent = p.message || p.phase || "Curating…";

    let activeStage = 0;
    for (const st of STAGES) {
      if (st.match.some((m) => text.includes(m))) {
        activeStage = st.id;
        break;
      }
    }

    stepChips.forEach((chip, idx) => {
      if (idx < activeStage) {
        chip.classList.remove("active");
        chip.classList.add("done");
      } else if (idx === activeStage) {
        chip.classList.remove("done");
        chip.classList.add("active");
      } else {
        chip.classList.remove("active", "done");
      }
    });
  };

  if (host && typeof host.append === "function") host.append(container);
  return container;
}

export async function runJob(action, params, onProgress) {
  const { api } = await import("../app.js");
  const start = await api(action, params);
  if (!start.success || !start.job_id) return start;
  refreshJobs();  // header pill: the job keeps running server-side if the user leaves this view
  return watchJob(start.job_id, onProgress);
}

/** Follows a running job (live stream, else polling) until it ends; returns its result. Safe to call for a
 * job started earlier, e.g. to re-attach progress when a view is reopened mid-run. */
export async function watchJob(jid, onProgress) {
  const { api, clearApiCache } = await import("./dom.js");
  const startHash = location.hash;
  // If the user moved to another section meanwhile, the caller's follow-up route() must not re-render
  // (or reset) the section they're on now. app.js route() honours this flag for the current tick only.
  const finish = (j) => {
    clearApiCache();
    if (location.hash !== startHash) {
      window.__cadenceJobLeftView = true;
      setTimeout(() => { window.__cadenceJobLeftView = false; }, 0);
    }
    return { ...(j.result || { success: false, error: "No result" }), _jobId: jid };
  };
  const key = store.get("cadence.key") || "";
  let useStream = true;

  // Try live streaming route first
  try {
    const res = await fetch(`/api/jobs/${jid}/stream`, {
      headers: { Authorization: "Bearer " + key },
    });

    if (res.ok && res.body) {
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop() || "";

        for (const block of lines) {
          for (const line of block.split("\n")) {
            if (line.startsWith("data:")) {
              try {
                const payload = JSON.parse(line.slice(5).trim());
                if (payload.job) {
                  const j = payload.job;
                  if (typeof onProgress === "function") onProgress(j);
                  else if (onProgress && onProgress.update) onProgress.update(j);
                  if (j.status !== "running") {
                    return finish(j);
                  }
                }
              } catch (e) {}
            }
          }
        }
      }
    } else {
      useStream = false;
    }
  } catch (e) {
    useStream = false;
  }

  // Fallback to polling
  while (true) {
    await new Promise((r) => setTimeout(r, 1400));
    const j = (await api("jobs/" + jid, undefined, { bypassCache: true })).job;
    if (!j) return { success: false, error: "Job lost" };
    if (typeof onProgress === "function") onProgress(j);
    else if (onProgress && onProgress.update) onProgress.update(j);
    if (j.status !== "running") return finish(j);
  }
}

export { runJob as runJobStreaming };
