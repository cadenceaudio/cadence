import { h, api, actionBtn, toast, route, fmtTs } from "../../ui/dom.js";
import { canEdit, READ_ONLY_HINT } from "../../ui/permissions.js";
import { runJobStreaming, curationProgressStrip } from "../../ui/progress.js";
import { curationMethodInfoBtn } from "../../ui/settings_ctl.js";
import {
  settingCard, settingStatusChip, settingGrid, settingGridRow,
  settingSwitchControl, settingSelectControl, settingSegmented,
  settingTextControl, subTabBar, telemetryBar,
} from "../../ui/settings_kit.js";

const BRIDGE_MODES = [
  ["off", "Off"],
  ["subtle", "Subtle (Max 2)"],
  ["balanced", "Balanced (Max 3)"],
  ["expressive", "Expressive (Max 6)"],
  ["acoustic_flow", "Flow Reorder"],
];

const BRIDGE_METHODS = [
  ["similar", "Similar Tracks (AudioMuse / Local)"],
  ["plex_sonic", "Plex Sonic Similarity"],
  ["both", "Hybrid (AudioMuse + Plex Sonic)"],
  ["audiomuse_path", "AudioMuse Shortest Path"],
];

const OVERRIDE_METHODS = [["", "Inherit AI DJ"], ...BRIDGE_METHODS];

const CURATION_METHODS = [
  ["adaptive", "Adaptive (Default)"],
  ["sonic_chain", "Sonic Chain (AudioMuse + Plex)"],
  ["hyperbolic", "Deep Dynamics (LRA + Deep Cuts)"],
  ["album_vault", "Album Vault (Critics + Lossless)"],
  ["flow_instrumental", "Instrumental Flow (Zero Lyrics)"],
  ["external_radar", "External Radar (LB + Circadian)"],
  ["bass_showcase", "Bass Showcase (Sub + Punch)"],
  ["rotate", "AI Rotate"],
];

const REFRESH_OPTS = [["off", "Off"], ["weekly", "Weekly"], ["daily", "Daily"]];

let activeSubTab = "servers";

function syncButtons(action, strip, label) {
  const incBtn = actionBtn("Incremental Sync", "btn sm primary", async () => {
    toast(`Starting ${label} incremental sync…`);
    const r = await runJobStreaming(action, { full: false }, strip);
    toast(r.success ? `${label} synced` : (r.error || "Sync failed"));
    route(true);
  });
  const fullBtn = actionBtn("Full Re-Sync", "btn sm", async () => {
    if (!confirm(`Run a full ${label} re-sync? This re-reads the entire library.`)) return;
    toast(`Starting full ${label} re-sync…`);
    const r = await runJobStreaming(action, { full: true }, strip);
    toast(r.success ? `${label} full sync complete` : (r.error || "Full sync failed"));
    route(true);
  });
  return [incBtn, fullBtn];
}

function serverTelemetryFooter(epoch, extraText = "") {
  const parts = [];
  if (epoch && Number(epoch) > 0) parts.push(`Last sync: ${fmtTs(Number(epoch))}`);
  if (extraText) parts.push(extraText);
  return parts.length ? h("span", {}, parts.join(" · ")) : h("span", {}, "Synced state ready");
}

function mediaServersPane(st, cfg, progressWrap, strip) {
  const activeSource = st.library_source || "plex";
  const plexStats = st.plex_library_stats || st.library_stats || {};
  const naviStats = st.navidrome_library_stats || {};
  const naviLive = st.navidrome_stats || {};
  const jellyStats = st.jellyfin_library_stats || {};
  const pds = st.provider_data_summaries || {};
  const cards = [];

  if (st.enable_plex || st.plex_configured) {
    const isPrim = activeSource === "plex";
    cards.push(settingCard({
      icon: "settings-sources",
      accent: "#e5a00d",
      title: st.server_name || "Plex Media Server",
      subtitle: "Primary music library, Sonic Analysis neural embeddings, and playlist publishing.",
      actions: [
        isPrim ? h("span", { class: "chip sm accent" }, "Primary Source") : null,
        ...syncButtons("library_sync", strip, "Plex"),
      ],
      children: [
        settingGrid(
          settingGridRow("Server URL:", h("code", { class: "small" }, st.server_url || "Configured on host")),
          settingGridRow("Push Playlists:", settingSwitchControl("PUSH_TO_PLEX", cfg.PUSH_TO_PLEX, cfg), "Publish generated mixes directly to Plex.")
        ),
        telemetryBar([
          { label: "Tracks Indexed", value: (plexStats.total_tracks || 0).toLocaleString() },
          { label: "Rated Tracks", value: `${(plexStats.rated_tracks || 0).toLocaleString()} ★`, color: "var(--warn)" },
          { label: "Sonic Analyzed", value: `${plexStats.sonic_coverage_pct ?? 0}%`, color: "var(--ok)" },
          { label: "Genre Coverage", value: `${plexStats.track_genre_coverage_pct ?? plexStats.genre_coverage_pct ?? 0}%`, color: "#38bdf8" },
          { label: "Total Music", value: `${Math.round(plexStats.total_hours || 0)}h` },
        ], serverTelemetryFooter(st.watermark?.last_sync_epoch, pds.plex?.freshness || "")),
      ],
    }));
  }

  if (st.enable_navidrome || st.navidrome_configured) {
    const isPrim = activeSource === "navidrome";
    const rated = naviLive.rated_tracks ?? naviStats.rated_tracks ?? 0;
    const starred = naviLive.starred_tracks ?? 0;
    cards.push(settingCard({
      icon: "server",
      accent: "#38bdf8",
      title: "Navidrome (Subsonic API)",
      subtitle: "Self-hosted OpenSubsonic server, ratings telemetry, and playlist target.",
      actions: [
        isPrim ? h("span", { class: "chip sm accent" }, "Primary Source") : null,
        ...syncButtons("navidrome_sync", strip, "Navidrome"),
      ],
      children: [
        settingGrid(
          settingGridRow("Server URL:", h("code", { class: "small" }, st.navidrome_url || "Configured on host")),
          settingGridRow("Push Playlists:", settingSwitchControl("PUSH_TO_NAVIDROME", cfg.PUSH_TO_NAVIDROME, cfg), "Publish or mirror generated mixes to Navidrome.")
        ),
        telemetryBar([
          { label: "Tracks Indexed", value: (naviStats.total_tracks || naviLive.total_tracks || 0).toLocaleString() },
          { label: "Rated Tracks", value: `${rated.toLocaleString()} ★`, color: "var(--warn)" },
          { label: "Starred Tracks", value: `${starred.toLocaleString()} ♥`, color: "var(--bad)" },
          { label: "Genre Coverage", value: `${naviStats.genre_coverage_pct ?? 0}%`, color: "#38bdf8" },
          { label: "Sync Status", value: naviLive.connected ? (naviLive.stale ? "Cached" : "Online") : "Local DB", color: naviLive.connected ? "var(--ok)" : "var(--muted)" },
        ], serverTelemetryFooter(st.navidrome_watermark?.last_sync_epoch, naviLive.last_scan ? `Subsonic scan: ${naviLive.last_scan}` : (pds.navidrome?.freshness || ""))),
      ],
    }));
  }

  if (st.enable_jellyfin) {
    const isPrim = activeSource === "jellyfin";
    cards.push(settingCard({
      icon: "server",
      accent: "#a855f7",
      title: "Jellyfin Music Server",
      subtitle: "Jellyfin audio catalog sync and playlist target.",
      actions: [
        isPrim ? h("span", { class: "chip sm accent" }, "Primary Source") : null,
        ...syncButtons("jellyfin_sync", strip, "Jellyfin"),
      ],
      children: [
        settingGrid(
          settingGridRow("Server URL:", h("code", { class: "small" }, st.jellyfin_url || "Configured on host")),
          settingGridRow("Push Playlists:", settingSwitchControl("PUSH_TO_JELLYFIN", cfg.PUSH_TO_JELLYFIN, cfg))
        ),
        telemetryBar([
          { label: "Tracks Indexed", value: (jellyStats.total_tracks || 0).toLocaleString() },
          { label: "Rated Tracks", value: `${(jellyStats.rated_tracks || 0).toLocaleString()} ★`, color: "var(--warn)" },
          { label: "Genre Coverage", value: `${jellyStats.genre_coverage_pct ?? 0}%`, color: "#38bdf8" },
          { label: "Total Music", value: `${Math.round(jellyStats.total_hours || 0)}h` },
          { label: "Status", value: st.jellyfin_configured ? "Configured" : "Pending", color: "var(--ok)" },
        ], serverTelemetryFooter(st.jellyfin_watermark?.last_sync_epoch, pds.jellyfin?.freshness || "")),
      ],
    }));
  } else {
    cards.push(h("div", { class: "sc-collapsed-row" },
      h("div", { class: "row", style: "gap:10px" },
        h("span", { style: "font-weight:600" }, "Jellyfin Server"),
        h("span", { class: "chip sm" }, "Disabled")
      ),
      h("span", { class: "sc-help" }, "Enable Jellyfin on the host configuration to sync and push playlists.")
    ));
  }

  return [progressWrap, ...cards];
}

function graphsPane(st, cfg, progressWrap, strip) {
  const graphBtn = actionBtn("Sync Artist Graph", "btn sm primary", async () => {
    toast("Syncing artist similarity graph…");
    const r = await runJobStreaming("artist_graph_sync", {}, strip);
    toast(r.success ? "Artist graph updated" : (r.error || "Graph sync failed"));
    route(true);
  });

  const bridgesCard = settingCard({
    icon: "bridge",
    accent: "#38bdf8",
    title: "Sonic Bridges & Curation Acoustics",
    subtitle: "Control how AI DJ, Flow, and Fit weave smooth track-to-track transitions.",
    actions: settingStatusChip(true),
    children: [
      settingGrid(
        settingGridRow("Sonic Bridges:", settingSwitchControl("SONIC_BRIDGES_ENABLED", cfg.SONIC_BRIDGES_ENABLED, cfg), "Inserts sonic stepping-stone tracks between contrasting genres or tempos."),
        settingGridRow("Curation Method:", h("div", { class: "sc-control-line" }, settingSelectControl("CURATION_METHOD", CURATION_METHODS, cfg.CURATION_METHOD, cfg), curationMethodInfoBtn("ai")), "Default discovery and sequencing strategy for AI DJ mixes."),
        settingGridRow("Cohesion:", settingSegmented("CURATION_COHESION", [["loose", "Loose"], ["balanced", "Balanced"], ["tight", "Tight"]], cfg.CURATION_COHESION, cfg), "Tight keeps moods narrow; Loose allows wider stylistic exploration."),
        settingGridRow("Sonic Map:", settingSwitchControl("CURATION_SONIC_MAP", cfg.CURATION_SONIC_MAP, cfg), "Use acoustic embedding coordinates to order tracks smoothly."),
        settingGridRow("Bridge Method:", settingSelectControl("SONIC_BRIDGE_METHOD", BRIDGE_METHODS, cfg.SONIC_BRIDGE_METHOD, cfg)),
        settingGridRow("AI DJ Bridge Mode:", settingSelectControl("SONIC_BRIDGE_MODE", BRIDGE_MODES, cfg.SONIC_BRIDGE_MODE, cfg)),
        settingGridRow("Daily Bridge Mode:", settingSelectControl("DAILY_PULSE_BRIDGE_MODE", BRIDGE_MODES, cfg.DAILY_PULSE_BRIDGE_MODE, cfg)),
        settingGridRow("Daily Bridge Override:", settingSelectControl("DAILY_PULSE_BRIDGE_METHOD", OVERRIDE_METHODS, cfg.DAILY_PULSE_BRIDGE_METHOD, cfg)),
        settingGridRow("Fit Bridge Mode:", settingSelectControl("CADENCE_FIT_BRIDGE_MODE", BRIDGE_MODES, cfg.CADENCE_FIT_BRIDGE_MODE, cfg)),
        settingGridRow("Fit Bridge Override:", settingSelectControl("CADENCE_FIT_BRIDGE_METHOD", OVERRIDE_METHODS, cfg.CADENCE_FIT_BRIDGE_METHOD, cfg))
      ),
    ],
  });

  const am = st.audiomuse_status;
  const graphCard = settingCard({
    icon: "sparkles",
    accent: "#a855f7",
    title: "Sonic & Crowd Graphs",
    subtitle: "AudioMuse acoustic similarity status and artist crowd-graph sync.",
    actions: graphBtn,
    children: [
      settingGrid(
        settingGridRow("AudioMuse Engine:", h("span", { class: `chip sm ${am?.status === "ok" ? "ok" : ""}` }, am?.status === "ok" ? (am.is_scanning ? `Scanning (${am.progress_pct || 0}%)` : "Online") : "Offline / Unconfigured")),
        settingGridRow("Crowd & Artist Graph:", h("span", { class: "sc-help" }, "Refreshes external artist similarity edges used by Crate Digger and External Radar."))
      ),
    ],
  });

  return [progressWrap, bridgesCard, graphCard];
}

function routingPane(st, cfg, progressWrap, strip) {
  const syncRatingsBtn = actionBtn("Sync Ratings Now", "btn sm primary", async () => {
    toast("Running ratings sync…");
    const r = await runJobStreaming("ratings_sync", { dry_run: false }, strip);
    toast(r.success ? "Ratings sync complete" : (r.error || "Ratings sync failed"));
    route(true);
  });
  const dryBtn = actionBtn("Dry Run", "btn sm", async () => {
    const r = await runJobStreaming("ratings_sync", { dry_run: true }, strip);
    toast(r.success ? "Dry run complete — see Diagnostics for details" : (r.error || "Dry run failed"));
  });

  const targetsCard = settingCard({
    icon: "library",
    accent: "#34c759",
    title: "Publishing Targets & Ratings Sync",
    subtitle: "Choose where Continuum pushes playlists and keep star ratings synchronized.",
    actions: [syncRatingsBtn, dryBtn],
    children: [
      settingGrid(
        settingGridRow("Push to Plex:", settingSwitchControl("PUSH_TO_PLEX", cfg.PUSH_TO_PLEX, cfg)),
        settingGridRow("Push to Navidrome:", settingSwitchControl("PUSH_TO_NAVIDROME", cfg.PUSH_TO_NAVIDROME, cfg)),
        settingGridRow("Push to Jellyfin:", settingSwitchControl("PUSH_TO_JELLYFIN", cfg.PUSH_TO_JELLYFIN, cfg)),
        settingGridRow("Ratings Sync:", h("div", { class: "sc-control-line" }, settingSwitchControl("ENABLE_RATINGS_SYNC", cfg.ENABLE_RATINGS_SYNC, cfg), h("span", { class: "chip sm ok" }, st.ratings_sync_status?.status || "Ready")), "Bidirectionally reconciles track star ratings across enabled music servers.")
      ),
    ],
  });

  const picksMixesCard = settingCard({
    icon: "sliders",
    accent: "#0a84ff",
    title: "Picks & Personal Mixes Rules",
    subtitle: "Playlist sizing, retention, and automatic refresh schedules for Picks and Mixes.",
    actions: settingStatusChip(true),
    children: [
      settingGrid(
        settingGridRow("Picks Track Count:", settingTextControl("PICKS_TRACK_COUNT", cfg.PICKS_TRACK_COUNT, cfg, { type: "number", min: 25, max: 100 }), "Tracks included per Picks preview and published playlist (25–100)."),
        settingGridRow("Keep Published Picks:", settingTextControl("PICKS_KEEP", cfg.PICKS_KEEP, cfg, { type: "number", min: 1, max: 5 }), "Maximum [Continuum] - Picks playlists retained on each server (1–5)."),
        settingGridRow("Auto-Publish Top Pick:", settingSwitchControl("ENABLE_PICKS_AUTOPUBLISH", cfg.ENABLE_PICKS_AUTOPUBLISH, cfg), "Pushes today's #1 rotating pick once daily after your morning schedule time."),
        settingGridRow("Refresh Pushed Picks:", settingSelectControl("PICKS_REFRESH_PUSHED", REFRESH_OPTS, cfg.PICKS_REFRESH_PUSHED, cfg)),
        settingGridRow("Personal Mix Tracks:", settingTextControl("PERSONAL_MIX_TRACK_COUNT", cfg.PERSONAL_MIX_TRACK_COUNT, cfg, { type: "number", min: 25, max: 100 })),
        settingGridRow("Fresh Arrivals Order:", settingSelectControl("PERSONAL_MIX_FRESH_ORDER", [["added", "Date Added"], ["released", "Release Date"]], cfg.PERSONAL_MIX_FRESH_ORDER, cfg)),
        settingGridRow("Refresh Personal Mixes:", settingSelectControl("PERSONAL_MIX_REFRESH_PUSHED", REFRESH_OPTS, cfg.PERSONAL_MIX_REFRESH_PUSHED, cfg), "Sets the cadence for auto-sync mixes (Weekly when Off) and refreshes other pushed mixes."),
        settingGridRow("Auto-Sync Mixes:", h("div", { class: "row", style: "gap:14px" },
          h("label", { class: "row", style: "gap:6px;margin:0" }, settingSwitchControl("PERSONAL_MIX_AUTO_REDISCOVER", cfg.PERSONAL_MIX_AUTO_REDISCOVER, cfg), "Rediscover"),
          h("label", { class: "row", style: "gap:6px;margin:0" }, settingSwitchControl("PERSONAL_MIX_AUTO_DAILY_MIX", cfg.PERSONAL_MIX_AUTO_DAILY_MIX, cfg), "Daily Mix"),
          h("label", { class: "row", style: "gap:6px;margin:0" }, settingSwitchControl("PERSONAL_MIX_AUTO_ON_REPEAT", cfg.PERSONAL_MIX_AUTO_ON_REPEAT, cfg), "On Repeat"),
          h("label", { class: "row", style: "gap:6px;margin:0" }, settingSwitchControl("PERSONAL_MIX_AUTO_FRESH_ARRIVALS", cfg.PERSONAL_MIX_AUTO_FRESH_ARRIVALS, cfg), "Fresh Arrivals"),
          h("label", { class: "row", style: "gap:6px;margin:0" }, settingSwitchControl("PERSONAL_MIX_AUTO_BASS_BEATS", cfg.PERSONAL_MIX_AUTO_BASS_BEATS, cfg), "Bass & Beats")
        ), "Follows Refresh Personal Mixes cadence (Weekly by default; Daily Mix rotates weekly) after your morning schedule time.")
      ),
    ],
  });

  return [progressWrap, targetsCard, picksMixesCard];
}

export function renderSourcesSettings({ st, cfg }) {
  const wrap = h("div", { class: "settings-stack" });
  const content = h("div", { class: "settings-stack" });
  const progressWrap = h("div", { class: "progress-slot" });
  const strip = curationProgressStrip(progressWrap);

  const serverCount = [st.enable_plex || st.plex_configured, st.enable_navidrome || st.navidrome_configured, st.enable_jellyfin].filter(Boolean).length;
  const graphCount = (st.audiomuse_status?.status === "ok" ? 1 : 0) + 1;

  const paint = () => {
    const tabs = subTabBar([
      { id: "servers", label: "Media Servers", icon: "server", count: serverCount },
      { id: "graphs", label: "Sonic & Crowd Graphs", icon: "sparkles", count: graphCount },
      { id: "routing", label: "Routing & Sync Rules", icon: "sliders" },
    ], activeSubTab, (next) => { activeSubTab = next; paint(); });

    const bodyNodes = activeSubTab === "graphs" ? graphsPane(st, cfg, progressWrap, strip)
      : activeSubTab === "routing" ? routingPane(st, cfg, progressWrap, strip)
        : mediaServersPane(st, cfg, progressWrap, strip);

    content.replaceChildren(...bodyNodes);
    wrap.replaceChildren(tabs, content);
  };

  paint();
  return [wrap];
}
