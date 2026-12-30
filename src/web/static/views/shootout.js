import { h, api, actionBtn, toast, num, field, optionsEl, fmtTs, renderJudgeBullets } from "../ui/dom.js";
import { runJobStreaming, watchJob, curationProgressStrip } from "../ui/progress.js";
import { runningJob } from "../ui/jobs_indicator.js";
import { winRateChart } from "../ui/charts.js";
import { parseServerBadges, displayTitleOf } from "../ui/playlist_detail.js";

function matchArchiveForShootout(item, archivedList) {
  const ts = Date.parse(item.timestamp || "");
  if (isNaN(ts) || !Array.isArray(archivedList)) return null;
  const wanted = String(item.decision === "BOTH" ? item.candidate_a_model : item.winner_model || "").toLowerCase();
  const near = [];
  for (const arch of archivedList) {
    const ats = Date.parse(arch.pushed_at || arch.timestamp || "");
    if (isNaN(ats)) continue;
    const diffSec = Math.abs(ats - ts) / 1000;
    if (diffSec <= 120) near.push({ arch, diffSec });
  }
  if (!near.length) return null;
  const preferred = near.filter((x) => wanted && String(x.arch.model || "").toLowerCase() === wanted);
  const pool = preferred.length ? preferred : near;
  pool.sort((a, b) => a.diffSec - b.diffSec);
  return pool[0].arch;
}

function resolveShootoutTitle(item, matchedArch) {
  if (item.playlist_title) return item.playlist_title;
  if (matchedArch) return displayTitleOf(matchedArch);
  if (item.routine_title) return `[Continuum Fit] - ${item.routine_title}`;
  if (item.prompt) return item.prompt;
  return "Curated Session";
}

export async function renderShootoutView() {
  const [sRes, arRes] = await Promise.all([
    api("shootout_history"),
    api("archived")
  ]);

  const t = (sRes && sRes.shootout_telemetry) || {};
  const archivedList = (arRes && arRes.archived_playlists) || [];
  const total = t.total_shootouts || 0;

  // 1. Telemetry & Win-Rate Card
  const gemWins = t.gemini_wins || 0;
  const gptWins = t.chatgpt_wins || 0;
  const claudeWins = t.claude_wins || 0;
  const bothWins = t.both_pushed || 0;

  const chartEl = total > 0 ? winRateChart(gemWins, gptWins, claudeWins) : null;

  const statBadges = [
    h("div", { class: "stat-card" },
      h("span", { class: "muted small" }, "Total Shootouts"),
      h("div", { class: "stat-value" }, String(total)),
      h("span", { class: "muted small" }, `${t.average_shared_picks ?? 0} avg shared picks`)
    ),
    h("div", { class: "stat-card" },
      h("span", { class: "muted small" }, "Gemini Wins"),
      h("div", { class: "stat-value accent" }, `${gemWins}`),
      h("span", { class: "muted small" }, `${t.gemini_win_rate_pct ?? 0}% win rate`)
    ),
    h("div", { class: "stat-card" },
      h("span", { class: "muted small" }, "ChatGPT Wins"),
      h("div", { class: "stat-value ok" }, `${gptWins}`),
      h("span", { class: "muted small" }, `${t.chatgpt_win_rate_pct ?? 0}% win rate`)
    ),
  ];

  if (claudeWins > 0) {
    statBadges.push(
      h("div", { class: "stat-card" },
        h("span", { class: "muted small" }, "Claude Wins"),
        h("div", { class: "stat-value" }, `${claudeWins}`),
        h("span", { class: "muted small" }, `${t.claude_win_rate_pct ?? 0}% win rate`)
      )
    );
  }

  const telemetryCard = h("div", { class: "card" },
    h("div", { class: "row between" },
      h("h2", {}, "AI Shootout Record"),
      bothWins ? h("span", { class: "chip" }, `${bothWins} both published`) : null
    ),
    h("div", { class: claudeWins > 0 ? "grid four" : "grid three", style: "margin-top:12px" }, ...statBadges),
    chartEl ? h("div", { style: "margin-top:16px" }, chartEl) : null
  );

  // 2. Launch Shootout Card
  const promptInput = h("textarea", {
    placeholder: "e.g. 90s shoegaze and dream pop with soaring guitar reverbs and fuzzy basslines",
    rows: 3
  });
  const durInput = num(45, 10, 180, 5);
  const modeSel = optionsEl([
    ["balanced", "Balanced"],
    ["favorites", "Favorites"],
    ["discovery", "Discovery"]
  ], "balanced");

  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:12px" });
  const strip = curationProgressStrip(progressWrap);

  const launchBtn = actionBtn("Launch Shootout", "primary", async () => {
    const params = {
      prompt: promptInput.value.trim(),
      duration: parseInt(durInput.value, 10) || 45,
      mode: modeSel.value,
      compare: true
    };
    launchBtn.disabled = true;
    try {
      const res = await runJobStreaming("generate", params, strip);
      if (res.success) {
        toast("Shootout candidates generated! Reviewing A/B.");
        location.hash = "staged";
      } else {
        toast(res.error || "Generation failed");
      }
    } finally {
      launchBtn.disabled = false;
      strip.stop();
    }
  });

  runningJob("generate").then(async (job) => {
    if (!job) return;
    launchBtn.disabled = true;
    strip.start();
    try {
      const res = await watchJob(job.id, strip);
      if (res.success && location.hash.startsWith("#shootout")) {
        toast("Shootout candidates generated! Reviewing A/B.");
        location.hash = "staged";
      }
    } finally {
      launchBtn.disabled = false;
      strip.stop();
    }
  });

  const launchCard = h("div", { class: "card" },
    h("h2", {}, "Launch Shootout Lab"),
    h("p", { class: "muted small" }, "Pit two AI curation models head-to-head on the same musical brief to evaluate transitions, curation diversity, and vibe fidelity."),
    h("div", { style: "margin-top:12px" },
      field("Prompt / Concept", promptInput)
    ),
    h("div", { class: "grid two", style: "margin-top:8px" },
      field("Duration (minutes)", durInput),
      field("Curation Mode", modeSel)
    ),
    h("div", { class: "row", style: "margin-top:16px" }, launchBtn),
    progressWrap
  );

  // 3. Historical Shootout Decisions
  const recents = t.recent_shootouts || [];
  const decisionRows = recents.length ? recents.map((item) => {
    const matchedArch = matchArchiveForShootout(item, archivedList);
    const titleStr = resolveShootoutTitle(item, matchedArch);
    const decision = String(item.decision || "").toUpperCase();
    const winnerModel = item.winner_model || (decision === "A" ? item.candidate_a_model : item.candidate_b_model) || decision;
    const decChip = decision === "BOTH" ? h("span", { class: "chip sm ok" }, "BOTH PUSHED")
      : (decision === "A" || decision === "B") ? h("span", { class: "chip sm accent shootout-winner-chip", title: winnerModel }, `WINNER: ${winnerModel}`)
      : h("span", { class: "chip sm" }, decision || "RECORDED");

    const promptSub = item.prompt && item.prompt !== titleStr ? item.prompt : null;
    const rationale = item.comparison_summary || item.judge_rationale;

    return h("div", { class: "list-row shootout-history-row" },
      h("div", { class: "info" },
        h("div", { class: "row between", style: "margin-bottom:4px" },
          h("div", { class: "row", style: "gap:6px;min-width:0" },
            h("span", { class: "t", style: "font-weight:600;overflow-wrap:anywhere" }, titleStr),
            ...parseServerBadges(item),
            item.routine_title ? h("span", { class: "chip sm ok" }, `Workout: ${item.routine_title}`) : null
          ),
          decChip
        ),
        promptSub ? h("div", { class: "small", style: "color:var(--text);opacity:0.88;margin-bottom:2px;overflow-wrap:anywhere" }, promptSub) : null,
        h("div", { class: "muted small", style: "overflow-wrap:anywhere" },
          `Candidate A: ${item.candidate_a_model || "—"} vs Candidate B: ${item.candidate_b_model || "—"}`,
          item.shared_picks_count != null ? ` · ${item.shared_picks_count} shared tracks` : "",
          item.track_count ? ` · ${item.track_count} tracks` : ""
        ),
        rationale ? h("details", { class: "why", style: "margin-top:4px" },
          h("summary", {}, "Judge Comparison"),
          renderJudgeBullets(rationale)
        ) : null
      ),
      h("div", { class: "muted small shootout-history-ts", style: "text-align:right;white-space:nowrap" }, item.timestamp ? fmtTs(item.timestamp) : "")
    );
  }) : [h("p", { class: "muted small" }, "No shootout decisions recorded yet.")];

  const historyCard = h("div", { class: "card" },
    h("h2", {}, `Recent Shootouts (${recents.length})`),
    ...decisionRows
  );

  return h("div", {}, telemetryCard, launchCard, historyCard);
}
