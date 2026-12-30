import { h, $, api, actionBtn, toast, route, fmtTs } from "../ui/dom.js";
import { canEdit, gateEditBtn, READ_ONLY_HINT } from "../ui/permissions.js";
import { runJobStreaming, watchJob, curationProgressStrip, progressBlock } from "../ui/progress.js";
import { runningAnyJob } from "../ui/jobs_indicator.js";
import { sparkline } from "../ui/charts.js";
import { publishAuditCard } from "./status_audit.js";
import { settingCard } from "../ui/settings_kit.js";
import { renderWeeklyDigestCard } from "../ui/local_llm_tools.js";

function serverCard(title, stats, isPrimary, accentColor = "var(--accent)") {
  if (!stats) return null;
  const tracks = stats.total_tracks ?? stats.tracks ?? 0;
  const artists = stats.total_artists ?? stats.artists ?? 0;
  const albums = stats.total_albums ?? stats.albums ?? 0;
  const sonicTracks = stats.sonic_tracks ?? 0;
  const coverage = stats.sonic_coverage_pct ?? (tracks > 0 ? Math.round((sonicTracks / tracks) * 100) : 0);
  const genrePct = stats.genre_coverage_pct ?? stats.track_genre_coverage_pct ?? null;
  const rated = stats.rated_tracks ?? null;
  const starred = stats.starred_tracks ?? null;

  const spark = stats.recent_growth ? sparkline(stats.recent_growth, 100, 24, accentColor) : null;

  const chips = [
    h("span", { class: "chip sm" }, `${coverage}% sonic`),
    genrePct != null ? h("span", { class: "chip sm" }, `${genrePct}% genre`) : null,
    rated != null ? h("span", { class: "chip sm ok" }, `★ ${rated.toLocaleString()} rated`) : null,
    starred != null ? h("span", { class: "chip sm accent" }, `♥ ${starred.toLocaleString()} starred`) : null,
  ].filter(Boolean);

  return h("div", { class: "card telemetry-card" },
    h("div", { class: "row between" },
      h("h2", {}, title),
      isPrimary ? h("span", { class: "chip accent sm" }, "Primary Library") : null
    ),
    h("div", { class: "grid two", style: "margin-top:12px" },
      h("div", {},
        h("div", { class: "stat-value" }, tracks.toLocaleString()),
        h("span", { class: "muted small" }, `${artists.toLocaleString()} artists · ${albums.toLocaleString()} albums`)
      ),
      h("div", { style: "display:flex;flex-direction:column;align-items:flex-end;justify-content:center;gap:4px" },
        spark,
        h("div", { class: "row", style: "gap:4px;flex-wrap:wrap;justify-content:flex-end" }, ...chips)
      )
    )
  );
}

export async function renderStatusView() {
  const [sRes, uRes, jRes, auditRes, digestRes] = await Promise.all([
    api("status"), api("ai_usage"), api("jobs", undefined, { bypassCache: true }),
    api("publish-audit").catch(() => ({ entries: [] })), api("weekly_digest", {}).catch(() => null),
  ]);

  const s = sRes.status || sRes || {};
  const usage = (uRes && uRes.ai_usage) || s.ai_usage || {};
  const activeSource = s.library_source || "plex";

  // 1. Server Telemetry Cards
  const plexStats = s.plex_library_stats || s.library_stats;
  const naviStats = s.navidrome_library_stats || s.navidrome_stats;
  const jellyStats = s.jellyfin_library_stats;

  const serverCards = [
    serverCard("Plex Media Server", plexStats, activeSource === "plex", "var(--warn)"),
    serverCard("Navidrome", naviStats, activeSource === "navidrome", "var(--accent2)"),
    serverCard("Jellyfin", jellyStats, activeSource === "jellyfin", "var(--accent)")
  ].filter(Boolean);

  // 2. Publish Toggles
  const toggles = [
    ["plex", "Plex", s.push_to_plex],
    ["navidrome", "Navidrome", s.push_to_navidrome],
    ["jellyfin", "Jellyfin", s.push_to_jellyfin]
  ];

  const toggleRows = toggles.map(([target, label, isOn]) => {
    return h("div", { class: "row between", style: "padding:8px 0" },
      h("div", { class: "row", style: "gap:8px" },
        h("span", { style: "font-weight:500" }, label),
        h("span", { class: `chip sm ${isOn ? "ok" : ""}` }, isOn ? "Publishing Active" : "Disabled")
      ),
      gateEditBtn(actionBtn(isOn ? "Disable Push" : "Enable Push", "sm", async () => {
        const r = await api("toggle_push", { target, state: isOn ? "off" : "on" });
        toast(r.success ? `${label} publish ${isOn ? "disabled" : "enabled"}` : (r.error || "Failed"));
        route(true);
      }))
    );
  });

  const publishCard = settingCard({
    icon: "library",
    accent: "#34c759",
    title: "Automatic Playlist Publishing",
    subtitle: "Control which media servers receive AI and Flow playlists.",
    children: toggleRows,
  });

  // 3. AI Usage & Budget Card
  const todayReqs = usage.today_requests ?? 0;
  const dailyLimit = usage.daily_limit ?? 100;
  const days30Reqs = usage.days30_requests ?? 0;
  const rawCost = usage.days30_cost_usd ?? usage.today_cost_usd ?? usage.estimated_cost_usd;
  const cost = rawCost != null ? `$${Number(rawCost).toFixed(3)}` : (usage.cost || "Standard Tier");
  const pct = Math.min(100, Math.round((todayReqs / (dailyLimit || 1)) * 100));

  const aiCard = h("div", { class: "card" },
    h("div", { class: "row between" },
      h("h2", {}, "AI Curation Usage & Rate Limits"),
      h("span", { class: "chip sm accent" }, `${s.ai_provider || "Gemini"} · Partner: ${s.ai_shootout_partner || "Anthropic"}`)
    ),
    h("div", { class: "grid three", style: "margin-top:12px" },
      h("div", {},
        h("div", { class: "stat-value" }, `${todayReqs} / ${dailyLimit}`),
        h("span", { class: "muted small" }, `Today's requests (${pct}% limit)`)
      ),
      h("div", {},
        h("div", { class: "stat-value" }, `${days30Reqs}`),
        h("span", { class: "muted small" }, "Last 30 days requests")
      ),
      h("div", {},
        h("div", { class: "stat-value sm" }, cost),
        h("span", { class: "muted small" }, "Estimated compute / token budget")
      )
    ),
    (usage.days30_local_requests > 0 || usage.today_local_requests > 0)
      ? h("div", { class: "muted small", style: "margin-top:10px" },
          `Local LLM: ${usage.today_local_requests || 0} reqs today · ${usage.days30_local_requests || 0} (30d) · ${((usage.days30_local_tokens || 0) / 1000).toFixed(1)}k tok · $0`)
      : null
  );

function formatStars(stars) {
  const n = Number(stars || 0);
  if (n <= 0) return "Clear";
  return `${Number.isInteger(n) ? n : n.toFixed(1)}★`;
}

function ratingsSyncCard(s) {
  const rs = s.ratings_sync_status || {};
  const enabled = rs.sync_enabled ?? s.enable_ratings_sync ?? true;
  const prog = progressBlock();
  const previewSlot = h("div", { style: "margin-top:10px" });
  let preview = null;
  let busy = false;

  const resolveConflict = async (c, winner) => {
    busy = true;
    renderDetails();
    try {
      const r = await api("ratings_resolve_conflict", {
        winner,
        title: c.title || "Untitled",
        artist: c.artist || "",
        rating_key: c.rating_key || undefined,
        nav_id: c.nav_id || undefined,
        plex: c.plex,
        navidrome_stars: c.navidrome_stars,
      });
      if (!r || !r.success) {
        toast((r && r.error) || "Failed to resolve conflict");
        return;
      }
      if (Array.isArray(r.remaining_conflicts)) rs.last_conflicts = r.remaining_conflicts;
      if (preview && Array.isArray(preview.conflicts)) {
        preview.conflicts = preview.conflicts.filter((x) =>
          (c.rating_key && x.rating_key) ? x.rating_key !== c.rating_key : !(x.title === c.title && x.artist === c.artist)
        );
      }
      toast(`Kept ${winner === "plex" ? "Plex" : "Navidrome"} rating for "${c.title}"`);
    } finally {
      busy = false;
      renderDetails();
    }
  };

  const conflictRow = (c) => {
    const keepPlex = actionBtn("Keep Plex", "sm", () => resolveConflict(c, "plex"), { disabled: busy || !canEdit() });
    const keepNav = actionBtn("Keep Nav", "sm", () => resolveConflict(c, "navidrome"), { disabled: busy || !canEdit() });
    if (!canEdit()) { keepPlex.title = READ_ONLY_HINT; keepNav.title = READ_ONLY_HINT; }
    return h("div", { class: "list-row" },
      h("div", { class: "row between", style: "gap:8px;flex-wrap:wrap" },
        h("span", { class: "small" }, c.artist ? `${c.artist} — ${c.title}` : (c.title || "Untitled")),
        h("div", { class: "row", style: "gap:6px;align-items:center" },
          h("span", { class: "chip sm warn" }, `Plex ${formatStars((c.plex || 0) / 2)} · Nav ${c.navidrome_stars || 0}★`),
          keepPlex,
          keepNav
        )
      )
    );
  };

  const ambiguousRow = (a) => h("div", { class: "list-row" },
    h("div", { class: "row between", style: "gap:8px" },
      h("span", { class: "small" }, a.artist ? `${a.artist} — ${a.title}` : (a.title || "Untitled")),
      h("span", { class: "muted small" }, `${a.navidrome_stars || 0}★`)
    ),
    a.plex_title ? h("div", { class: "muted small", style: "font-size:0.75rem" },
      `Closest Plex hit: ${a.plex_artist ? `${a.plex_artist} — ${a.plex_title}` : a.plex_title}`) : null
  );

  const changeRow = (c) => h("div", { class: "list-row" },
    h("div", { class: "row between", style: "gap:8px" },
      h("div", { class: "row", style: "gap:8px;min-width:0" },
        h("span", { class: "chip sm accent" }, c.direction === "to_plex" ? "→ Plex" : "→ Navidrome"),
        h("span", { class: "small", style: "overflow:hidden;text-overflow:ellipsis;white-space:nowrap" },
          c.artist ? `${c.artist} — ${c.title}` : (c.title || "Untitled"))
      ),
      h("span", { class: `chip sm ${Number(c.stars || 0) <= 0 ? "warn" : "ok"}` }, formatStars(c.stars))
    )
  );

  const renderDetails = () => {
    const conflicts = (preview ? preview.conflicts : rs.last_conflicts) || [];
    const ambiguous = (preview ? preview.ambiguous_items : rs.last_ambiguous) || [];
    const counts = preview ? {
      unmatched: preview.unmatched_skipped || 0,
      clears_blocked: preview.clears_blocked || 0,
    } : (rs.last_counts || {});
    const blocks = [];

    if (preview) {
      const changes = preview.changes || [];
      const pending = (preview.plex_to_navidrome_updated || 0) + (preview.navidrome_to_plex_updated || 0);
      blocks.push(h("div", { class: "card", style: "margin:0 0 10px;padding:10px;border:1px solid var(--accent)" },
        h("div", { class: "row between", style: "gap:8px;flex-wrap:wrap" },
          h("div", {},
            h("span", { class: "chip sm accent" }, "Preview (nothing written)"),
            h("div", { class: "muted small", style: "margin-top:4px" }, preview.summary || "")
          ),
          h("div", { class: "row", style: "gap:6px" },
            actionBtn("Dismiss", "sm", () => { preview = null; renderDetails(); }),
            actionBtn("Apply Changes", "sm primary", () => runSync(false), { disabled: busy || pending === 0 })
          )
        ),
        changes.length
          ? h("div", { style: "max-height:220px;overflow-y:auto;margin-top:8px" }, ...changes.map(changeRow))
          : h("p", { class: "muted small", style: "margin:8px 0 0" }, "No pending rating writes — both libraries agree.")
      ));
    }

    if (conflicts.length) {
      blocks.push(h("details", { style: "margin-top:6px" },
        h("summary", { class: "small", style: "cursor:pointer;font-weight:600" }, `Conflicts (${conflicts.length})`),
        h("p", { class: "muted small", style: "margin:4px 0" },
          "Both Plex and Navidrome already have different ratings without a shared baseline; resolve manually."),
        h("div", { style: "max-height:180px;overflow-y:auto" }, ...conflicts.map(conflictRow))
      ));
    }

    if (ambiguous.length) {
      blocks.push(h("details", { style: "margin-top:6px" },
        h("summary", { class: "small", style: "cursor:pointer;font-weight:600" }, `Skipped — No Exact Match (${ambiguous.length})`),
        h("p", { class: "muted small", style: "margin:4px 0" },
          "Navidrome-only rated tracks skipped because the Plex hit differed in title, artist, album, or duration."),
        h("div", { style: "max-height:180px;overflow-y:auto" }, ...ambiguous.map(ambiguousRow))
      ));
    }

    const notes = [];
    if (counts.unmatched) notes.push(`${counts.unmatched} unmatched`);
    if (counts.clears_blocked) notes.push(`${counts.clears_blocked} clears held back by safety guard`);
    if (notes.length) blocks.push(h("div", { class: "muted small", style: "margin-top:6px" }, notes.join(" · ")));

    previewSlot.replaceChildren(...blocks);
  };

  const runSync = async (dryRun) => {
    if (busy) return;
    busy = true;
    prog.hidden = false;
    prog.update({ progress: { phase: dryRun ? "Previewing" : "Syncing", message: "Comparing Plex and Navidrome ratings…", pct: null } });
    const res = await runJobStreaming("ratings_sync", { dry_run: dryRun }, prog);
    busy = false;
    prog.hidden = true;
    if (!res || res.success === false) {
      toast((res && res.error) || "Ratings sync failed");
      return;
    }
    if (dryRun) {
      preview = res;
      renderDetails();
      toast("Ratings preview ready");
    } else {
      preview = null;
      toast("Ratings sync complete");
      route();
    }
  };

  renderDetails();
  return h("div", { class: "card" },
    h("div", { class: "row between", style: "gap:8px;flex-wrap:wrap" },
      h("div", {},
        h("div", { class: "row", style: "gap:8px;align-items:center" },
          h("h2", { style: "margin:0" }, "Bidirectional Ratings Sync"),
          h("span", { class: `chip sm ${enabled ? "ok" : ""}` }, enabled ? "Auto-sync On" : "Paused")
        ),
        h("div", { class: "muted small", style: "margin-top:4px" }, rs.last_sync_summary || "Ready to sync")
      ),
      h("div", { class: "row", style: "gap:6px" },
        actionBtn("Preview Changes", "sm", () => runSync(true)),
        actionBtn("Sync Ratings Now", "sm primary", () => runSync(false))
      )
    ),
    h("div", { class: "row", style: "gap:14px;flex-wrap:wrap;margin-top:8px" },
      h("span", { class: "muted small" }, `Plex rated: ${(rs.plex_rated_count || 0).toLocaleString()} ★`),
      h("span", { class: "muted small" }, `Navidrome rated: ${(rs.navidrome_rated_count || 0).toLocaleString()} ★`),
      h("span", { class: "muted small" }, `Navidrome starred: ${(rs.navidrome_starred_count || 0).toLocaleString()} ♥`)
    ),
    prog,
    previewSlot
  );
}

// 4. Library & Integration Sync Tools
  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:14px" });
  const strip = curationProgressStrip(progressWrap);
  runningAnyJob(["library_sync", "jellyfin_sync", "ratings_sync", "oura_sync", "whoop_sync"]).then(async (job) => {
    if (!job) return;
    strip.start();
    try {
      const res = await watchJob(job.id, strip);
      if (res.success && location.hash.startsWith("#status")) {
        toast("Sync completed");
        route(true);
      }
    } finally {
      strip.stop();
    }
  });

  const runTool = async (action, params, label) => {
    strip.update({ progress: { phase: "Starting", message: `Executing ${label}…`, pct: null } });
    try {
      const res = await runJobStreaming(action, params, strip);
      toast(res.success ? `${label} completed` : (res.error || `${label} failed`));
      if (res.success) route(true);
    } finally {
      strip.stop();
    }
  };

  const toolsCard = settingCard({
    icon: "sliders",
    accent: "#0a84ff",
    title: "Sync & Maintenance Tools",
    subtitle: "Trigger library, biometric, and graph sync tasks on demand.",
    children: [
      h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" },
        actionBtn("Sync Primary Library", "sm", () => runTool("library_sync", {}, "Library Sync")),
        actionBtn("Full Library Re-Scan", "sm", () => {
          if (!confirm("Re-index all audio tracks and tags? This can take several minutes.")) return;
          runTool("library_sync", { full: true }, "Full Re-scan");
        }),
        actionBtn("Sync Jellyfin", "sm", () => runTool("jellyfin_sync", {}, "Jellyfin Sync")),
        actionBtn("Sync Oura Biometrics", "sm", () => runTool("oura_sync", {}, "Oura Sync")),
        s.whoop_configured ? actionBtn("Sync WHOOP", "sm", () => runTool("whoop_sync", {}, "WHOOP Sync")) : null,
        actionBtn("Sync Artist Graph", "sm", () => runTool("artist_graph_sync", {}, "Artist Graph Sync")),
        actionBtn("Daily Pulse Check", "sm", async () => {
          const r = await api("daily_pulse_check", {});
          toast(r && r.success ? `Daily Pulse Check: ${r.action || "done"}` : ((r && r.error) || "Check failed"));
          if (r && r.success) route(true);
        })
      ),
      progressWrap,
    ],
  });

  // 5. Recent Jobs
  const jobs = jRes.jobs || [];
  const jobRows = jobs.length ? jobs.slice(0, 15).map((x) => {
    const isRunning = x.status === "running";
    const chipCls = isRunning ? "accent" : x.ok ? "ok" : "bad";
    const phase = isRunning ? (x.progress.phase || "Running") : x.ok ? "Done" : "Failed";
    const detail = isRunning ? (x.progress.message || "") : (x.error || fmtTs(new Date((x.finished || x.started) * 1000).toISOString()));

    return h("div", { class: "list-row" },
      h("div", { class: "info" },
        h("div", { class: "row between" },
          h("div", { class: "t" }, x.action.replace(/_/g, " ")),
          h("span", { class: `chip sm ${chipCls}` }, phase)
        ),
        h("div", { class: "muted small" }, detail)
      )
    );
  }) : [h("p", { class: "muted small" }, "No background jobs recorded.")];

  const jobsCard = settingCard({
    icon: "settings-status", accent: "#a855f7", title: `Recent Tasks & Jobs (${jobs.length})`,
    subtitle: "Background sync and curation history.", children: jobRows,
  });

  const digestSlot = h("div", {}, renderWeeklyDigestCard(digestRes, (fresh) => digestSlot.replaceChildren(renderWeeklyDigestCard(fresh, () => route()))));
  return h("div", { class: "settings-stack" }, h("div", { class: "grid two" }, ...serverCards), digestSlot, publishCard, ratingsSyncCard(s), aiCard, toolsCard, jobsCard, publishAuditCard(auditRes));
}
