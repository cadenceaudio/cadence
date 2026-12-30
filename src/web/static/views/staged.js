import { h, actionBtn, fmtMin, $, downloadM3u, playlistExportControl } from "../ui/dom.js";
import { canEdit, gateEditBtn, READ_ONLY_HINT } from "../ui/permissions.js";
import { svgArcChart } from "../ui/charts.js";
import { getCoverArtUrl, extractDominantColor } from "../ui/art_client.js";
import { curationProgressStrip, runJob, watchJob } from "../ui/progress.js";
import { runningJob } from "../ui/jobs_indicator.js";
import { toast } from "../ui/toast.js";
import { api, route } from "../app.js";

export async function stagedView() {
  const [p, st] = await Promise.all([
    api("pending"),
    api("status").catch(() => ({}))
  ]);
  if (!p.has_pending) {
    return h("div", { class: "card empty-state" },
      h("div", { class: "empty-icon" }, "♫"),
      h("h2", {}, "Nothing staged right now"),
      h("p", { class: "muted" }, "Curate an AI playlist or trigger today's Flow to review and master here."),
      h("div", { class: "row", style: "margin-top:14px" },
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

  const tracks = (activeSlot === "B" && candB.tracks) ? candB.tracks : (staged.tracks || candA.tracks || []);
  const title = (activeSlot === "B" && candB.playlist_title) ? candB.playlist_title : (staged.title || candA.playlist_title || "Staged Mix");
  const model = (activeSlot === "B" && candB.model_id) ? candB.model_id : (staged.model || candA.model_id || "Continuum AI");
  const rationale = (activeSlot === "B" && candB.rationale) ? candB.rationale : (staged.rationale || candA.rationale || "");
  const judge = staged.judge_rationale || staged.comparison_summary || staged.judge_evaluation?.judge_rationale || staged.judge_review || staged.shootout_review || candA.judge_review;

  // Cover art header thumbnail with dynamic ambient accent
  const coverImg = h("img", { class: "staged-cover-img", alt: "Cover Art" });
  if (tracks.length > 0 && tracks[0].rating_key) {
    getCoverArtUrl(tracks[0].rating_key, 400).then((url) => {
      if (url) {
        coverImg.src = url;
        coverImg.onload = () => extractDominantColor(coverImg);
      } else {
        coverImg.src = "/icon-192.png";
      }
    });
  } else {
    coverImg.src = "/icon-192.png";
  }

  // Energy & Loudness narrative arc
  const arcChart = svgArcChart(tracks);

  // A/B Shootout Review Banner (if dual candidates present)
  let shootoutBanner = null;
  if (hasDual) {
    const slotAActive = activeSlot === "A";
    shootoutBanner = h("div", { class: "card ab-shootout-banner" },
      h("div", { class: "row between" },
        h("div", { class: "ab-toggle-group" },
          gateEditBtn(h("button", {
            type: "button",
            class: `ab-slot-btn ${slotAActive ? "active" : ""}`,
            onclick: async () => {
              if (!slotAActive) {
                await api("swap_pending", {});
                route();
              }
            },
          }, `Candidate A (${candA.model_id || "Gemini"})`)),
          gateEditBtn(h("button", {
            type: "button",
            class: `ab-slot-btn ${!slotAActive ? "active" : ""}`,
            onclick: async () => {
              if (slotAActive) {
                await api("swap_pending", {});
                route();
              }
            },
          }, `Candidate B (${candB.model_id || candB.model || "ChatGPT"})`))
        ),
        h("span", { class: "chip accent" }, `Active: Candidate ${activeSlot}`)
      ),
      judge ? h("details", { class: "judge-rationale-details", open: true },
        h("summary", { class: "judge-summary-title" }, "⚖ Unbiased AI Judge Rationale"),
        h("p", { class: "muted small judge-text" }, judge)
      ) : null
    );
  }

  // Publishing targets & action buttons
  const progress = curationProgressStrip();
  runningJob("push").then(async (job) => {
    if (!job) return;
    progress.start();
    try {
      const r = await watchJob(job.id, progress.update);
      if (r.success && location.hash.startsWith("#staged")) {
        toast("Playlist published successfully!");
        route();
      }
    } finally {
      progress.stop();
    }
  });
  const pushBtn = actionBtn("Publish to Library", "primary lg", async () => {
    progress.start();
    const r = await runJob("push", { target: "plex" }, progress.update);
    progress.stop();
    if (r.success) {
      toast("Playlist published successfully!");
      route();
    } else {
      toast(r.error || "Publish failed");
    }
  });

  const pushBothBtn = hasDual ? actionBtn("Publish Both (A & B)", "sm", async () => {
    progress.start();
    const r = await runJob("push", { target: "both" }, progress.update);
    progress.stop();
    if (r.success) {
      toast("Both candidates published!");
      route();
    } else {
      toast(r.error || "Failed");
    }
  }) : null;

  const pushJfBtn = (st && st.enable_jellyfin && st.jellyfin_configured) ? actionBtn("Push Jellyfin", "sm", async () => {
    progress.start();
    const r = await runJob("push", { target: "jellyfin" }, progress.update);
    progress.stop();
    if (r.success) {
      toast("Pushed to Jellyfin!");
      route();
    } else {
      toast(r.error || "Failed");
    }
  }) : null;

  const pushNaviBtn = (st && st.enable_navidrome && st.navidrome_configured) ? actionBtn("Push Navidrome", "sm", async () => {
    progress.start();
    const r = await runJob("push", { target: "navidrome" }, progress.update);
    progress.stop();
    if (r.success) {
      toast("Pushed to Navidrome!");
      route();
    } else {
      toast(r.error || "Failed");
    }
  }) : null;

  const parkBtn = actionBtn("Park in Queue", "sm", async () => {
    const r = await api("queue_park", {});
    toast(r.success ? "Parked in queue" : (r.error || "Failed"));
    route();
  });
  if (!canEdit()) { parkBtn.disabled = true; parkBtn.title = READ_ONLY_HINT; }

  const exportControl = playlistExportControl({
    target: "staged",
    title,
    isPlaylisty: Boolean(st && st.enable_playlisty),
    onDone: route
  });

  const discardBtn = actionBtn("Discard", "sm danger", async () => {
    if (!confirm("Discard this staged playlist?")) return;
    const r = await api("clear_pending", {});
    toast(r.success ? "Staged mix cleared" : (r.error || "Failed"));
    route();
  });
  if (!canEdit()) { discardBtn.disabled = true; discardBtn.title = READ_ONLY_HINT; }

  // Render tracks with drag-and-drop & in-line badges
  const trackListEl = h("div", { class: "staged-tracks-list" });

  let draggedIdx = null;

  const renderTracks = () => {
    trackListEl.replaceChildren(
      ...tracks.map((t, idx) => {
        const row = h("div", {
          class: "track staged-track-row",
          draggable: canEdit() ? "true" : "false",
          "data-idx": String(idx),
          ondragstart: (e) => {
            if (!canEdit()) return;
            draggedIdx = idx;
            e.dataTransfer.effectAllowed = "move";
            row.classList.add("dragging");
          },
          ondragend: () => {
            draggedIdx = null;
            row.classList.remove("dragging");
          },
          ondragover: (e) => {
            if (!canEdit()) return;
            e.preventDefault();
            e.dataTransfer.dropEffect = "move";
            row.classList.add("drag-over");
          },
          ondragleave: () => {
            row.classList.remove("drag-over");
          },
          ondrop: async (e) => {
            e.preventDefault();
            row.classList.remove("drag-over");
            if (!canEdit()) return;
            if (draggedIdx !== null && draggedIdx !== idx) {
              const movingKey = tracks[draggedIdx].rating_key;
              await api("move_track", { rating_key: movingKey, to: idx, slot: activeSlot });
              route();
            }
          },
        });

        // Badges: bridge, loudness delta, shared-pick
        const badges = [];
        if (t.is_sonic_bridge || t.is_bridge || t.bridge_type) {
          const opts = Array.isArray(t.bridge_options) ? t.bridge_options : [];
          const names = { plex: "Plex", audiomuse: "AudioMuse", "plex+audiomuse": "Plex + AudioMuse" };
          const tip = opts.length
            ? "Bridge options weighed (lower is smoother):\n" + opts.map((o) =>
              `${o.chosen ? "✓" : "•"} ${names[o.provider] || o.provider || "Engine"}: ${o.title || "Track"} - ${o.artist || "Artist"}${typeof o.score === "number" ? ` (${o.score.toFixed(1)})` : ""}`
            ).join("\n")
            : "Sonic Bridge Transition";
          badges.push(h("span", { class: "pill badge-bridge", title: tip }, opts.length ? `✦ Bridge (${opts.length})` : "✦ Bridge"));
        }
        if (t.is_shared_pick) {
          badges.push(h("span", { class: "pill badge-shared", title: "Shared Pick across models" }, "★ Pick"));
        }
        if (typeof t.loudness_delta_db === "number") {
          const sign = t.loudness_delta_db >= 0 ? "+" : "";
          badges.push(h("span", { class: "pill badge-loudness" }, `${sign}${t.loudness_delta_db.toFixed(1)} dB`));
        }

        // Star rating widget (0..5 stars)
        const currentStars = Math.round((t.user_rating || 0) / 2);
        const starEl = h("span", { class: "track-stars", "aria-label": `Rating: ${currentStars} stars` });
        for (let s = 1; s <= 5; s++) {
          const starBtn = h("button", {
            type: "button",
            class: `star-btn ${s <= currentStars ? "filled" : ""}`,
            title: `Rate ${s} stars`,
            onclick: async () => {
              const newRating = s * 2;
              await api("rate_track", { rating_key: t.rating_key, rating: newRating });
              t.user_rating = newRating;
              renderTracks();
              toast(`Rated ${s} stars`);
            },
          }, "★");
          starEl.append(starBtn);
        }

        const info = h("div", { class: "info" },
          h("div", { class: "t-row" },
            h("span", { class: "t" }, t.title),
            ...badges
          ),
          h("div", { class: "muted small" }, [t.artist, t.album].filter(Boolean).join(" — ")),
          t.reason ? h("details", { class: "why" }, h("summary", {}, "Acoustic Rationale"), h("p", { class: "muted small" }, t.reason)) : null
        );

        const upBtn = idx > 0 ? h("button", {
          type: "button",
          class: "btn sm icon-btn",
          title: canEdit() ? "Move up" : READ_ONLY_HINT,
          disabled: !canEdit(),
          onclick: async () => {
            await api("move_track", { rating_key: t.rating_key, to: idx - 1, slot: activeSlot });
            route();
          },
        }, "↑") : null;

        const downBtn = idx < tracks.length - 1 ? h("button", {
          type: "button",
          class: "btn sm icon-btn",
          title: canEdit() ? "Move down" : READ_ONLY_HINT,
          disabled: !canEdit(),
          onclick: async () => {
            await api("move_track", { rating_key: t.rating_key, to: idx + 1, slot: activeSlot });
            route();
          },
        }, "↓") : null;

        const removeBtn = h("button", {
          type: "button",
          class: "btn sm icon-btn danger",
          title: canEdit() ? "Remove track" : READ_ONLY_HINT,
          disabled: !canEdit(),
          onclick: async () => {
            await api("remove_track", { rating_key: t.rating_key, slot: activeSlot });
            route();
          },
        }, "✕");

        row.append(
          h("div", { class: "idx drag-handle", title: "Drag to reorder" }, `⋮⋮ ${idx + 1}`),
          info,
          starEl,
          h("div", { class: "muted small dur" }, fmtMin(t.duration_ms)),
          h("div", { class: "row sm-gap track-actions" }, upBtn, downBtn, removeBtn)
        );
        return row;
      })
    );
  };

  renderTracks();

  return h("div", { class: "staged-view-container" },
    shootoutBanner,
    h("div", { class: "card staged-header-card" },
      h("div", { class: "staged-header-layout" },
        coverImg,
        h("div", { class: "staged-header-meta" },
          h("div", { class: "row between" },
            h("span", { class: "chip accent" }, model),
            h("span", { class: "muted small" }, `${tracks.length} tracks · ${fmtMin(tracks.reduce((acc, t) => acc + (t.duration_ms || 0), 0))}`)
          ),
          h("h1", { class: "staged-title" }, title),
          rationale ? h("p", { class: "staged-rationale muted" }, rationale) : null,
          h("div", { class: "staged-actions-row" },
            pushBtn,
            pushBothBtn,
            exportControl,
            actionBtn("Compare & Review ↗", "sm", () => { location.hash = "preview"; }),
            pushJfBtn,
            pushNaviBtn,
            parkBtn,
            discardBtn
          )
        )
      ),
      arcChart,
      progress
    ),
    h("div", { class: "card track-list-card" },
      h("h3", {}, "Mastered Track Sequence"),
      trackListEl
    )
  );
}

export { stagedView as renderStagedView };
