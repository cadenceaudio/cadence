import { h, api, actionBtn, toast, route } from "../../ui/dom.js";
import { appIcon } from "../../ui/icons.js";
import { canEdit, READ_ONLY_HINT } from "../../ui/permissions.js";
import { curationMethodInfoBtn } from "../../ui/settings_ctl.js";
import {
  settingCard, settingStatusChip, settingGrid, settingGridRow,
  checkboxRow, settingSwitchControl, settingSelectControl, settingSegmented,
  durationSliderControl, settingTimeControl, settingTextControl,
  modelSelectControl, chipListInput, saveSetting,
} from "../../ui/settings_kit.js";

const MODE_CAPTIONS = {
  balanced: "25% Fav · 35% Mid · 40% Gems/New",
  strict: "60% Fav · 30% Mid · 10% Gems (Crowd Pleasers)",
  deep_cuts: "10% Fav · 30% Mid · 60% Gems/New",
  adventurous: "15% Fav · 30% Mid · 55% Discovery",
  chronological: "Ordered from earliest release year to newest",
  bpm_climb: "Gradual tempo progression from warm-up to peak",
};

const DAILY_METHODS = [
  ["context_archetype", "Context Archetype (Default)"],
  ["circadian_mirror", "Circadian Mirror (My History)"],
  ["picks_hybrid", "Picks Hybrid (Taste + Biometrics)"],
  ["sonic_drift", "Sonic Drift (Seamless Pool)"],
  ["bass_showcase", "Bass Showcase (Low-End Dynamics)"],
  ["rotate", "Daily Rotate"],
];

const LIFECYCLES = [
  ["evergreen", "Single Evergreen ([Continuum] - Flow)"],
  ["evergreen_shifts", "Evergreen by Shift (· Morning / · Afternoon / · Evening)"],
  ["rolling", "Rolling Daily ([Continuum] - Daily)"],
];

const CAP_POLICIES = [
  ["dynamic", "Dynamic (Balanced per duration)"],
  ["strict", "Strict (Max 2 per artist)"],
  ["relaxed", "Relaxed (Max 4 per artist)"],
  ["unrestricted", "Unrestricted"],
];

function shiftCard(label, iconName, accent, toggleKey, timeKey, cfg) {
  return h("div", { class: "sc-shift-box" },
    h("div", { class: "sc-shift-head" },
      h("span", { class: "sc-shift-name" },
        h("span", { style: `color:${accent};display:inline-flex` }, appIcon(iconName)),
        label
      ),
      settingSwitchControl(toggleKey, cfg[toggleKey], cfg)
    ),
    settingTimeControl(timeKey, cfg[timeKey], cfg)
  );
}

export function renderCadenceSettings({ cfg, catalog }) {
  const modeVal = cfg.DAILY_PULSE_CURATION_MODE || "balanced";
  const segModes = [["balanced", "Balanced"], ["strict", "Crowd Pleasers"], ["deep_cuts", "Deep Cuts"]];
  const isExtraMode = !segModes.some(([v]) => v === modeVal);

  const methodHint = h("div", { class: "sc-help" },
    "Picks what inspires your daily mixes: Context Archetype (sleep/recovery, weather, workouts), Circadian Mirror (what you play at this hour), Picks Hybrid (today's top Continuum Pick + biometrics), or Sonic Drift."
  );

  const skipShiftBtn = actionBtn("Skip Next Shift", "sm", async () => {
    const r = await api("skip_next_shift", {});
    toast(r.success ? "Next scheduled shift marked skipped" : (r.error || "Failed"));
    route(true);
  });
  if (!canEdit()) { skipShiftBtn.disabled = true; skipShiftBtn.title = READ_ONLY_HINT; }

  const scheduleCard = settingCard({
    icon: "settings-cadence",
    accent: "#ff9f0a",
    title: "Flow Auto-Soundtrack & Circadian Schedule",
    subtitle: "Curates an evergreen [Continuum] soundtrack that evolves throughout the day with catch-up.",
    actions: settingStatusChip(true),
    helpTitle: "Flow Schedule",
    helpBody: () => h("div", { class: "sc-help-topic" },
      h("h3", {}, "How Circadian Shifts Work"),
      h("p", {}, "Continuum schedules up to three shifts (Morning, Afternoon, Evening). When a shift fires—or catches up within the catch-up window—it updates your [Continuum] playlist using your configured method, biometrics, and weather context.")
    ),
    children: [
      h("div", { class: "sc-check-stack" },
        checkboxRow(
          "Enable Automated Flow Curation & Push (Morning Shift)",
          "Automatically curates and pushes your daily [Continuum] soundtrack at your scheduled Morning time, catching up if offline.",
          cfg.ENABLE_DAILY_PULSE,
          (v) => saveSetting("ENABLE_DAILY_PULSE", v, cfg)
        ),
        checkboxRow(
          "Circadian Shifts (Morning → Afternoon → Evening)",
          "Enable or adjust individual shifts below. Disabled shifts are skipped while keeping your morning baseline.",
          Boolean(cfg.ENABLE_PULSE_AFTERNOON || cfg.ENABLE_PULSE_EVENING),
          async (v) => {
            await saveSetting("ENABLE_PULSE_AFTERNOON", v, cfg);
            await saveSetting("ENABLE_PULSE_EVENING", v, cfg);
            route(true);
          }
        )
      ),
      h("div", { class: "sc-shift-grid" },
        shiftCard("Morning", "sunrise", "#ff9f0a", "ENABLE_DAILY_PULSE", "DAILY_PULSE_TIME", cfg),
        shiftCard("Afternoon", "sun", "#ffd60a", "ENABLE_PULSE_AFTERNOON", "PULSE_AFTERNOON_TIME", cfg),
        shiftCard("Evening", "moon", "#64d2ff", "ENABLE_PULSE_EVENING", "PULSE_EVENING_TIME", cfg)
      ),
      settingGrid(
        settingGridRow("Target Duration:", durationSliderControl("DAILY_PULSE_DURATION", cfg.DAILY_PULSE_DURATION, cfg)),
        settingGridRow(
          "Auto-Curator Model:",
          modelSelectControl("DAILY_PULSE_MODEL", catalog, cfg.DAILY_PULSE_MODEL, cfg, { includeDefault: true }),
          "Model used for scheduled auto-curation (always single-model). gemini-3.5-flash is recommended for long mixes."
        ),
        settingGridRow(
          "Curation Mode:",
          isExtraMode
            ? settingSelectControl("DAILY_PULSE_CURATION_MODE", [
                ...segModes,
                ["adventurous", "Adventurous"],
                ["chronological", "Chronological"],
                ["bpm_climb", "BPM Climb"],
              ], modeVal, cfg)
            : settingSegmented("DAILY_PULSE_CURATION_MODE", segModes, modeVal, cfg, {
                captionFn: (v) => MODE_CAPTIONS[v] || "",
              }),
          isExtraMode ? (MODE_CAPTIONS[modeVal] || "") : ""
        ),
        settingGridRow(
          "Daily Method:",
          h("div", { class: "sc-control-line" },
            settingSelectControl("DAILY_PULSE_METHOD", DAILY_METHODS, cfg.DAILY_PULSE_METHOD, cfg),
            curationMethodInfoBtn("daily")
          ),
          methodHint
        ),
        settingGridRow(
          "Playlist Lifecycle:",
          settingSelectControl("CADENCE_LIFECYCLE_MODEL", LIFECYCLES, cfg.CADENCE_LIFECYCLE_MODEL, cfg, {
            title: "Choose whether shifts overwrite one evergreen playlist, separate shift playlists, or a daily archive",
          }),
          "Evergreen updates one living playlist; Evergreen by Shift keeps separate Morning, Afternoon, and Evening mixes."
        ),
        settingGridRow(
          "Catch-up Window (min):",
          settingTextControl("DAILY_PULSE_WINDOW", cfg.DAILY_PULSE_WINDOW, cfg, { type: "number", min: 1, max: 30 }),
          "Grace window (1–30 minutes) around each shift start time for missed-run catch-up."
        ),
        settingGridRow(
          "Shift Override:",
          skipShiftBtn,
          "Skip the very next scheduled shift without turning off automation."
        )
      ),
    ],
  });

  const contextCard = settingCard({
    icon: "weather",
    accent: "#38bdf8",
    title: "Living Context & Biometric Adaptation",
    subtitle: "Weather, seasonal cues, sleep/recovery baselines, and stress-aware pacing.",
    children: [
      settingGrid(
        settingGridRow(
          "Living Context:",
          settingSwitchControl("ENABLE_LIVING_PULSE", cfg.ENABLE_LIVING_PULSE, cfg),
          "Adapts playlist mood and energy to local weather, season, and time of day."
        ),
        settingGridRow(
          "Use Biometrics:",
          settingSwitchControl("ENABLE_DAILY_PULSE_BIOMETRICS", cfg.ENABLE_DAILY_PULSE_BIOMETRICS, cfg),
          "Reads readiness, sleep, and HRV from Equilibrium, Oura, or WHOOP to shape shift energy."
        ),
        settingGridRow(
          "Stress-Aware Curation:",
          settingSwitchControl("ENABLE_STRESS_AWARE_CURATION", cfg.ENABLE_STRESS_AWARE_CURATION, cfg),
          "Softens high-arousal tracks when biometric stress or low recovery is detected."
        )
      ),
    ],
  });

  const guardrailsCard = settingCard({
    icon: "shield",
    accent: "#34c759",
    title: "Guardrails, Cooldowns & Retention",
    subtitle: "Prevent artist fatigue, filter unwanted genres or versions, and cap archived playlists.",
    children: [
      settingGrid(
        settingGridRow(
          "Playback Guard:",
          settingSwitchControl("ENABLE_PLAYBACK_GUARD", cfg.ENABLE_PLAYBACK_GUARD, cfg),
          "Avoids tracks skipped recently or played very recently on your media server."
        ),
        settingGridRow(
          "Artist Cooldown History:",
          settingSwitchControl("ENABLE_COOLDOWN_HISTORY", cfg.ENABLE_COOLDOWN_HISTORY, cfg),
          "Tracks recently curated artists so the same acts do not repeat day after day."
        ),
        settingGridRow(
          "Artist Cooldown (days):",
          settingTextControl("ARTIST_COOLDOWN_DAYS", cfg.ARTIST_COOLDOWN_DAYS, cfg, { type: "number", min: 1, max: 90 }),
          "Minimum days (1–90) before a recently scheduled artist returns to rotation."
        ),
        settingGridRow(
          "Bypass Artists:",
          chipListInput("COOLDOWN_BYPASS_ARTISTS", cfg.COOLDOWN_BYPASS_ARTISTS, cfg, "Add artist name…"),
          "Favorite artists exempt from cooldown history."
        ),
        settingGridRow(
          "Excluded Genres:",
          chipListInput("EXCLUDED_GENRES", cfg.EXCLUDED_GENRES, cfg, "Add genre to exclude…"),
          "Genres omitted from automatic AI and Flow curation."
        ),
        settingGridRow(
          "Exclude Instrumentals:",
          settingSwitchControl("EXCLUDE_INSTRUMENTAL_VERSIONS", cfg.EXCLUDE_INSTRUMENTAL_VERSIONS, cfg),
          "Filters out tracks tagged as (Instrumental) versions when vocal originals are preferred."
        ),
        settingGridRow(
          "Artist Cap Policy:",
          settingSelectControl("ARTIST_CAP_POLICY", CAP_POLICIES, cfg.ARTIST_CAP_POLICY, cfg),
          "Limits how many tracks by any single artist can appear in one generated mix."
        ),
        settingGridRow(
          "Min Artist Spacing:",
          settingTextControl("MIN_ARTIST_SEPARATION_TRACKS", cfg.MIN_ARTIST_SEPARATION_TRACKS, cfg, { type: "number", min: 0, max: 8 }),
          "Minimum number of tracks (0–8) separating two songs by the same artist."
        ),
        settingGridRow(
          "AI Playlist Retention:",
          settingTextControl("AI_PLAYLIST_RETENTION_LIMIT", cfg.AI_PLAYLIST_RETENTION_LIMIT, cfg, { type: "number", min: 0, max: 200 }),
          "Maximum archived AI playlists retained locally (0 keeps unlimited)."
        ),
        settingGridRow(
          "Max Active AI Playlists:",
          settingTextControl("MAX_AI_PLAYLISTS", cfg.MAX_AI_PLAYLISTS, cfg, { type: "number", min: 1, max: 200 }),
          "Maximum active [Continuum] playlists kept on your media server."
        )
      ),
    ],
  });

  return [scheduleCard, contextCard, guardrailsCard];
}
