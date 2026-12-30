import { settingSelect, settingSwitch, curationMethodInfoBtn } from "../ui/settings_ctl.js";
import { h, $, api, actionBtn, toast, route, optionsEl, fmtTs } from "../ui/dom.js";
import { runJobStreaming, watchJob, curationProgressStrip } from "../ui/progress.js";
import { runningJob } from "../ui/jobs_indicator.js";
import { appIcon } from "../ui/icons.js";
import { gateEditBtn } from "../ui/permissions.js";
import { parseServerBadges } from "../ui/playlist_detail.js";
import { rateRowControls, learnedMethodRatingsCard } from "./pulse_ratings.js";
import { buildLocationButtons, locationSubtitle } from "../ui/location_ctl.js";

function weatherCard(weather) {
  const locBtns = buildLocationButtons(weather, { compact: true });
  if (!weather || typeof weather !== "object" || (weather.temp_f == null && weather.temperature == null && !weather.condition)) {
    return h("div", { class: "context-matrix-card" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        appIcon("weather"),
        h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Local Weather")
      ),
      h("div", { style: "font-weight:600;font-size:0.92rem;margin:4px 0" }, "No Weather Data"),
      h("span", { class: "muted small" }, "Weather context idle"),
      h("div", { style: "margin-top:auto;padding-top:6px" }, locBtns)
    );
  }
  const temp = weather.temp_f ?? weather.temperature;
  const tempStr = temp != null ? `${Math.round(temp)}°F ` : "";
  const cond = weather.condition || weather.summary || "";
  const season = weather.season ? ` • ${weather.season}` : "";
  const age = weather.fetched_at ? Math.max(1, Math.round((Date.now() / 1000 - weather.fetched_at) / 60)) : null;

  return h("div", { class: "context-matrix-card" },
    h("div", { class: "row", style: "gap:6px;align-items:center" },
      appIcon("weather"),
      h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Local Weather")
    ),
    h("div", { style: "font-weight:700;font-size:0.92rem;margin:4px 0" }, `${tempStr}${cond}${season}`),
    h("span", { class: "muted small" }, locationSubtitle(weather)),
    h("div", { class: "row between", style: "gap:6px;align-items:center;margin-top:auto;padding-top:6px;flex-wrap:wrap" },
      age != null ? h("span", { class: "muted small", style: "opacity:0.75" }, `Updated ${age}m ago`) : h("span"),
      locBtns
    )
  );
}

function biometricsCard(readiness, eq) {
  const bio = eq || readiness;
  if (!bio || typeof bio !== "object" || (bio.readiness_score == null && bio.score == null && !bio.readiness && !bio.summary)) {
    return h("div", { class: "context-matrix-card" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        appIcon("heart"),
        h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Biometrics & Sleep")
      ),
      h("div", { style: "font-weight:600;font-size:0.92rem;margin:4px 0" }, "Sensors Idle"),
      h("span", { class: "muted small" }, "Dynamic time-of-day tuning")
    );
  }
  const score = bio.readiness_score ?? bio.score;
  const stateStr = bio.readiness ? String(bio.readiness).toUpperCase() : (score != null ? (score >= 80 ? "OPTIMAL" : score >= 60 ? "NORMAL" : "RECOVERY") : "ACTIVE");
  const sleepStr = bio.sleep_hours ? ` • Sleep ${bio.sleep_hours}h` : "";
  const basis = bio.basis || bio.summary || (score != null ? `Readiness ${score}/100${sleepStr}` : "Biometrics connected");
  const mtime = bio.source_mtime_epoch;
  const age = mtime ? Math.max(1, Math.round((Date.now() / 1000 - mtime) / 60)) : null;

  return h("div", { class: "context-matrix-card" },
    h("div", { class: "row", style: "gap:6px;align-items:center" },
      appIcon("heart"),
      h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Biometrics & Sleep")
    ),
    h("div", { style: "font-weight:700;font-size:0.92rem;margin:4px 0;color:var(--accent)" }, `${stateStr} Readiness`),
    h("span", { class: "muted small" }, basis),
    h("span", { class: "muted small", style: "opacity:0.75;margin-top:auto" }, age != null ? `Updated ${age}m ago` : "Synchronized")
  );
}

function workoutCard(wa) {
  if (!wa || typeof wa !== "object" || (!wa.title && !wa.routine_title && !wa.routine_name)) {
    return h("div", { class: "context-matrix-card" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        appIcon("dumbbell"),
        h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Workout Alignment")
      ),
      h("div", { style: "font-weight:600;font-size:0.92rem;margin:4px 0" }, "Rest / Flexible"),
      h("span", { class: "muted small" }, "Dynamic recovery pacing")
    );
  }
  const title = wa.title || "Workout Session";
  const subtitle = wa.routine_title || wa.subtitle || wa.routine_name || "Strength Routine";
  const daysAgo = wa.days_since_trained;
  const daysLabel = daysAgo === 0 ? "Today" : (daysAgo != null ? `${daysAgo}d ago` : "Recent");

  return h("div", { class: "context-matrix-card" },
    h("div", { class: "row", style: "gap:6px;align-items:center" },
      appIcon("dumbbell"),
      h("span", { class: "muted small", style: "font-weight:600;text-transform:uppercase" }, "Workout Alignment")
    ),
    h("div", { style: "font-weight:700;font-size:0.92rem;margin:4px 0" }, title),
    h("span", { class: "muted small", style: "overflow:hidden;text-overflow:ellipsis;white-space:nowrap" }, subtitle),
    h("span", { class: "muted small", style: "opacity:0.75;margin-top:auto" }, `Session: ${daysLabel}`)
  );
}

function resolveShiftStates(schedule, completed, activePhase) {
  const slots = (schedule && schedule.length) ? schedule : [
    { phase: "morning", time: "08:00", enabled: true },
    { phase: "afternoon", time: "13:30", enabled: true },
    { phase: "evening", time: "19:30", enabled: true }
  ];
  const enabled = slots.filter((s) => s.enabled);
  const doneSet = new Set(completed || []);
  const activeIdx = enabled.findIndex((s) => s.phase === activePhase);
  let nextFound = false;

  return enabled.map((slot, idx) => {
    let state = "upcoming";
    if (doneSet.has(slot.phase)) {
      state = "done";
    } else if (activeIdx >= 0 && idx < activeIdx) {
      state = "skipped";
    } else if (!nextFound) {
      nextFound = true;
      state = "next";
    }
    return { slot, state };
  });
}

export async function renderPulseView() {
  const [stRes, histRes, cfgRes] = await Promise.all([
    api("status"),
    api("pulse_history"),
    api("app_settings").catch(() => ({}))
  ]);
  const cfg = (cfgRes && cfgRes.settings) || {};

  const st = stRes.status || stRes || {};
  const pulseStatus = st.daily_pulse_status || {};
  const weather = st.weather || pulseStatus.weather;
  const readiness = st.readiness;
  const eqReadiness = st.equilibrium_readiness;
  const workout = st.workout_alignment;

  // 0. Popover-style Quick Summary Bar

  // 1. Living Context Matrix Card
  const contextCard = h("div", { class: "card" },
    h("div", { class: "row between", style: "align-items:center;margin-bottom:12px" },
      h("div", { class: "row", style: "gap:8px;align-items:center" },
        appIcon("weather"),
        h("h2", { style: "margin:0;font-size:0.88rem;letter-spacing:0.04em;text-transform:uppercase;color:var(--muted)" }, "REAL-TIME LIVING CONTEXT MATRIX")
      ),
      h("div", { class: "row", style: "gap:10px;align-items:center" },
        actionBtn("Refresh Context", "sm", async () => {
          route(true);
        })
      )
    ),
    h("div", { class: "context-row" },
      weatherCard(weather),
      biometricsCard(readiness, eqReadiness),
      workoutCard(workout)
    )
  );

  // 2. Circadian Schedule Evolution Card (uses backend schedule directly)
  const activePhase = pulseStatus.active_circadian_phase || "morning";
  const completedList = pulseStatus.phases_completed || [];
  const schedSlots = pulseStatus.circadian_schedule || [];
  const shiftRows = resolveShiftStates(schedSlots, completedList, activePhase);
  const nextSlot = shiftRows.find((r) => r.state === "next")?.slot;

  const shiftPills = shiftRows.map(({ slot, state }) => {
    let cls = "chip sm";
    let prefix = "";
    if (state === "done") {
      cls += " ok";
      prefix = "✓ ";
    } else if (state === "next") {
      cls += " accent";
    } else if (state === "skipped") {
      cls += " muted";
      prefix = "⊘ ";
    } else {
      cls += " muted";
    }
    const name = slot.phase === "morning" ? "Morning Ignition" : (slot.phase === "afternoon" ? "Afternoon Shift" : "Evening Shift");
    return h("span", { class: cls }, `${prefix}${name} (${slot.time})`);
  });

  const skipBtn = nextSlot ? gateEditBtn(actionBtn(`Skip ${nextSlot.phase}`, "sm", async () => {
    if (!confirm(`Skip the upcoming ${nextSlot.phase} shift?`)) return;
    const r = await api("skip_next_shift", { shift: nextSlot.phase });
    toast(r.success ? `Skipped ${r.skipped || nextSlot.phase}` : (r.error || "Failed"));
    route(true);
  })) : null;

  const bridgeSel = settingSelect("DAILY_PULSE_BRIDGE_MODE", [
    ["off", "Off"],
    ["subtle", "Subtle (Max 2)"],
    ["balanced", "Balanced (Max 3)"],
    ["expressive", "Expressive (Max 6)"],
    ["acoustic_flow", "Flow Reorder + Bridge"]
  ], cfg.DAILY_PULSE_BRIDGE_MODE || pulseStatus.bridge_mode || "balanced");

  const methodVal = cfg.DAILY_PULSE_BRIDGE_METHOD || cfg.SONIC_BRIDGE_METHOD || "similar";
  const settingRow = (label, control) => h("div", { class: "fit-set" },
    h("span", { class: "muted small", style: "font-weight:600" }, label), control);
  const mapOn = settingSwitch("CURATION_SONIC_MAP", cfg.CURATION_SONIC_MAP !== false && cfg.CURATION_SONIC_MAP !== "false");
  const bridgeSettings = h("div", { style: "margin:4px 0 8px" },
    settingRow("Daily Method:", h("div", { class: "fit-set-inline" }, settingSelect("DAILY_PULSE_METHOD", [
      ["context_archetype", "Context Archetype (Default)"],
      ["circadian_mirror", "Circadian Mirror (My History)"],
      ["picks_hybrid", "Picks Hybrid (Taste + Biometrics)"],
      ["sonic_drift", "Sonic Drift (Seamless Pool)"],
      ["bass_showcase", "Bass Showcase (Low-End Dynamics)"],
      ["rotate", "Daily Rotate"],
    ], cfg.DAILY_PULSE_METHOD || "context_archetype"), curationMethodInfoBtn("daily"))),
    settingRow("Bridge Method:", settingSelect("DAILY_PULSE_BRIDGE_METHOD", [["similar", "Automatic (Default)"], ["plex_sonic", "Plex Sonic Analysis"], ["audiomuse_path", "AudioMuse Song Path"], ["both", "Plex + AudioMuse (Compare)"]], methodVal)),
    settingRow("Cohesion:", settingSelect("CURATION_COHESION", [["loose", "Loose"], ["balanced", "Balanced (Default)"], ["tight", "Tight"]], cfg.CURATION_COHESION || "balanced")),
    settingRow("Sonic Map", mapOn),
    h("p", { class: "muted small", style: "margin:8px 0 0" }, "Sonic Bridges sets how many bridge tracks are added to smooth wide gaps. Bridge Method sets which source picks them. Cohesion sets how closely neighbouring songs sound alike (Loose gives more surprise). Sonic Map builds playlists from groups of tracks that really sound alike. Changes save immediately."));

  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:14px" });
  const strip = curationProgressStrip(progressWrap);
  runningJob("daily_pulse").then(async (job) => {
    if (!job) return;
    strip.start();
    try {
      const res = await watchJob(job.id, strip);
      if (res.success && location.hash.startsWith("#pulse")) {
        toast("Flow finished!");
        route(true);
      }
    } finally {
      strip.stop();
    }
  });

  const runPulse = async (stageOnly) => {
    const validProviders = new Set(["gemini", "openai", "anthropic", "local", "smart_local"]);
    const activeProv = st.ai_provider && validProviders.has(st.ai_provider) ? st.ai_provider : undefined;

    const params = {
      duration: pulseStatus.duration_minutes || 60,
      mode: pulseStatus.curation_mode || "balanced",
      stage_only: stageOnly,
    };
    if (activeProv) {
      params.provider = activeProv;
    }

    try {
      const res = await runJobStreaming("daily_pulse", params, strip);
      if (res.success) {
        toast(stageOnly ? "Staged Flow!" : "Pushed Flow!");
        route(true);
      } else {
        toast(res.error || "Curation failed");
      }
    } catch (e) {
      toast(String(e));
    } finally {
      strip.stop();
    }
  };

  const hasStaged = Boolean(st.has_pending_playlist);
  const publishStagedBtn = hasStaged ? actionBtn("Publish Staged Mix", "primary", async () => {
    toast("Publishing staged playlist…");
    try {
      const res = await runJobStreaming("push", { target: "plex" }, strip);
      if (res.success) {
        toast("Pushed Flow successfully!");
        route(true);
      } else {
        toast(res.error || "Publish failed");
      }
    } finally {
      strip.stop();
    }
  }) : null;

  const lcModel = (pulseStatus.lifecycle_model || cfg.CADENCE_LIFECYCLE_MODEL || "evergreen").toLowerCase();
  const shiftPhase = { pre_morning: "Morning", morning: "Morning", afternoon: "Afternoon", evening: "Evening", night: "Evening" }[activePhase] || "Morning";
  const targetTitle = lcModel === "rolling"
    ? `[Continuum] - Daily • ${["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][new Date().getDay()]}`
    : (lcModel === "evergreen_shifts" ? `[Continuum] - Flow · ${shiftPhase}` : "[Continuum] - Flow");
  const autoDesc = lcModel === "rolling"
    ? "Creates one daily soundtrack per weekday with offline catch-up."
    : (lcModel === "evergreen_shifts"
      ? "Maintains Morning, Afternoon, and Evening Continuous playlists in-place with offline catch-up."
      : "Evolves continuous soundtrack in-place throughout the day with offline catch-up.");
  const stageBtn = actionBtn(`Stage ${targetTitle}`, "sm", () => runPulse(true));
  const pushBtn = actionBtn("Generate & Push Now", hasStaged ? "sm" : "primary", () => runPulse(false));

  const circadianEvolutionCard = h("div", { class: "card" },
    h("div", { class: "row between", style: "align-items:flex-start;gap:12px;flex-wrap:wrap" },
      h("div", {},
        h("div", { class: "row", style: "gap:8px;align-items:center" },
          appIcon("clock"),
          h("h2", { style: "margin:0;font-size:0.88rem;letter-spacing:0.04em;text-transform:uppercase;color:var(--muted)" }, "CIRCADIAN RHYTHM & CONTINUOUS EVOLUTION")
        ),
        h("p", { class: "muted small", style: "margin:4px 0 0" }, "Continuum evaluates your local clock, wake time, and morning biometrics to dynamically scale tempo, harmonic brightness, and loudness curves.")
      ),
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-shrink:0;flex-wrap:wrap" },
        h("span", { class: "chip sm ok" }, `Active: ${activePhase.replace(/_/g, " ")}`),
        skipBtn
      )
    ),
    h("div", { class: "row between", style: "align-items:center;gap:12px;flex-wrap:wrap;margin:14px 0" },
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" },
        ...shiftPills
      ),
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-shrink:0" },
        h("span", { class: "muted small", style: "font-weight:600" }, "Sonic Bridges:"),
        h("div", { style: "width:180px" }, bridgeSel)
      )
    ),
    bridgeSettings,
    h("div", { style: "height:1px;background:var(--line);margin:12px 0" }),
    h("div", { class: "row between", style: "align-items:center;flex-wrap:wrap;gap:12px" },
      h("div", {},
        h("div", { style: "font-weight:600;font-size:0.9rem" }, "Flow Automation"),
        h("p", { class: "muted small", style: "margin:2px 0 0" }, autoDesc)
      ),
      h("div", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" },
        publishStagedBtn,
        hasStaged ? h("a", { class: "btn sm", href: "#staged" }, "Review Staged ↗") : null,
        stageBtn,
        pushBtn
      )
    ),
    progressWrap
  );

  // 3. Rolling History Card
  const historyList = histRes.daily_pulse_history || pulseStatus.history || [];
  const activeSrvDests = [
    ...(st.enable_plex && st.plex_configured && st.push_to_plex !== false ? ["plex"] : []),
    ...(st.enable_navidrome && st.navidrome_configured && st.push_to_navidrome ? ["navidrome"] : []),
    ...(st.enable_jellyfin && st.jellyfin_configured && st.push_to_jellyfin ? ["jellyfin"] : []),
  ];
  const historyRows = historyList.length ? historyList.slice(0, 10).map((e, idx) => {
    const durMin = e.duration_ms ? Math.round(e.duration_ms / 60000) : (e.duration_minutes ? Math.round(e.duration_minutes) : 0);
    const tsStr = e.timestamp ? fmtTs(e.timestamp) : "--:--";
    const dests = (Array.isArray(e.destinations) && e.destinations.length) ? e.destinations
      : (Array.isArray(e.servers) && e.servers.length) ? e.servers
      : [
          ...(e.plex_playlist_id ? ["plex"] : []),
          ...(e.navidrome_playlist_id ? ["navidrome"] : []),
          ...(e.jellyfin_playlist_id ? ["jellyfin"] : []),
        ];
    const badges = parseServerBadges({ ...e, destinations: dests.length ? dests : activeSrvDests });
    const rowCls = idx >= 6 ? "list-row pulse-history-row deferred-row" : "list-row pulse-history-row";

    return h("div", { class: rowCls },
      h("div", { class: "pulse-history-main" },
        h("span", { class: "muted small pulse-history-ts" }, tsStr),
        h("span", { class: "chip sm accent" }, e.archetype || "Flow"),
        ...badges,
        h("span", { class: "t pulse-history-title", title: e.title || "[Continuum] - Flow" }, e.title || "[Continuum] - Flow")
      ),
      h("div", { class: "pulse-history-meta" },
        h("span", { class: "muted small", style: "white-space:nowrap" },
          `${e.track_count || 0} tracks${durMin > 0 ? ` · ~${durMin}m` : ""}`
        ),
        rateRowControls(e)
      )
    );
  }) : [h("p", { class: "muted" }, "No daily history recorded yet.")];

  const historyCard = h("div", { class: "card" },
    h("div", { class: "row between", style: "align-items:center;margin-bottom:12px" },
      h("div", { class: "row", style: "gap:8px;align-items:center" },
        appIcon("clock"),
        h("h2", { style: "margin:0;font-size:0.88rem;letter-spacing:0.04em;text-transform:uppercase;color:var(--muted)" }, "HISTORICAL CONTINUUM FLOW FEED")
      ),
      h("div", { class: "row", style: "gap:8px;align-items:center" },
        h("span", { class: "muted small" }, `Showing ${Math.min(10, historyList.length)} of ${historyList.length}`),
        gateEditBtn(actionBtn("Clear", "sm danger", async () => {
          if (!confirm("Clear daily pulse history?")) return;
          await api("clear_daily_pulse_history", {});
          toast("Daily pulse history cleared");
          route(true);
        }))
      )
    ),
    ...historyRows
  );

  const ratingsCard = learnedMethodRatingsCard(pulseStatus.ratings_summary);

  return h("div", {}, contextCard, circadianEvolutionCard, ratingsCard, historyCard);
}
