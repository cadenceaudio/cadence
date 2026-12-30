import { h, api } from "./dom.js";
import { toast } from "./toast.js";
import { canEdit, READ_ONLY_HINT } from "./permissions.js";

// Schema-driven editable form for allowlisted app settings (spec comes from `app_settings`).
const LABELS = {
  ENABLE_DAILY_PULSE: "Morning Shift", DAILY_PULSE_TIME: "Morning Time:", ENABLE_PULSE_AFTERNOON: "Afternoon Shift", PULSE_AFTERNOON_TIME: "Afternoon Time:",
  ENABLE_PULSE_EVENING: "Evening Shift", PULSE_EVENING_TIME: "Evening Time:", DAILY_PULSE_DURATION: "Target Duration (min):",
  DAILY_PULSE_WINDOW: "Catch-up Window (min):", DAILY_PULSE_MODEL: "Pulse Model:", DAILY_PULSE_CURATION_MODE: "Curation Mode:", DAILY_PULSE_METHOD: "Daily Method:",
  ENABLE_LIVING_PULSE: "Living Context (Weather & Season)", ENABLE_DAILY_PULSE_BIOMETRICS: "Use Biometrics", ENABLE_STRESS_AWARE_CURATION: "Stress-Aware Curation",
  AI_PROVIDER: "Default Curator:", AI_MODEL: "Gemini Model:", OPENAI_MODEL: "ChatGPT Model:", ANTHROPIC_MODEL: "Claude Model:",
  AI_SHOOTOUT_PARTNER: "Shootout Partner:", DEFAULT_DUAL_COMPARE: "Dual Compare by Default", AI_DAILY_REQUEST_LIMIT: "Daily Request Limit:",
  PUSH_TO_PLEX: "Push to Plex", PUSH_TO_NAVIDROME: "Push to Navidrome", PUSH_TO_JELLYFIN: "Push to Jellyfin", ENABLE_RATINGS_SYNC: "Ratings Sync",
  ENABLE_PLAYBACK_GUARD: "Playback Guard", ENABLE_COOLDOWN_HISTORY: "Artist Cooldown History", ARTIST_COOLDOWN_DAYS: "Artist Cooldown (days):",
  COOLDOWN_BYPASS_ARTISTS: "Cooldown Bypass Artists:", AI_PLAYLIST_RETENTION_LIMIT: "AI Playlist Retention:", EXCLUDED_GENRES: "Excluded Genres:", EXCLUDE_INSTRUMENTAL_VERSIONS: "Exclude (Instrumental) Versions",
  ATHLETE_NAME: "Athlete Name:", USER_LOCATION: "Location:", HEVY_ROUTINE_PLAYLISTS_LIMIT: "Max Routine Playlists:",
  HEVY_DURATION_PADDING_PCT: "Time Padding (%):", HEVY_AUTO_CURATE_PLAYLISTS: "Auto-Curate on Routine Changes",
  CADENCE_FIT_MODEL: "Fit Model:",
  SONIC_BRIDGES_ENABLED: "Sonic Bridges", SONIC_BRIDGE_METHOD: "Bridge Method:", CURATION_METHOD: "Curation Method:", CURATION_COHESION: "Cohesion:", CURATION_SONIC_MAP: "Sonic Map",
  SONIC_BRIDGE_MODE: "AI DJ Bridge Mode:", DAILY_PULSE_BRIDGE_MODE: "Daily Bridge Mode:", CADENCE_FIT_BRIDGE_MODE: "Fit Bridge Mode:",
  DAILY_PULSE_BRIDGE_METHOD: "Daily Bridge Method:", CADENCE_FIT_BRIDGE_METHOD: "Fit Bridge Method:", CADENCE_FIT_METHOD: "Fit Method:",
  CADENCE_LIFECYCLE_MODEL: "Playlist Lifecycle:", ARTIST_CAP_POLICY: "Artist Cap:", MIN_ARTIST_SEPARATION_TRACKS: "Min Artist Spacing (tracks):",
  MAX_AI_PLAYLISTS: "Max AI Playlists:", BASELINE_WAKE_TIME: "Wake Time:", BASELINE_BEDTIME: "Bedtime:",
  BASELINE_WORKOUT_TIME: "Workout Time:", BASELINE_ENERGY_VIBE: "Energy Baseline:",
};
const ENUM_LABELS = {
  evergreen: "Single Evergreen (Continuous)",
  evergreen_shifts: "Evergreen by Shift (· Morning / · Afternoon / · Evening)",
  rolling: "Rolling Daily ([Continuum] - Daily)",
};
const pretty = (v) => (v === "" ? "Inherit AI DJ" : ENUM_LABELS[v] || v.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()));

async function save(key, value) {
  const res = await api("app_settings_update", { values: { [key]: value } });
  if (!res.success) throw new Error(res.error || "Could not save");
}

function control(spec, cur) {
  const el = rawControl(spec, cur);
  if (!canEdit()) { el.disabled = true; el.title = READ_ONLY_HINT; }
  return el;
}

function rawControl(spec, cur) {
  const { key, type, extra } = spec;
  const run = async (el, read, revert) => {
    try { await save(key, read()); toast("Saved"); } catch (e) { revert(); toast(e.message); }
  };
  if (type === "bool") {
    const el = h("input", { type: "checkbox", role: "switch", class: "switch", checked: !!cur });
    el.onchange = () => run(el, () => el.checked, () => { el.checked = !el.checked; });
    return el;
  }
  if (type === "enum") {
    const el = h("select", {}, extra.map((v) => h("option", { value: v, selected: v === cur }, pretty(v))));
    let last = el.value;
    el.onchange = () => run(el, () => el.value, () => { el.value = last; }).then(() => { last = el.value; });
    return el;
  }
  const isInt = type === "int", isList = type === "list";
  const initial = isList ? (cur || []).join(", ") : String(cur ?? "");
  const el = h("input", { type: isInt ? "number" : type === "time" ? "time" : "text", value: initial });
  if (isInt) { el.min = extra[0]; el.max = extra[1]; }
  let last = initial;
  el.onchange = () => run(el,
    () => isInt ? parseInt(el.value, 10) : isList ? el.value.split(",").map((x) => x.trim()).filter(Boolean) : el.value,
    () => { el.value = last; }).then(() => { last = el.value; });
  return el;
}

export function specForm(specs, cfg, keys) {
  const byKey = Object.fromEntries(specs.map((s) => [s.key, s]));
  const rows = keys.filter((k) => byKey[k]).map((k) => {
    const isSwitch = byKey[k].type === "bool";
    return h("div", { class: "spec-row" }, h("span", { class: "muted small spec-label" }, LABELS[k] || k), control(byKey[k], cfg[k]));
  });
  return h("div", { class: "spec-form" }, ...rows);
}
