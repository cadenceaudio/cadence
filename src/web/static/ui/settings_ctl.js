import { h, api, optionsEl } from "./dom.js";
import { toast } from "./toast.js";
import { canEdit, READ_ONLY_HINT } from "./permissions.js";
import { showSheet } from "./sheet.js";

const METHOD_GUIDE = {
  ai: {
    title: "AI DJ Curation Methods",
    items: [
      ["Adaptive (Default)", "The all-rounder. Blends your favorites, listening history, and prompt mood for a balanced mix."],
      ["Sonic Chain (AudioMuse + Plex)", "Starts with a few great songs and chains sound-alike tracks one by one for smooth, radio-style flow."],
      ["Deep Dynamics (LRA + Deep Cuts)", "Connects songs you already love to overlooked gems in your library with a similar feel and rich sound."],
      ["Album Vault (Critics + Lossless)", "Skips greatest-hits compilations to spotlight full album cuts and critic-acclaimed records."],
      ["Instrumental Flow (Zero Lyrics)", "Favors instrumental and vocal-free tracks with an open, relaxed sound—great for focus or reading."],
      ["External Radar (LB + Circadian)", "Brings in ListenBrainz picks, artist connections, and what you usually enjoy playing at this hour."],
      ["Bass Showcase (Sub + Punch)", "Builds a headphone-ready low-end showcase across sub-bass extension, mid-bass punch, bass texture, and wide dynamic headroom."],
      ["AI Rotate", "Rotates through AI curation methods from playlist to playlist without repeating back-to-back."]
    ]
  },
  daily: {
    title: "Flow Methods",
    items: [
      ["Context Archetype (Default)", "Matches the music to your sleep and recovery, local weather, workouts, and day of the week."],
      ["Circadian Mirror (My History)", "Mirrors the artists and moods you naturally play around this hour (falls back cleanly if history is thin)."],
      ["Picks Hybrid (Taste + Biometrics)", "Starts with your top Continuum Pick genre for today and adjusts energy to how recovered you feel."],
      ["Sonic Drift (Seamless Pool)", "Picks a recent favorite song and drifts smoothly into similar-sounding tracks."],
      ["Bass Showcase (Low-End Dynamics)", "Showcases sub-bass rumble, punchy transients, bass articulation, and dynamic headroom tuned to time of day."],
      ["Daily Rotate", "Switches between methods from day to day so your daily mixes stay varied."]
    ]
  },
  fit: {
    title: "Fit Workout Methods",
    items: [
      ["Auto Routine (Default)", "Automatically picks the best pacing from your Hevy workout, today's activity, and your recovery score."],
      ["Plateau (Steady Zone)", "Keeps a steady, locked-in tempo from warm-up to the final set—no sudden slowdowns."],
      ["Interval Wave (HIIT)", "Alternates high-energy bursts with active-recovery grooves—great for circuits, HIIT, and cardio."],
      ["Pyramid Ramp", "Starts easy, builds steadily toward your hardest sets, and eases back down at the end."],
      ["Deload Flow (Recovery)", "Keeps energy smooth and easy on the ears for mobility work or recovery days."],
      ["Fast Relay (Zero-LLM)", "Builds an instant workout mix straight from your library without waiting on a cloud AI."],
      ["Auto Rotate", "Cycles Plateau, Interval Wave, and Pyramid Ramp across sessions—and switches to Deload Flow if you need rest."]
    ]
  }
};

export function curationMethodInfoBtn(domain = "ai") {
  const doc = METHOD_GUIDE[domain] || METHOD_GUIDE.ai;
  const btn = h("button", {
    type: "button",
    class: "btn ghost sm",
    title: `Explain ${doc.title}`,
    style: "padding:2px 7px;font-size:12px;line-height:1;min-height:24px"
  }, "ⓘ");
  btn.onclick = () => {
    const body = h("div", { style: "display:flex;flex-direction:column;gap:8px;max-width:520px" },
      h("p", { class: "muted small", style: "margin:0" }, "Chooses how Continuum finds tracks and shapes your playlist. Familiarity (Balanced / Crowd Pleasers / Deep Cuts) and Cohesion still work normally."),
      ...doc.items.map(([name, desc]) =>
        h("div", { style: "padding:8px 10px;border:1px solid var(--well-border);border-radius:8px;background:var(--well-bg)" },
          h("div", { style: "font-weight:600;font-size:12.5px;margin-bottom:2px" }, name),
          h("div", { class: "muted small" }, desc)
        )
      )
    );
    showSheet(doc.title, body, { modal: true });
  };
  return btn;
}

// Editable controls bound to allowlisted app settings (validated server-side by web/app_settings.py).
async function save(key, value) {
  const res = await api("app_settings_update", { values: { [key]: value } });
  if (!res.success) throw new Error(res.error || "Could not save setting");
}

export function settingSelect(key, pairs, val, toNative = (v) => v) {
  const sel = optionsEl(pairs, String(val));
  let last = sel.value;
  sel.onchange = async () => {
    try { await save(key, toNative(sel.value)); last = sel.value; toast("Saved"); }
    catch (e) { sel.value = last; toast(e.message); }
  };
  if (!canEdit()) { sel.disabled = true; sel.title = READ_ONLY_HINT; }
  return sel;
}

export function settingSwitch(key, on) {
  const el = h("input", { type: "checkbox", role: "switch", class: "switch", checked: !!on });
  el.onchange = async () => {
    try { await save(key, el.checked); toast("Saved"); }
    catch (e) { el.checked = !el.checked; toast(e.message); }
  };
  if (!canEdit()) { el.disabled = true; el.title = READ_ONLY_HINT; }
  return el;
}
