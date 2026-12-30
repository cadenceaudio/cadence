import { h, actionBtn, fmtMin, fmtTs, renderJudgeBullets } from "../ui/dom.js";
import { canEdit, READ_ONLY_HINT } from "../ui/permissions.js";
import { appIcon } from "../ui/icons.js";

function guardEdit(btn) {
  if (!canEdit()) {
    btn.disabled = true;
    btn.title = READ_ONLY_HINT;
  }
  return btn;
}

function formatBridgeChoices(options) {
  if (!Array.isArray(options) || !options.length) return "Sonic Bridge Transition";
  const names = { plex: "Plex", audiomuse: "AudioMuse", "plex+audiomuse": "Plex + AudioMuse" };
  const lines = options.map((o) => {
    const who = names[o.provider] || o.provider || "Engine";
    const mark = o.chosen ? "✓" : "•";
    const score = typeof o.score === "number" ? ` (${o.score.toFixed(1)})` : "";
    return `${mark} ${who}: ${o.title || "Track"} - ${o.artist || "Artist"}${score}`;
  });
  return `Bridge options weighed (lower is smoother):\n${lines.join("\n")}`;
}
import { getCoverArtUrl } from "../ui/art_client.js";
import { svgArcChart } from "../ui/charts.js";
import { showSheet, hideSheet } from "../ui/sheet.js";
import { runJobStreaming, curationProgressStrip } from "../ui/progress.js";
import { toast } from "../ui/toast.js";
import { api, route } from "../app.js";
import { renderStoryCard } from "./provenance.js";
import { renderStagedRefineBar } from "../ui/local_llm_tools.js";

function renderAddTrackModal(activeSlot, onAdded) {
  const queryInput = h("input", {
    type: "search",
    placeholder: "Search artist or track title in library…",
    style: "margin-bottom:12px"
  });
  const resultsContainer = h("div", { class: "search-results-list", style: "max-height:50vh;overflow-y:auto" });
  const statusMsg = h("p", { class: "muted small" }, "Type at least 2 characters to search.");

  let debounceTimer = null;
  queryInput.oninput = () => {
    clearTimeout(debounceTimer);
    const q = queryInput.value.trim();
    if (q.length < 2) {
      statusMsg.textContent = "Type at least 2 characters to search.";
      resultsContainer.replaceChildren();
      return;
    }
    statusMsg.textContent = "Searching…";
    debounceTimer = setTimeout(async () => {
      const res = await api("search_tracks?query=" + encodeURIComponent(q));
      const tracks = res.tracks || [];
      if (!tracks.length) {
        statusMsg.textContent = "No matching library tracks found.";
        resultsContainer.replaceChildren();
        return;
      }
      statusMsg.textContent = `Found ${tracks.length} track(s):`;
      resultsContainer.replaceChildren(
        ...tracks.map((t) => {
          const addBtn = actionBtn("+ Add", "sm primary", async () => {
            addBtn.disabled = true;
            const r = await api("add_track", { rating_key: t.rating_key, slot: activeSlot });
            if (r.success) {
              toast(`Added "${t.title}" to staged mix`);
              hideSheet();
              if (onAdded) onAdded();
            } else {
              toast(r.error || "Failed to add track");
              addBtn.disabled = false;
            }
          });
          return h("div", { class: "list-row", style: "align-items:center;padding:8px 0;border-bottom:1px solid var(--line)" },
            h("div", { class: "info", style: "flex:1;min-width:0" },
              h("div", { class: "t", style: "font-weight:600;font-size:0.88rem" }, t.title),
              h("div", { class: "muted small" }, [t.artist, t.album].filter(Boolean).join(" — "))
            ),
            h("div", { class: "row", style: "gap:8px;align-items:center" },
              h("span", { class: "muted small" }, fmtMin(t.duration_ms)),
              addBtn
            )
          );
        })
      );
    }, 250);
  };

  const body = h("div", {}, queryInput, statusMsg, resultsContainer);
  showSheet("Add Library Track to Staged Mix", body);
  setTimeout(() => queryInput.focus(), 100);
}

function renderHevyAuditCard(staged) {
  const workout = staged.hevy_workout || staged.workout_alignment || {};
  if (!workout.routine_title && !staged.routine_title && !workout.exercises?.length) return null;

  const routineName = workout.routine_title || staged.routine_title || "Strength Session";
  const exercises = workout.exercises || [];
  const durationEst = workout.estimated_duration_min || workout.duration_minutes || null;

  return h("div", { class: "card hevy-audit-card", style: "padding:14px;margin-bottom:12px;background:var(--well)" },
    h("div", { class: "row between", style: "align-items:center;margin-bottom:8px" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        appIcon("dumbbell"),
        h("span", { style: "font-weight:700;font-size:0.85rem;text-transform:uppercase;color:var(--accent)" }, "HEVY WORKOUT AUDIT & EXERCISE PACING")
      ),
      durationEst ? h("span", { class: "chip sm ok" }, `Est: ~${durationEst} min`) : null
    ),
    h("div", { style: "font-weight:600;font-size:0.92rem;margin-bottom:6px" }, routineName),
    exercises.length ? h("div", { class: "exercise-pills-row", style: "display:flex;gap:6px;flex-wrap:wrap;margin-top:8px" },
      ...exercises.slice(0, 8).map((ex) => h("span", { class: "chip sm" }, ex.title || ex.name || ex))
    ) : h("p", { class: "muted small", style: "margin:0" }, "Pacing aligned with target fatigue threshold and muscle recovery.")
  );
}

export async function renderPreviewView() {
  const [p, sRes] = await Promise.all([api("pending"), api("status").catch(() => ({}))]);
  const isLocalOnline = Boolean((sRes?.status || sRes)?.local_llm_online);
  if (!p.has_pending) {
    return h("div", { class: "card empty-state" },
      h("div", { class: "empty-icon" }, "♫"),
      h("h2", {}, "No Staged Playlist in Review"),
      h("p", { class: "muted" }, "Curate an AI mix or trigger Flow to inspect and customize candidates here."),
      h("div", { class: "row", style: "margin-top:14px;gap:8px" },
        actionBtn("Curate Playlist", "primary", () => { location.hash = "create"; }),
        actionBtn("Flow", "", () => { location.hash = "pulse"; })
      )
    );
  }

  const staged = p.playlist || {};
  const activeSlot = (staged.active_slot || "A").toUpperCase();
  const candA = staged.candidate_a || {};
  const candB = staged.candidate_b || staged.alternative || {};
  const hasDual = Boolean(staged.candidate_b || staged.alternative);

  const activeCand = (activeSlot === "B" && candB.tracks) ? candB : (candA.tracks ? candA : staged);
  const tracks = activeCand.tracks || staged.tracks || [];
  const title = activeCand.playlist_title || staged.title || "Staged Mix";
  const model = activeCand.model_id || activeCand.model || staged.model || "Continuum AI";
  const rationale = activeCand.rationale || staged.rationale || "";
  const judge = staged.judge_rationale || staged.comparison_summary || staged.judge_evaluation?.judge_rationale || staged.judge_review || staged.shootout_review || candA.judge_review;

  const bridgesIncluded = tracks.some((t) => t.is_sonic_bridge || t.is_bridge || t.bridge_type);

  // Cover image thumbnail
  const coverImg = h("img", { class: "staged-cover-img", alt: "Cover Art", style: "width:88px;height:88px;border-radius:8px;object-fit:cover" });
  if (tracks.length > 0 && tracks[0].rating_key) {
    getCoverArtUrl(tracks[0].rating_key, 200).then((url) => {
      coverImg.src = url || "/icon-192.png";
    });
  } else {
    coverImg.src = "/icon-192.png";
  }

  // Energy arc chart
  const arcChart = svgArcChart(tracks);

  // Progress strip for streaming actions
  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:12px" });
  const strip = curationProgressStrip(progressWrap);

  // Re-roll button handler
  const handleReroll = async () => {
    if (!confirm("Re-roll this playlist draft with fresh candidate tracks?")) return;
    const excludeKeys = tracks.map((t) => t.rating_key).filter(Boolean);
    const params = {
      prompt: staged.prompt || title,
      mode: staged.curation_mode || staged.mode || "balanced",
      duration: Math.round(Number(staged.target_duration_minutes || staged.duration_minutes || 45)),
      reroll: true,
      exclude_keys: excludeKeys,
    };
    try {
      const res = await runJobStreaming("generate", params, strip);
      if (res.success) {
        toast("Re-rolled draft successfully!");
        route(true);
      } else {
        toast(res.error || "Re-roll failed");
      }
    } catch (e) {
      toast(String(e));
    } finally {
      strip.stop();
    }
  };

  // Bridges toggle handler
  const handleToggleBridges = async () => {
    const newState = bridgesIncluded ? "off" : "on";
    const res = await api("set_staged_bridges", { state: newState, slot: activeSlot });
    if (res.success) {
      toast(`Sonic bridges turned ${newState}`);
      route(true);
    } else {
      toast(res.error || "Failed to update bridges");
    }
  };

  // Candidate comparison banner (Dual Shootout parity)
  let shootoutComparison = null;
  if (hasDual) {
    const slotAActive = activeSlot === "A";
    const tracksA = candA.tracks || [];
    const tracksB = candB.tracks || [];

    shootoutComparison = h("div", { class: "card shootout-comparison-card", style: "margin-bottom:12px" },
      h("div", { class: "row between", style: "align-items:center;margin-bottom:10px" },
        h("div", { class: "row", style: "gap:6px;align-items:center" },
          appIcon("swap"),
          h("h3", { style: "margin:0;font-size:0.9rem" }, "A/B Dual Candidate Comparison")
        ),
        h("span", { class: "chip sm accent" }, `Active: Candidate ${activeSlot}`)
      ),
      h("div", { class: "grid two", style: "gap:12px" },
        h("div", {
          class: `candidate-col card ${slotAActive ? "active" : ""}`,
          style: `padding:12px;background:var(--well);border-color:${slotAActive ? "var(--accent)" : "var(--well-border)"}`
        },
          h("div", { class: "row between", style: "gap:8px;flex-wrap:nowrap" },
            h("span", { style: "font-weight:700;font-size:0.85rem;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", title: candA.model_id || "Gemini" }, `Candidate A (${candA.model_id || "Gemini"})`),
            slotAActive ? h("span", { class: "chip sm ok", style: "flex-shrink:0" }, "Active") : guardEdit(actionBtn("Activate", "sm", async () => {
              await api("swap_pending", {});
              route(true);
            }))
          ),
          h("div", { style: "font-weight:600;font-size:0.88rem;margin:6px 0;overflow-wrap:anywhere" }, candA.playlist_title || "Mix A"),
          h("span", { class: "muted small" }, `${tracksA.length} tracks · ${fmtMin(tracksA.reduce((a, t) => a + (t.duration_ms || 0), 0))}`)
        ),
        h("div", {
          class: `candidate-col card ${!slotAActive ? "active" : ""}`,
          style: `padding:12px;background:var(--well);border-color:${!slotAActive ? "var(--accent)" : "var(--well-border)"}`
        },
          h("div", { class: "row between", style: "gap:8px;flex-wrap:nowrap" },
            h("span", { style: "font-weight:700;font-size:0.85rem;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", title: candB.model_id || "ChatGPT" }, `Candidate B (${candB.model_id || "ChatGPT"})`),
            !slotAActive ? h("span", { class: "chip sm ok", style: "flex-shrink:0" }, "Active") : guardEdit(actionBtn("Activate", "sm", async () => {
              await api("swap_pending", {});
              route(true);
            }))
          ),
          h("div", { style: "font-weight:600;font-size:0.88rem;margin:6px 0;overflow-wrap:anywhere" }, candB.playlist_title || "Mix B"),
          h("span", { class: "muted small" }, `${tracksB.length} tracks · ${fmtMin(tracksB.reduce((a, t) => a + (t.duration_ms || 0), 0))}`)
        )
      ),
      judge ? h("div", { style: "margin-top:10px;padding-top:8px;border-top:1px solid var(--line)" },
        h("span", { class: "muted small", style: "font-weight:600" }, "⚖ Unbiased AI Judge Rationale:"),
        renderJudgeBullets(judge)
      ) : null
    );
  }

  // Action buttons
  const toolbar = h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;margin:12px 0" },
    guardEdit(actionBtn(bridgesIncluded ? "✦ Bridges: ON" : "✧ Bridges: OFF", bridgesIncluded ? "sm ok" : "sm", handleToggleBridges)),
    actionBtn("↻ Re-roll Draft", "sm", handleReroll),
    guardEdit(actionBtn("+ Add Track", "sm", () => renderAddTrackModal(activeSlot, () => route(true)))),
    actionBtn("Push to Library", "sm primary", async () => {
      try {
        const r = await runJobStreaming("push", { target: "plex" }, strip);
        if (r.success) {
          toast("Pushed to library successfully!");
          route(true);
        } else {
          toast(r.error || "Push failed");
        }
      } finally {
        strip.stop();
      }
    }),
    hasDual ? actionBtn("Push Both (A & B)", "sm", async () => {
      try {
        const r = await runJobStreaming("push", { target: "both" }, strip);
        toast(r.success ? "Both candidates pushed!" : (r.error || "Failed"));
        if (r.success) route(true);
      } finally {
        strip.stop();
      }
    }) : null,
    guardEdit(actionBtn("Park in Queue", "sm", async () => {
      const r = await api("queue_park", {});
      toast(r.success ? "Parked in queue" : (r.error || "Failed"));
      route(true);
    })),
    guardEdit(actionBtn("Discard", "sm danger", async () => {
      if (!confirm("Discard this staged mix?")) return;
      const r = await api("clear_pending", {});
      toast(r.success ? "Staged mix cleared" : (r.error || "Failed"));
      route(true);
    }))
  );

  // Render Track List with Swap, Move, and Delete
  const trackItems = tracks.map((t, idx) => {
    const swapBtn = guardEdit(actionBtn("⇄ Swap", "sm", async () => {
      swapBtn.disabled = true;
      const r = await api("swap_track", { rating_key: t.rating_key, slot: activeSlot });
      if (r.success) {
        toast("Swapped track for next best sonic candidate");
        route(true);
      } else {
        toast(r.error || "No alternative sonic candidate found");
        swapBtn.disabled = false;
      }
    }));

    const upBtn = idx > 0 ? guardEdit(h("button", {
      type: "button",
      class: "btn sm icon-btn",
      title: "Move up",
      onclick: async () => {
        await api("move_track", { rating_key: t.rating_key, to: idx - 1, slot: activeSlot });
        route(true);
      }
    }, "↑")) : null;

    const downBtn = idx < tracks.length - 1 ? guardEdit(h("button", {
      type: "button",
      class: "btn sm icon-btn",
      title: "Move down",
      onclick: async () => {
        await api("move_track", { rating_key: t.rating_key, to: idx + 1, slot: activeSlot });
        route(true);
      }
    }, "↓")) : null;

    const removeBtn = guardEdit(h("button", {
      type: "button",
      class: "btn sm icon-btn danger",
      title: "Remove track",
      onclick: async () => {
        await api("remove_track", { rating_key: t.rating_key, slot: activeSlot });
        route(true);
      }
    }, "✕"));

    const badges = [];
    if (t.is_sonic_bridge || t.is_bridge || t.bridge_type) {
      const opts = Array.isArray(t.bridge_options) ? t.bridge_options : [];
      const tip = formatBridgeChoices(opts);
      badges.push(h("span", { class: "chip sm accent", title: tip }, opts.length ? `✦ Bridge (${opts.length})` : "✦ Bridge"));
    }
    if (t.is_shared_pick) badges.push(h("span", { class: "chip sm ok" }, "★ Shared"));
    if (typeof t.loudness_delta_db === "number") {
      const sign = t.loudness_delta_db >= 0 ? "+" : "";
      badges.push(h("span", { class: "chip sm" }, `${sign}${t.loudness_delta_db.toFixed(1)} dB`));
    }

    return h("div", { class: "list-row track-review-row", style: "align-items:center;padding:8px 10px;border-bottom:1px solid var(--line)" },
      h("span", { class: "muted small", style: "font-family:monospace;width:24px" }, `${idx + 1}.`),
      h("div", { class: "info", style: "flex:1;min-width:0;margin:0 10px" },
        h("div", { class: "row", style: "gap:6px;align-items:center" },
          h("span", { class: "t", style: "font-weight:600;font-size:0.88rem" }, t.title),
          ...badges
        ),
        h("div", { class: "muted small" }, [t.artist, t.album].filter(Boolean).join(" — "))
      ),
      h("div", { class: "row", style: "gap:6px;align-items:center;flex-shrink:0" },
        h("span", { class: "muted small", style: "margin-right:6px" }, fmtMin(t.duration_ms)),
        swapBtn,
        upBtn,
        downBtn,
        removeBtn
      )
    );
  });

  const storyCard = renderStoryCard(staged.curation_provenance || staged.provenance, title);
  const hevyAudit = renderHevyAuditCard(staged);

  return h("div", { class: "preview-view" },
    shootoutComparison,
    h("div", { class: "card header-card", style: "margin-bottom:12px" },
      h("div", { class: "row", style: "gap:14px;align-items:flex-start" },
        coverImg,
        h("div", { style: "flex:1;min-width:0" },
          h("div", { class: "row between" },
            h("span", { class: "chip sm accent" }, model),
            h("span", { class: "muted small" }, `${tracks.length} tracks · ${fmtMin(tracks.reduce((a, t) => a + (t.duration_ms || 0), 0))}`)
          ),
          h("h1", { style: "margin:4px 0 6px;font-size:1.25rem;overflow-wrap:anywhere" }, title),
          rationale ? h("p", { class: "muted small", style: "margin:0" }, rationale) : null
        )
      ),
      arcChart,
      toolbar,
      renderStagedRefineBar(isLocalOnline, () => route(true)),
      progressWrap
    ),
    hevyAudit,
    storyCard,
    h("div", { class: "card tracks-card" },
      h("h3", { style: "margin-bottom:10px;font-size:0.95rem" }, `Track Sequence (${tracks.length})`),
      ...trackItems
    )
  );
}
