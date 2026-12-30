import { h, field, num, optionsEl, actionBtn, trackPicker } from "../ui/dom.js";
import { curationProgressStrip, runJob, watchJob } from "../ui/progress.js";
import { runningAnyJob } from "../ui/jobs_indicator.js";
import { vibeIcon } from "../ui/icons.js";
import { settingSelect, settingSwitch, curationMethodInfoBtn } from "../ui/settings_ctl.js";
import { canEdit } from "../ui/permissions.js";
import { toast } from "../ui/toast.js";
import { api } from "../app.js";

const done = () => { location.hash = "staged"; };

export async function createView() {
  let cfg = {};
  try { cfg = ((await api("app_settings")) || {}).settings || {}; } catch (e) { if (e.message === "auth") throw e; }
  const container = h("div", { class: "curation-studio-view" });
  const progress = curationProgressStrip();

  // State
  let targetDuration = 60;
  let selectedMode = "balanced";
  let selectedArchetype = null;
  let activeCategory = "Athletic";

  // Prompt element & clear button
  const promptText = h("input", {
    type: "text",
    placeholder: "Describe your vibe, workout phase, or music intent (e.g. 'Heavy deadlifts & industrial synthwave')…",
  });
  const clearBtn = h("button", {
    type: "button",
    class: "clear-btn",
    onclick: () => { promptText.value = ""; promptText.focus(); }
  }, "✕");
  const promptWell = h("div", { class: "input-well" },
    h("span", { class: "icon" }, "💬"),
    promptText,
    clearBtn
  );

  // Duration Slider & Preset Pills
  const durationLabel = h("span", { style: "color:var(--accent);font-weight:700;margin-left:4px" }, `${targetDuration} min`);
  const slider = h("input", {
    type: "range",
    min: "15",
    max: "360",
    step: "5",
    value: String(targetDuration),
    oninput: () => {
      targetDuration = parseInt(slider.value, 10);
      durationLabel.textContent = `${targetDuration} min`;
      updatePresetPills();
    }
  });

  const durationPresets = [30, 60, 90, 120, 180, 360];
  const presetPillsEl = h("div", { class: "preset-pills" });
  const updatePresetPills = () => {
    presetPillsEl.replaceChildren(...durationPresets.map((mins) =>
      h("button", {
        type: "button",
        class: `preset-pill ${targetDuration === mins ? "active" : ""}`,
        onclick: () => {
          targetDuration = mins;
          slider.value = String(mins);
          durationLabel.textContent = `${mins} min`;
          updatePresetPills();
        }
      }, `${mins}m`)
    ));
  };
  updatePresetPills();

  // Curation Balance Segmented Capsule
  const modeCapsule = h("div", { class: "segmented-capsule", role: "group" });
  const modes = [["balanced", "Balanced"], ["favorites", "Crowd Pleasers"], ["discovery", "Deep Cuts"]];
  const updateModeCapsule = () => {
    modeCapsule.replaceChildren(...modes.map(([m, label]) =>
      h("button", {
        type: "button",
        "aria-pressed": String(selectedMode === m),
        class: selectedMode === m ? "active" : "",
        onclick: () => { selectedMode = m; updateModeCapsule(); }
      }, label)
    ));
  };
  updateModeCapsule();

  // Secondary Tuning Controls
  const warmupCheck = h("input", { type: "checkbox", checked: true, style: "width:auto;margin:0" });
  const warmupLabel = h("label", { class: "row", style: "gap:6px;cursor:pointer;margin:0;color:var(--text)" }, warmupCheck, "Include Warm-up Phase");

  const bridgesSelect = settingSelect("SONIC_BRIDGE_MODE", [
    ["off", "Off"],
    ["subtle", "Subtle (Max 2)"],
    ["balanced", "Balanced (Max 3)"],
    ["expressive", "Expressive (Max 6)"],
    ["acoustic_flow", "Flow Reorder + Bridge"]
  ], cfg.SONIC_BRIDGE_MODE || "balanced");

  const methodSelect = settingSelect("SONIC_BRIDGE_METHOD", [
    ["similar", "Automatic (Default)"],
    ["plex_sonic", "Plex Sonic Analysis"],
    ["audiomuse_path", "AudioMuse Song Path"],
    ["both", "Plex + AudioMuse (Compare)"]
  ], cfg.SONIC_BRIDGE_METHOD || "similar");

  const curationMethodSelect = settingSelect("CURATION_METHOD", [
    ["adaptive", "Adaptive (Default)"],
    ["sonic_chain", "Sonic Chain (AudioMuse + Plex)"],
    ["hyperbolic", "Deep Dynamics (LRA + Deep Cuts)"],
    ["album_vault", "Album Vault (Critics + Lossless)"],
    ["flow_instrumental", "Instrumental Flow (Zero Lyrics)"],
    ["external_radar", "External Radar (ListenBrainz + Circadian)"],
    ["bass_showcase", "Bass Showcase (Sub + Punch)"],
    ["rotate", "AI Rotate"]
  ], cfg.CURATION_METHOD || "adaptive");

  const bridgesOn = settingSwitch("SONIC_BRIDGES_ENABLED", cfg.SONIC_BRIDGES_ENABLED !== false && cfg.SONIC_BRIDGES_ENABLED !== "false");
  const syncBridgeDisabled = () => { bridgesSelect.disabled = !canEdit() || !bridgesOn.checked; };
  bridgesOn.addEventListener("change", syncBridgeDisabled);
  syncBridgeDisabled();

  // Action Buttons
  const runCuration = async (compare = false) => {
    const text = promptText.value.trim() || (selectedArchetype ? selectedArchetype.name : "Eclectic Mix");
    progress.start();
    const res = await runJob("generate", {
      prompt: text,
      duration: targetDuration,
      mode: selectedMode,
      single: compare ? undefined : true,
      compare: compare ? true : undefined,
      include_warmup: warmupCheck.checked,
      preset: selectedArchetype ? selectedArchetype.key : undefined,
      sonic_bridge_mode: bridgesOn.checked ? bridgesSelect.value : "off",
    }, progress.update);
    progress.stop();
    if (res.success) {
      toast(compare ? "Dual shootout staged!" : "Playlist staged!");
      done();
    } else {
      toast(res.error || "Curation failed");
    }
  };

  const curateSingleBtn = actionBtn("Curate Single", "secondary", () => runCuration(false));
  const shootoutBtn = actionBtn("✨ Dual A/B Shootout", "primary", () => runCuration(true));

  // --- Card 1: AI DJ Curation Studio ---
  const curationStudioCard = h("div", { class: "card" },
    h("div", { class: "section-header" },
      h("span", { class: "icon" }, "✨"),
      h("span", {}, "AI DJ CURATION STUDIO & DUAL SHOOTOUT LAB")
    ),
    promptWell,
    h("div", { class: "row between", style: "margin-top:14px;align-items:flex-end" },
      h("div", { class: "slider-container", style: "flex:1;max-width:440px" },
        h("div", { class: "row between" },
          h("label", { style: "margin:0" }, "Target Duration: ", durationLabel),
          presetPillsEl
        ),
        slider
      ),
      h("div", { class: "curation-balance-wrap" },
        h("label", { style: "margin:0" }, "Curation Balance"),
        modeCapsule
      )
    ),
    h("div", { class: "row between", style: "margin-top:14px;padding-top:12px;border-top:1px solid var(--well-border);flex-wrap:wrap;gap:12px" },
      h("div", { class: "row", style: "gap:14px;flex-wrap:wrap" },
        warmupLabel,
        h("div", { class: "row", style: "gap:6px;flex-wrap:nowrap" },
          h("label", { style: "margin:0;white-space:nowrap" }, "Sonic Bridges:"),
          h("div", { style: "width:180px;max-width:100%" }, bridgesSelect),
          h("label", { class: "inline-switch" }, bridgesOn, h("span", {}, "Bridges"))
        ),
        h("div", { class: "row", style: "gap:6px" },
          h("label", { style: "margin:0" }, "Bridge Method:"),
          h("div", { style: "width:190px" }, methodSelect)
        ),
        h("div", { class: "row", style: "gap:6px" },
          h("label", { style: "margin:0" }, "Curation Method:"),
          h("div", { style: "width:210px" }, curationMethodSelect),
          curationMethodInfoBtn("ai")
        )
      ),
      h("div", { class: "row", style: "gap:8px" },
        curateSingleBtn,
        shootoutBtn
      )
    ),
    progress
  );

  // --- Card 2: 16 Vibe Archetypes Taxonomy ---
  const archetypesGridEl = h("div", { class: "archetype-grid" });
  let vibesList = [];

  const renderArchetypes = () => {
    const filtered = activeCategory === "All"
      ? vibesList
      : vibesList.filter((v) => (v.category || "").toLowerCase() === activeCategory.toLowerCase());

    archetypesGridEl.replaceChildren(...filtered.map((v) => {
      const isSelected = selectedArchetype && selectedArchetype.key === v.key;
      const card = h("div", {
        class: `archetype-card ${isSelected ? "selected" : ""}`,
        onclick: () => {
          selectedArchetype = isSelected ? null : v;
          if (selectedArchetype) {
            promptText.value = v.prompt_modifier || v.name;
            if (v.pacing === "high" || v.pacing === "very_high") {
              targetDuration = Math.min(targetDuration, 60);
              slider.value = String(targetDuration);
              durationLabel.textContent = `${targetDuration} min`;
              updatePresetPills();
            }
          }
          renderArchetypes();
        }
      },
        h("div", { class: "archetype-header" },
          h("div", { class: "archetype-title" },
            h("span", { style: "font-size:1.15rem" }, vibeIcon(v.icon)),
            h("span", {}, v.name)
          ),
          h("span", { class: "chip sm" }, (v.category || "Vibe").toUpperCase())
        ),
        h("div", { class: "archetype-sub" }, v.prompt_modifier || "Adaptive algorithmic energy pacing"),
        h("div", { class: "archetype-context" }, `Best for: ${v.context || "Dynamic listening sessions"}`)
      );
      return card;
    }));
  };

  const categoryCapsule = h("div", { class: "segmented-capsule", role: "group" });
  const categories = ["Athletic", "Atmospheric", "Cognitive", "Restorative"];
  const updateCategoryCapsule = () => {
    categoryCapsule.replaceChildren(...categories.map((cat) =>
      h("button", {
        type: "button",
        "aria-pressed": String(activeCategory === cat),
        class: activeCategory === cat ? "active" : "",
        onclick: () => { activeCategory = cat; updateCategoryCapsule(); renderArchetypes(); }
      }, cat)
    ));
  };
  updateCategoryCapsule();

  const vibeArchetypesCard = h("div", { class: "card" },
    h("div", { class: "row between", style: "margin-bottom:8px" },
      h("div", { class: "section-header", style: "margin:0" },
        h("span", { class: "icon" }, "🎛"),
        h("span", {}, "16 VIBE ARCHETYPES TAXONOMY")
      ),
      categoryCapsule
    ),
    archetypesGridEl
  );

  // Fetch vibes from API
  api("vibes").then((res) => {
    vibesList = res.vibes || [];
    renderArchetypes();
  });

  // --- Card 3: Sonic Path & Depth Explorer ---
  let explorerMode = "path";
  const startPicker = trackPicker("Start Track");
  const endPicker = trackPicker("Destination Track (Optional)");
  const seedPicker = trackPicker("Seed Track");

  const styleSelect = optionsEl([
    ["direct_blend", "Direct Blend (Acoustic Interpolation)"],
    ["genre_crossover", "Genre Crossover (Bridge Pivot)"],
    ["shared_roots", "Shared Ancestral Roots"]
  ], "direct_blend");

  const depthModeSelect = optionsEl([
    ["close_match", "Close Match (High Affinity)"],
    ["classic_roots", "Classic Roots & Ancestry"],
    ["deep_cuts", "Deep Cuts & Forgotten Gems"]
  ], "close_match");

  const stepsNum = num(10, 4, 30);
  const ancNum = num(0.35, 0, 0.95, 0.05);
  const depthTracks = num(15, 5, 50);

  const explorerBody = h("div", { style: "margin-top:12px" });
  const renderExplorer = () => {
    if (explorerMode === "path") {
      explorerBody.replaceChildren(
        h("p", { class: "muted small", style: "margin-bottom:12px" }, "Create a harmonic step-by-step transition between two songs or transition smoothly into a target mood."),
        h("div", { class: "grid two" }, startPicker.el, endPicker.el),
        h("div", { class: "grid three", style: "margin-top:8px" },
          field("Transition Style", styleSelect),
          field("Length (Steps)", stepsNum),
          field("Roots Depth (0–0.95)", ancNum)
        ),
        h("div", { class: "row", style: "margin-top:14px" },
          actionBtn("✨ Generate Song Path", "primary", async () => {
            if (!startPicker.state.key) { toast("Select a start track first"); return; }
            progress.start();
            const r = await runJob("song_path", {
              start_key: startPicker.state.key,
              end_key: endPicker.state.key || undefined,
              style: styleSelect.value,
              steps: parseInt(stepsNum.value, 10),
              ancestry: parseFloat(ancNum.value)
            }, progress.update);
            progress.stop();
            if (r.success) { toast("Song path generated!"); done(); }
            else toast(r.error || "Failed");
          })
        )
      );
    } else {
      explorerBody.replaceChildren(
        h("p", { class: "muted small", style: "margin-bottom:12px" }, "Explore outward from a single seed track into adjacent subgenres and deep cuts."),
        seedPicker.el,
        h("div", { class: "grid two", style: "margin-top:8px" },
          field("Exploration Mode", depthModeSelect),
          field("Track Count", depthTracks)
        ),
        h("div", { class: "row", style: "margin-top:14px" },
          actionBtn("✨ Build Sonic Depth Mix", "primary", async () => {
            if (!seedPicker.state.key) { toast("Select a seed track first"); return; }
            progress.start();
            const r = await runJob("sonic_depth", {
              seed_key: seedPicker.state.key,
              mode: depthModeSelect.value,
              limit: parseInt(depthTracks.value, 10),
              spread: 0.5
            }, progress.update);
            progress.stop();
            if (r.success) { toast("Sonic depth mix staged!"); done(); }
            else toast(r.error || "Failed");
          })
        )
      );
    }
  };

  const explorerCapsule = h("div", { class: "segmented-capsule", role: "group" },
    h("button", {
      type: "button",
      class: explorerMode === "path" ? "active" : "",
      "aria-pressed": String(explorerMode === "path"),
      onclick: () => { explorerMode = "path"; updateExplorerCapsule(); renderExplorer(); }
    }, "Song Path Journey"),
    h("button", {
      type: "button",
      class: explorerMode === "depth" ? "active" : "",
      "aria-pressed": String(explorerMode === "depth"),
      onclick: () => { explorerMode = "depth"; updateExplorerCapsule(); renderExplorer(); }
    }, "Sonic Depth Explorer")
  );
  const updateExplorerCapsule = () => {
    Array.from(explorerCapsule.children).forEach((btn, i) => {
      const active = (i === 0 && explorerMode === "path") || (i === 1 && explorerMode === "depth");
      btn.className = active ? "active" : "";
      btn.setAttribute("aria-pressed", String(active));
    });
  };
  renderExplorer();

  const sonicExplorerCard = h("div", { class: "card" },
    h("div", { class: "row between", style: "margin-bottom:8px" },
      h("div", { class: "section-header", style: "margin:0" },
        h("span", { class: "icon" }, "🔗"),
        h("span", {}, "SONIC PATH & DEPTH EXPLORER")
      ),
      explorerCapsule
    ),
    explorerBody
  );

  runningAnyJob(["generate", "song_path", "sonic_depth"]).then(async (job) => {
    if (!job) return;
    progress.start();
    try {
      const r = await watchJob(job.id, progress.update);
      if (r.success && (!location.hash || location.hash.startsWith("#create"))) {
        toast("Playlist staged!");
        done();
      }
    } finally {
      progress.stop();
    }
  });

  container.append(curationStudioCard, vibeArchetypesCard, sonicExplorerCard);
  return container;
}

export { createView as renderCreateView };
