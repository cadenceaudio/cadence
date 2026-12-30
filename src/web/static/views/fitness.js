import { h, api, actionBtn, toast, route } from "../ui/dom.js";
import { runJobStreaming, watchJob, curationProgressStrip } from "../ui/progress.js";
import { runningAnyJob } from "../ui/jobs_indicator.js";
import { settingSelect, settingSwitch, curationMethodInfoBtn } from "../ui/settings_ctl.js";
import { genreSteeringBlock } from "./fitness_genres.js";
import { routinesCard } from "./fitness_routines.js";

export async function renderFitnessView() {
  const [routinesRes, settingsRes, statusRes, genreRes, modelsRes] = await Promise.all([
    api("hevy_routines"),
    api("app_settings"),
    api("status"),
    api("fit_genres").catch(() => ({})),
    api("models_catalog").catch(() => ({}))
  ]);

  if (!routinesRes.success) {
    return h("div", { class: "card" },
      h("h2", {}, "Hevy Fitness Integration"),
      h("p", { class: "muted" }, routinesRes.error || "Hevy is not configured. Configure your Hevy API credentials in Continuum on the Mac.")
    );
  }

  const routines = routinesRes.routines || [];
  const settings = (settingsRes && settingsRes.settings) || {};
  const hevyFreshness = statusRes?.provider_data_summaries?.hevy?.freshness;

  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:12px" });
  const strip = curationProgressStrip(progressWrap);
  runningAnyJob(["hevy_sync", "hevy_curate"]).then(async (job) => {
    if (!job) return;
    strip.start();
    try {
      const res = await watchJob(job.id, strip);
      if (res.success && location.hash.startsWith("#fitness")) {
        toast(job.action === "hevy_sync" ? "Routines synced from Hevy" : "Workout mix curated!");
        route(true);
      }
    } finally {
      strip.stop();
    }
  });

  const syncBtn = actionBtn("Force Sync Hevy API", "sm", async () => {
    syncBtn.disabled = true;
    try {
      const res = await runJobStreaming("hevy_sync", {}, strip);
      if (res.success) {
        toast("Routines synced from Hevy");
        route();
      } else {
        toast(res.error || "Sync failed");
      }
    } finally {
      syncBtn.disabled = false;
      strip.stop();
    }
  });

  const when = routinesRes.last_sync_iso ? new Date(routinesRes.last_sync_iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "never";
  const src = routinesRes.sync_source === "hevy_api" || routinesRes.sync_source === "api" ? "Live API" : "Cache";
  const pad = String(routinesRes.padding_pct ?? settings.HEVY_DURATION_PADDING_PCT ?? 25);
  const padPairs = [
    ["0", "0% (Exact)"],
    ["15", "15%"],
    ["25", "25%"],
    ["50", "50% (Heavy Rest)"],
    ["75", "75% (Extended / Marathon)"],
    ["100", "100%"]
  ];
  if (!padPairs.some(([v]) => v === pad)) padPairs.push([pad, `${pad}%`]);

  const fitModel = settings.CADENCE_FIT_MODEL || statusRes.cadence_fit_model || "default";
  const availableModels = (modelsRes && modelsRes.models) || [];
  const modelPairs = [
    ["default", "Default Active Curator"],
    ["local", "Smart Local (Offline / Fallback)"]
  ];
  for (const m of availableModels) {
    if (m.featured || m.id === fitModel) {
      const extra = [m.tagline, m.cost].filter(Boolean).join(" • ");
      modelPairs.push([m.id, extra ? `${m.label} (${extra})` : m.label]);
    }
  }
  if (!modelPairs.some(([v]) => v === fitModel)) {
    modelPairs.push([fitModel, fitModel]);
  }

  const lab = (t, c) => h("div", { class: "fit-set" }, h("span", { class: "muted small", style: "font-weight:600" }, t), c);
  const bool = (v, d) => v === undefined ? d : !(v === false || v === "false");
  const autoCurateOn = routinesRes.auto_curate_enabled ?? settings.HEVY_AUTO_CURATE_PLAYLISTS;

  const modelObj = availableModels.find((m) => m.id === fitModel);
  const modelShortName = fitModel === "default" ? "Default" : (fitModel === "local" ? "Smart Local" : (modelObj?.label || fitModel));

  const bridgeLabels = {
    off: "Off",
    subtle: "Subtle (Max 2)",
    balanced: "Balanced (Max 3)",
    expressive: "Expressive (Max 6)",
    acoustic_flow: "Flow Reorder"
  };
  const bridgeShortName = bridgeLabels[settings.CADENCE_FIT_BRIDGE_MODE] || "Subtle";
  const genreCount = (genreRes && genreRes.selected_global_genres && genreRes.selected_global_genres.length) || 0;

  const fitTarget = String(settings.CADENCE_FIT_PUSH_TARGETS || "global").toLowerCase();
  const activeTargets = [
    statusRes.enable_plex !== false ? ["plex", "Plex"] : null,
    statusRes.enable_navidrome ? ["navidrome", "Navidrome"] : null,
    statusRes.enable_jellyfin ? ["jellyfin", "Jellyfin"] : null,
  ].filter(Boolean);
  const targetPairs = [["global", "Use Global Targets (Default)"]];
  for (const [id, label] of activeTargets) targetPairs.push([id, `${label} Only`]);
  if (activeTargets.length > 1) targetPairs.push(["all", "All Enabled Servers"]);
  if (fitTarget && !targetPairs.some(([v]) => v === fitTarget)) {
    const known = { plex: "Plex", navidrome: "Navidrome", jellyfin: "Jellyfin" };
    targetPairs.push([fitTarget, known[fitTarget] ? `${known[fitTarget]} (Disabled)` : fitTarget]);
  }
  const targetShortName = {
    plex: "Plex Only",
    navidrome: "Navidrome Only",
    jellyfin: "Jellyfin Only",
    all: "All Enabled",
  }[fitTarget] || fitTarget;

  const summaryEl = h("summary", {},
    h("div", { class: "fit-chips" },
      h("span", { class: `chip sm ${autoCurateOn ? "ok" : ""}` }, `Auto-Curate: ${autoCurateOn ? "On" : "Off"}`),
      h("span", { class: "chip sm" }, `${pad}% Padding`),
      h("span", { class: "chip sm" }, `Model: ${modelShortName}`),
      fitTarget !== "global" ? h("span", { class: "chip sm" }, `Target: ${targetShortName}`) : null,
      h("span", { class: "chip sm" }, `Bridges: ${bridgeShortName}`),
      genreCount ? h("span", { class: "chip sm" }, `${genreCount} Genres`) : null
    ),
    h("span", { class: "btn sm ghost fit-toggle-btn" }, "Fit Settings")
  );

  const bodyEl = h("div", { class: "fit-settings-body" },
    h("div", { class: "row between", style: "gap:12px; flex-wrap:wrap" },
      h("label", { class: "row", style: "gap:8px" }, settingSwitch("HEVY_AUTO_CURATE_PLAYLISTS", autoCurateOn), "Auto-Curate on Routine Creation / Update"),
      lab("Time Padding:", settingSelect("HEVY_DURATION_PADDING_PCT", padPairs, pad, Number))),
    lab("Curator Model:", settingSelect("CADENCE_FIT_MODEL", modelPairs, fitModel)),
    lab("Push Target:", settingSelect("CADENCE_FIT_PUSH_TARGETS", targetPairs, fitTarget)),
    lab("Fit Method:", h("div", { class: "row", style: "gap:6px" }, settingSelect("CADENCE_FIT_METHOD", [
      ["auto_routine", "Auto Routine (Default)"],
      ["plateau", "Plateau (Steady Zone)"],
      ["interval_wave", "Interval Wave (HIIT)"],
      ["pyramid_ramp", "Pyramid Ramp"],
      ["deload_flow", "Deload Flow (Recovery)"],
      ["fast_relay", "Fast Relay (Zero-LLM)"],
      ["rotate", "Auto Rotate"],
    ], settings.CADENCE_FIT_METHOD || "auto_routine"), curationMethodInfoBtn("fit"))),
    lab("Sonic Bridges:", settingSelect("CADENCE_FIT_BRIDGE_MODE", [["off", "Off"], ["subtle", "Subtle (Max 2)"], ["balanced", "Balanced (Max 3)"], ["expressive", "Expressive (Max 6)"], ["acoustic_flow", "Flow Reorder + Bridge"]], settings.CADENCE_FIT_BRIDGE_MODE || "subtle")),
    lab("Bridge Method:", settingSelect("CADENCE_FIT_BRIDGE_METHOD", [["similar", "Automatic (Default)"], ["plex_sonic", "Plex Sonic Analysis"], ["audiomuse_path", "AudioMuse Song Path"], ["both", "Plex + AudioMuse (Compare)"]], settings.CADENCE_FIT_BRIDGE_METHOD || settings.SONIC_BRIDGE_METHOD || "similar")),
    lab("Cohesion:", settingSelect("CURATION_COHESION", [["loose", "Loose"], ["balanced", "Balanced (Default)"], ["tight", "Tight"]], settings.CURATION_COHESION || "balanced")),
    lab("Sonic Map", settingSwitch("CURATION_SONIC_MAP", bool(settings.CURATION_SONIC_MAP, true))),
    h("p", { class: "muted small", style: "margin:8px 0 0" }, "Changes save immediately and apply on the Mac too. Curator Model steers Fit workout soundtrack selections. Sonic Bridges sets how many bridge tracks are added; Bridge Method sets which source picks them; Cohesion sets how closely neighbouring songs sound alike.")
  );

  if (genreRes && genreRes.success) {
    bodyEl.append(h("div", { class: "fit-divider" }), genreSteeringBlock(genreRes));
  }

  const detailsEl = h("details", { class: "fit-settings-details" }, summaryEl, bodyEl);

  const headerCard = h("div", { class: "card" },
    h("div", { class: "row between" },
      h("div", { class: "section-header", style: "margin:0" }, h("span", { class: "icon" }, "❚❚"), "CONTINUUM FIT — WORKOUT & RECOVERY SYNC"),
      h("span", { class: "chip sm ok" }, "● Hevy API Connected")),
    h("div", { class: "row between", style: "margin-top:12px" },
      h("div", {}, h("b", {}, "Routine Cache & Dynamic Duration Scaling"),
        h("p", { class: "muted small", style: "margin:2px 0 0" }, `Last Hevy sync: ${when} · ${routines.length} routines (${src})`)),
      syncBtn),
    progressWrap,
    detailsEl
  );

  return h("div", {}, headerCard, routinesCard(routinesRes, strip, settings.CADENCE_FIT_BRIDGE_MODE, pad, fitModel));
}
