import { h, actionBtn, toast, route } from "../../ui/dom.js";
import { runJobStreaming, curationProgressStrip } from "../../ui/progress.js";
import { curationMethodInfoBtn } from "../../ui/settings_ctl.js";
import { buildLocationButtons, locationSubtitle } from "../../ui/location_ctl.js";
import {
  settingCard, settingStatusChip, settingGrid, settingGridRow,
  settingSwitchControl, settingSelectControl, settingSegmented,
  settingTimeControl, settingTextControl, modelSelectControl,
} from "../../ui/settings_kit.js";

const FIT_METHODS = [
  ["auto_routine", "Auto Routine (Default)"],
  ["plateau", "Plateau (Steady Zone)"],
  ["interval_wave", "Interval Wave (HIIT)"],
  ["pyramid_ramp", "Pyramid Ramp"],
  ["deload_flow", "Deload Flow (Recovery)"],
  ["fast_relay", "Fast Relay (Zero-LLM)"],
  ["rotate", "Auto Rotate"],
];

const WORKOUT_TIMES = [
  ["flexible", "Flexible / Varies"],
  ["morning", "Morning"],
  ["midday", "Midday"],
  ["evening", "Evening"],
  ["night", "Late Night"],
];

const ENERGY_VIBES = [
  ["relaxed", "Relaxed"],
  ["balanced", "Balanced"],
  ["high_drive", "High Drive"],
];

function buildFitTargetOptions(st, current) {
  const active = [
    st.enable_plex !== false ? ["plex", "Plex"] : null,
    st.enable_navidrome ? ["navidrome", "Navidrome"] : null,
    st.enable_jellyfin ? ["jellyfin", "Jellyfin"] : null,
  ].filter(Boolean);
  const opts = [["global", "Use Global Targets (Default)"]];
  for (const [id, label] of active) opts.push([id, `${label} Only`]);
  if (active.length > 1) opts.push(["all", "All Enabled Servers"]);
  const cur = String(current || "global").toLowerCase();
  if (cur && !opts.some(([v]) => v === cur)) {
    const known = { plex: "Plex", navidrome: "Navidrome", jellyfin: "Jellyfin" };
    opts.push([cur, known[cur] ? `${known[cur]} (Disabled)` : cur]);
  }
  return opts;
}

function sensorRow(name, configured, statusText, freshness, syncAction = null, strip = null) {
  const syncBtn = syncAction && configured ? actionBtn("Sync", "btn sm", async () => {
    toast(`Syncing ${name}…`);
    const r = await runJobStreaming(syncAction, {}, strip);
    toast(r.success ? `${name} synced` : (r.error || "Sync failed"));
    route(true);
  }) : null;

  return h("div", { class: "list-row" },
    h("div", { class: "info" },
      h("div", { class: "row", style: "gap:8px" },
        h("span", { style: "font-weight:600;font-size:0.88rem" }, name),
        h("span", { class: `chip sm ${configured ? "ok" : ""}` }, statusText)
      ),
      freshness ? h("div", { class: "sc-help" }, freshness) : null
    ),
    syncBtn ? h("div", { class: "actions" }, syncBtn) : null
  );
}

export function renderFitnessSettings({ st, cfg, catalog }) {
  const pds = st.provider_data_summaries || {};
  const eqBridge = st.equilibrium_bridge || {};
  const progressWrap = h("div", { class: "progress-slot" });
  const strip = curationProgressStrip(progressWrap);

  const sensorsCard = settingCard({
    icon: "heart",
    accent: "#ff453a",
    title: "Wearables, Training & Equilibrium Bridge",
    subtitle: "Live biometric and workout integrations feeding Flow and Fit.",
    actions: settingStatusChip(false),
    children: [
      sensorRow("Hevy Strength Tracker", st.hevy_configured, st.hevy_configured ? "Connected" : "Unconfigured", pds.hevy?.freshness, "hevy_sync", strip),
      sensorRow("WHOOP 4.0 Strap", st.whoop_configured, st.whoop_configured ? "Connected" : "Unconfigured", pds.whoop?.freshness, "whoop_sync", strip),
      sensorRow("Oura Ring", st.oura_configured, st.oura_configured ? "Connected" : "Unconfigured", pds.oura?.freshness, "oura_sync", strip),
      sensorRow(
        "Equilibrium Bridge",
        Boolean(st.equilibrium_available || eqBridge.enabled),
        st.equilibrium_available ? `Active (${eqBridge.source_mode || "auto"})` : "Idle",
        eqBridge.last_sync_summary || "Reads local/iCloud readiness snapshots or Equilibrium LAN Bridge (_equilibrium._tcp.local.)."
      ),
    ],
  });

  const profileCard = settingCard({
    icon: "settings-fitness",
    accent: "#38bdf8",
    title: "Athlete Profile & Circadian Baselines",
    subtitle: "Personalize circadian phase boundaries and your fallback energy profile when sensors are idle.",
    actions: settingStatusChip(true),
    children: [
      settingGrid(
        settingGridRow("Athlete Name:", settingTextControl("ATHLETE_NAME", cfg.ATHLETE_NAME, cfg, { placeholder: "Optional display name" })),
        settingGridRow("Home Location:", h("div", { class: "sc-control-line", style: "flex-wrap:wrap" },
          settingTextControl("USER_LOCATION", cfg.USER_LOCATION, cfg, { placeholder: "City or ZIP (Home fallback)" }),
          buildLocationButtons(st.weather, { compact: false }),
          st.weather?.device_location_active ? h("span", { class: "chip sm ok" }, `Travel: ${locationSubtitle(st.weather)}`) : null
        ), "Home fallback for Living Context weather. 'Use My Location' sets a 24-hour travel override from this device."),
        settingGridRow("Wake / Bedtime:", h("div", { class: "sc-control-line" },
          h("span", { class: "muted small" }, "Wake"),
          settingTimeControl("BASELINE_WAKE_TIME", cfg.BASELINE_WAKE_TIME, cfg),
          h("span", { class: "muted small" }, "Bed"),
          settingTimeControl("BASELINE_BEDTIME", cfg.BASELINE_BEDTIME, cfg)
        ), "Anchors Morning, Afternoon, and Evening circadian transitions."),
        settingGridRow("Typical Workout Time:", settingSelectControl("BASELINE_WORKOUT_TIME", WORKOUT_TIMES, cfg.BASELINE_WORKOUT_TIME, cfg)),
        settingGridRow("Energy Baseline:", settingSegmented("BASELINE_ENERGY_VIBE", ENERGY_VIBES, cfg.BASELINE_ENERGY_VIBE, cfg), "Default workout drive when wearable readiness data is unavailable.")
      ),
    ],
  });

  const targetOpts = buildFitTargetOptions(st, cfg.CADENCE_FIT_PUSH_TARGETS);
  const fitCard = settingCard({
    icon: "dumbbell",
    accent: "#ff9f0a",
    title: "Fit Workout Curation",
    subtitle: "Tune routine-matched workout playlists, rest padding, and workout AI curator.",
    actions: settingStatusChip(true),
    children: [
      settingGrid(
        settingGridRow("Auto-Curate Routines:", settingSwitchControl("HEVY_AUTO_CURATE_PLAYLISTS", cfg.HEVY_AUTO_CURATE_PLAYLISTS, cfg), "Automatically refresh routine playlists when your Hevy workouts change."),
        settingGridRow("Duration Padding (%):", settingTextControl("HEVY_DURATION_PADDING_PCT", cfg.HEVY_DURATION_PADDING_PCT, cfg, { type: "number", min: 0, max: 100 }), "Extra buffer (0–100%) added to estimated workout duration for warm-up and rest."),
        settingGridRow("Max Routine Playlists:", settingTextControl("HEVY_ROUTINE_PLAYLISTS_LIMIT", cfg.HEVY_ROUTINE_PLAYLISTS_LIMIT, cfg, { type: "number", min: 1, max: 20 }), "Maximum synced Hevy routine playlists maintained automatically (1–20)."),
        settingGridRow("Fit Method:", h("div", { class: "sc-control-line" }, settingSelectControl("CADENCE_FIT_METHOD", FIT_METHODS, cfg.CADENCE_FIT_METHOD, cfg), curationMethodInfoBtn("fit")), "Controls tempo curve and pacing across your workout sets."),
        settingGridRow("Push Target:", settingSelectControl("CADENCE_FIT_PUSH_TARGETS", targetOpts, cfg.CADENCE_FIT_PUSH_TARGETS || "global", cfg), "Override which enabled music server(s) receive Fit workout playlists."),
        settingGridRow("Fit Model:", modelSelectControl("CADENCE_FIT_MODEL", catalog, cfg.CADENCE_FIT_MODEL, cfg, { includeDefault: true, includeLocal: true }), "AI curator used for workout mixes (or Fast Relay / Smart Local).")
      ),
    ],
  });

  return [progressWrap, sensorsCard, profileCard, fitCard];
}
