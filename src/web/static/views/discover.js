import { h, $, api, actionBtn, toast, route, num, field, optionsEl } from "../ui/dom.js";
import { canEdit, READ_ONLY_HINT } from "../ui/permissions.js";
import { runJobStreaming, watchJob, curationProgressStrip } from "../ui/progress.js";
import { runningJob } from "../ui/jobs_indicator.js";
import { showSheet } from "../ui/sheet.js";
import { renderAskLibraryCard } from "../ui/local_llm_tools.js";
import {
  categoryColor, categoryTitle, curateArtistMix,
  collectDiscoveryStyles, matchesDiscoveryStyle, buildStyleSelect, buildStyleTagsRow,
} from "./discover_styles.js";

const handledJobs = new Set();  // module scope: survives re-renders of this view

export async function renderDiscoverView() {
  const [dRes, wRes, tRes, sRes] = await Promise.all([
    api("last_discoveries"),
    api("wishlist"),
    api("taste_profile"),
    api("status")
  ]);

  const disc = dRes || {};
  const wishlist = wRes.wishlist || [];
  const tp = (tRes && tRes.taste_profile) || {};
  const st = sRes.status || sRes || {};
  const wishedSet = new Set(wishlist.map((x) => (x.artist_name || "").toLowerCase()));

  const unownedList = disc.unowned_artists || [];
  const dormantList = disc.dormant_library_revisits || [];

  // Filter state
  let currentFilter = "all";

  const progressWrap = h("div", { class: "progress-slot", style: "margin-top:12px" });
  const strip = curationProgressStrip(progressWrap);

  const finishGraphSync = (res) => {
    if (res && res._jobId && handledJobs.has(res._jobId)) return;
    if (res && res._jobId) handledJobs.add(res._jobId);
    toast(res && res.success ? (res.message || "Similar graph synced") : ((res && res.error) || "Sync failed"));
    if (res && res.success && location.hash.startsWith("#discover")) route();
  };

  // 1. Header Card (Matching CrateDiggerStudioTab)
  const syncGraphBtn = actionBtn("Sync Similar Graph", "sm", async () => {
    syncGraphBtn.disabled = true;
    try {
      finishGraphSync(await runJobStreaming("artist_graph_sync", {}, strip));
    } finally { syncGraphBtn.disabled = false; strip.stop(); }
  });

  const headerCard = h("div", { class: "cd-header" },
    h("div", {},
      h("div", { class: "row", style: "gap:10px;flex-wrap:wrap" },
        h("b", { style: "font-size:1.05rem" }, "Crate Digger & Catalog Horizon"),
        h("span", { class: "chip accent sm" }, "Musicological Lineage & Re-Discovery"),
        tp.total_library_artists ? h("span", { class: "chip sm" }, `● ${tp.total_library_artists} library artists`) : null),
      h("p", { class: "muted small", style: "margin:4px 0 0" }, "Discover unowned artists, essential acclaimed albums, and dust off overlooked library gems")),
    syncGraphBtn
  );

  // 2. Parameter Bar Card
  // Pre-populated, alphabetized style picker (mirrors the Mac app's Style menu): the library's own
  // most-common genres/styles when known, else a small curated fallback. Capped well under 50 for coverage
  // without overwhelming the menu.
  const FALLBACK_STYLE_LENSES = [
    "Adult Alternative Pop/Rock", "Alternative Dance", "Alternative Pop/Rock", "Alternative/Indie Rock",
    "Club/Dance", "College Rock", "Contemporary Pop/Rock", "Dance-Pop", "Dance-Rock",
    "Electronica", "House", "Indie Electronic", "Indie Rock", "Pop", "Trip-Hop",
  ];
  const styleLensChoices = (tp.top_style_clusters && tp.top_style_clusters.length ? tp.top_style_clusters : FALLBACK_STYLE_LENSES)
    .slice().sort((a, b) => a.localeCompare(b));
  const lensSel = optionsEl([["All", "All Preferred Styles"], ...styleLensChoices.map((s) => [s, s])], "All");
  const lineageSel = optionsEl([
    ["all", "Balanced (All Angles)"],
    ["roots", "Ancestors & Roots"],
    ["contemporaries", "Missing Peers"],
    ["scions", "Modern Scions & Heirs"]
  ], "all");

  const unownedInput = num(14, 1, 40, 1);
  const dormantInput = num(4, 0, 20, 1);
  const appendInput = h("input", { type: "checkbox" });
  const hasResults = unownedList.length > 0 || dormantList.length > 0;
  const appendLabel = hasResults
    ? h("label", { class: "row", style: "gap:4px;font-size:0.8rem;cursor:pointer", title: "Merge new discoveries into the current view instead of replacing it" }, appendInput, "Add to View")
    : null;

  const digBtn = actionBtn("✨ Dig Crates (Discover)", "primary", async () => {
    const params = {
      unowned: parseInt(unownedInput.value, 10) || 14,
      dormant: parseInt(dormantInput.value, 10) || 4,
      lineage: lineageSel.value
    };
    if (lensSel.value !== "All") {
      params.style_lens = lensSel.value;
    }
    if (hasResults && appendInput.checked) {
      params.append = true;
    }

    digBtn.disabled = true;
    try {
      finishDig(await runJobStreaming("discover", params, strip));
    } finally { digBtn.disabled = false; strip.stop(); }
  });

  // The job runs on the server, so leaving this view doesn't stop it. Only refresh this view if it's
  // still the one on screen; otherwise the header pill shows it finished.
  const finishDig = (res) => {
    if (res._jobId && handledJobs.has(res._jobId)) return;  // a reopened view and the original both watch it
    if (res._jobId) handledJobs.add(res._jobId);
    toast(res.success ? "Crate digging completed!" : (res.error || "Discovery failed"));
    if (res.success && location.hash.startsWith("#discover")) route();
  };

  // Reopened mid-run (e.g. after switching sections): re-attach the progress strip to the running job.
  runningJob("discover").then(async (job) => {
    if (!job) return;
    digBtn.disabled = true;
    try {
      finishDig(await watchJob(job.id, strip));
    } finally { digBtn.disabled = false; strip.stop(); }
  });
  runningJob("artist_graph_sync").then(async (job) => {
    if (!job) return;
    syncGraphBtn.disabled = true;
    try {
      finishGraphSync(await watchJob(job.id, strip));
    } finally { syncGraphBtn.disabled = false; strip.stop(); }
  });

  const lab = (t, el) => h("label", { class: "cd-param" }, h("span", { class: "muted small" }, t), el);
  lensSel.style.minWidth = "180px";
  const lfmStatus = st.provider_data_summaries?.lastfm?.status;
  const lfmEnabled = typeof st.enable_lastfm === "boolean" ? st.enable_lastfm : (lfmStatus ? lfmStatus !== "disabled" : false);
  const intel = [
    ...(st.enable_plex && st.plex_configured ? ["Plex Similar Graph"] : []),
    ...(st.enable_navidrome && st.navidrome_configured ? ["Navidrome Catalog"] : []),
    ...(st.enable_jellyfin && st.jellyfin_configured ? ["Jellyfin Catalog"] : []),
    ...(st.audiomuse_status && st.audiomuse_status.available ? ["AudioMuse CLAP"] : []),
    ...(lfmEnabled ? ["Last.fm Graph"] : []),
    "ListenBrainz MBID",
  ];
  const digCard = h("div", { class: "card cd-bar" },
    h("div", { class: "cd-params" },
      h("span", { class: "section-header", style: "margin:0" }, "SEARCH & DISCOVERY PARAMETERS:"),
      lab("Style Lens", lensSel), lab("Lineage", lineageSel),
      lab("Beyond Library #", unownedInput), lab("Dust Off #", dormantInput),
      h("span", { style: "margin-left:auto", class: "row", }, appendLabel, digBtn)),
    h("div", { class: "cd-intel" },
      h("span", { class: "section-header", style: "margin:0" }, "ACTIVE INTELLIGENCE:"),
      ...intel.map((n) => h("span", { class: "chip sm" }, h("span", { style: "color:var(--ok)" }, "● "), n))),
    progressWrap
  );

  // 3. Filter Pill Bar
  let currentStyleFilter = "All";
  const sortedStyles = collectDiscoveryStyles(unownedList, dormantList);
  const filterContainer = h("div", { class: "card", style: "padding:10px 14px" });
  const gridContainer = h("div", { class: "discover-grid" });

  const renderGrid = () => {
    const uStyled = unownedList.filter((a) => matchesDiscoveryStyle(a, currentStyleFilter));
    const dStyled = dormantList.filter((a) => matchesDiscoveryStyle(a, currentStyleFilter));
    const rootsCount = uStyled.filter((a) => (a.lineage_category || "").includes("root")).length;
    const peersCount = uStyled.filter((a) => (a.lineage_category || "").includes("peer")).length;
    const scionsCount = uStyled.filter((a) => (a.lineage_category || "").includes("scion")).length;
    const filterPills = [
      ["all", `All (${uStyled.length + dStyled.length})`],
      ["unowned", `Beyond Library (${uStyled.length})`],
      ["dormant", `Dust Off Library (${dStyled.length})`],
      ["roots", `Roots (${rootsCount})`],
      ["peers", `Contemporaries (${peersCount})`],
      ["scions", `Next-Wave (${scionsCount})`],
      ["wishlist", `★ Wish List (${wishlist.length})`],
    ];
    const styleSel = currentFilter === "wishlist" ? null : buildStyleSelect(
      sortedStyles, unownedList.length + dormantList.length, currentStyleFilter,
      (val) => { currentStyleFilter = val; renderGrid(); }
    );
    const styleTagsRow = (styles) => buildStyleTagsRow(styles, currentStyleFilter, (val) => {
      currentStyleFilter = val;
      renderGrid();
    });

    filterContainer.replaceChildren(
      h("div", { class: "preset-pills" },
        h("span", { class: "section-header", style: "margin:0 6px 0 0" }, "FILTER VIEW:"),
        ...filterPills.map(([fId, fLabel]) =>
          h("button", {
            type: "button",
            class: `preset-pill ${currentFilter === fId ? "active" : ""}`,
            onclick: () => { currentFilter = fId; renderGrid(); }
          }, fLabel)
        ),
        styleSel
      )
    );

    const cards = [];

    // Wishlist view
    if (currentFilter === "wishlist") {
      const acquiredCount = wishlist.filter((a) => a.in_library || Number(a.library_track_count || 0) > 0).length;
      const clearBtn = acquiredCount > 0 ? actionBtn(`Clear Acquired (${acquiredCount})`, "sm ok", async () => {
        const r = await api("wishlist_clear_acquired", {});
        toast(r.success ? `Cleared ${r.removed_count || acquiredCount} acquired artist(s)` : (r.error || "Failed"));
        route();
      }) : null;
      if (clearBtn && !canEdit()) { clearBtn.disabled = true; clearBtn.title = READ_ONLY_HINT; }

      const exportBtn = actionBtn("Export Wish List", "sm", async () => {
        const r = await api("wishlist_export");
        const expData = r.export || r.wishlist || r;
        const text = typeof expData === "string" ? expData : JSON.stringify(expData, null, 2);
        const blob = new Blob([text], { type: "text/plain" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = "cadence_wishlist.txt";
        a.click();
        URL.revokeObjectURL(url);
        toast("Wish list exported");
      });

      if (!wishlist.length) {
        gridContainer.replaceChildren(
          h("div", { class: "row between", style: "margin-bottom:12px;width:100%" },
            h("p", { class: "muted" }, "No artists saved to your wish list yet."),
            exportBtn
          )
        );
        return;
      }
      cards.push(h("div", { class: "row between", style: "grid-column: 1 / -1;margin-bottom:8px;gap:8px;flex-wrap:wrap" },
        h("span", { class: "muted small" }, `Saved Artists (${wishlist.length}):`),
        h("div", { class: "row", style: "gap:6px" }, clearBtn, exportBtn)
      ));
      wishlist.forEach((a, wIdx) => {
        const trackCnt = Number(a.library_track_count || 0);
        const inLib = Boolean(a.in_library) || trackCnt > 0;
        const remBtn = actionBtn("Remove", "sm danger", async () => {
          const r = await api("wishlist_remove", { artist_name: a.artist_name });
          toast(r.success ? "Removed" : (r.error || "Failed"));
          route();
        });
        if (!canEdit()) { remBtn.disabled = true; remBtn.title = READ_ONLY_HINT; }
        const mixBtn = inLib ? actionBtn("Curate Mix", "sm primary", () => curateArtistMix(a)) : null;
        const statusChip = inLib
          ? h("span", { class: "chip sm ok" }, trackCnt > 0 ? `✓ In Library (${trackCnt} tracks)` : "✓ In Library")
          : h("span", { class: "chip sm accent" }, "WISHED");
        cards.push(h("div", { class: wIdx >= 6 ? "discover-card deferred-discover-card" : "discover-card" },
          h("div", { class: "row between", style: "gap:6px;flex-wrap:wrap" },
            h("div", { style: "font-weight:700;font-size:1.05rem" }, a.artist_name),
            statusChip
          ),
          a.notes ? h("p", { class: "muted small" }, a.notes) : null,
          h("div", { class: "row", style: "margin-top:auto;gap:6px" }, mixBtn, remBtn)
        ));
      });
      gridContainer.replaceChildren(...cards);
      return;
    }

    // Unowned artists
    if (currentFilter === "all" || currentFilter === "unowned" || currentFilter === "roots" || currentFilter === "peers" || currentFilter === "scions") {
      if (uStyled.length) cards.push(h("div", { class: "cd-section", style: "grid-column:1/-1" }, h("b", {}, "Beyond My Library (Unowned)"), h("span", { class: "muted small" }, `${uStyled.length} discoveries`)));
      uStyled.forEach((a, uIdx) => {
        const cat = a.lineage_category || "";
        if (currentFilter === "roots" && !cat.includes("root")) return;
        if (currentFilter === "peers" && !cat.includes("peer")) return;
        if (currentFilter === "scions" && !cat.includes("scion")) return;

        const isSaved = wishedSet.has((a.artist_name || "").toLowerCase());
        const starBtn = actionBtn(isSaved ? "★" : "☆", isSaved ? "sm ok" : "sm", async () => {
          const r = await api("wishlist_add", { artist_name: a.artist_name });
          toast(r.success ? "Saved to wishlist" : (r.error || "Failed"));
          route();
        });
        if (!canEdit()) { starBtn.disabled = true; starBtn.title = READ_ONLY_HINT; }

        const dismissBtn = actionBtn("× Dismiss", "sm", async () => {
          dismissBtn.disabled = true;
          const r = await api("wishlist_dismiss", { artist_name: a.artist_name });
          toast(r.success ? "Dismissed" : (r.error || "Failed"));
          if (r.success) route(); else dismissBtn.disabled = false;
        });
        if (!canEdit()) { dismissBtn.disabled = true; dismissBtn.title = READ_ONLY_HINT; }

        const bcUrl = `https://bandcamp.com/search?q=${encodeURIComponent(a.artist_name)}`;
        const rymUrl = `https://rateyourmusic.com/search?searchtype=a&searchterm=${encodeURIComponent(a.artist_name)}`;
        const discogsUrl = `https://www.discogs.com/search/?q=${encodeURIComponent(a.artist_name)}&type=artist`;

        const navBase = (st.navidrome_url && st.enable_navidrome !== false) ? String(st.navidrome_url).replace(/\/+$/, "") : "";
        const navUrl = navBase ? `${navBase}/app/#/artist?displayedFilters=%7B%7D&filter=${encodeURIComponent(JSON.stringify({ role: "albumartist", name: (a.artist_name || "").trim().toLowerCase() }))}&order=ASC&page=1&perPage=50&sort=name` : "";
        const connectedStr = (a.connected_library_artists || []).slice(0, 3).join(", ");
        const albums = a.essential_albums || [];

        cards.push(h("div", { class: uIdx >= 6 ? "discover-card deferred-discover-card" : "discover-card" },
          h("div", { class: "row between" },
            h("div", { style: "font-weight:700;font-size:1.05rem" }, a.artist_name),
            h("div", { class: "row", style: "gap:6px" },
              h("span", { class: `chip sm ${categoryColor(cat)}` }, categoryTitle(cat)),
              starBtn
            )
          ),
          connectedStr ? h("div", { style: "font-size:0.78rem;color:var(--accent);font-weight:500" }, `Connected via: ${connectedStr}`) : null,
          a.sonic_kinship_rationale ? h("p", { class: "muted small", style: "margin:0" }, a.sonic_kinship_rationale) : null,
          albums.length ? h("div", { class: "cd-albums" },
            h("div", { class: "section-header", style: "margin-bottom:6px" }, "ESSENTIAL ACCLAIMED ALBUM(S)"),
            h("b", {}, `${albums[0].album_title} (${albums[0].release_year})`),
            albums[0].acclaim_tier ? h("div", { class: "small", style: "color:#0a84ff" }, albums[0].acclaim_tier) : null,
            (albums[0].entry_point_tracks || []).length ? h("div", { class: "muted small" }, `Audition: ${albums[0].entry_point_tracks.slice(0, 3).join(", ")}`) : null
          ) : null,
          (a.contributing_sources || []).length ? h("div", { class: "row cd-signals" }, h("span", { class: "muted small", style: "font-weight:700" }, "Signals:"),
            ...a.contributing_sources.map((x) => h("span", { class: "chip sm" }, x))) : null,
          styleTagsRow(a.styles),
          h("div", { class: "row between", style: "margin-top:auto;padding-top:6px;border-top:1px solid var(--well-border);flex-wrap:wrap;gap:6px" },
            h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
              navUrl ? h("a", { class: "btn sm", href: navUrl, target: "_blank", rel: "noopener", style: "text-decoration:none" }, "Navidrome ↗") : null,
              h("a", { class: "btn sm", href: bcUrl, target: "_blank", rel: "noopener", style: "text-decoration:none" }, "Bandcamp ↗"),
              h("a", { class: "btn sm", href: rymUrl, target: "_blank", rel: "noopener", style: "text-decoration:none" }, "RateYourMusic ↗"),
              h("a", { class: "btn sm", href: discogsUrl, target: "_blank", rel: "noopener", style: "text-decoration:none" }, "Discogs ↗")
            ),
            dismissBtn
          )
        ));
      });
    }

    // Dormant Library gems
    if (currentFilter === "all" || currentFilter === "dormant") {
      if (dStyled.length) cards.push(h("div", { class: "cd-section", style: "grid-column:1/-1" }, h("b", {}, "Dust Off Library (Revisit)"), h("span", { class: "muted small" }, `${dStyled.length} revisits`)));
      dStyled.forEach((a, dIdx) => {
        const spinBtn = actionBtn("Curate Mix", "sm primary", () => curateArtistMix(a));
        const libLink = (label, key) => {
          const b = h("button", { type: "button", class: "btn sm", title: `Open ${a.artist_name} in ${label}` }, `${label} ↗`);
          b.onclick = async () => {
            const tab = window.open("", "_blank");  // opened synchronously so popup blockers allow it
            const r = await api("artist_links?name=" + encodeURIComponent(a.artist_name)).catch(() => null);
            const url = r && r[key];
            if (url && tab) { tab.location = url; } else { if (tab) tab.close(); toast(`${label} link unavailable`); }
          };
          return b;
        };

        cards.push(h("div", { class: dIdx >= 6 ? "discover-card deferred-discover-card" : "discover-card" },
          h("div", { class: "row between" },
            h("div", { style: "font-weight:700;font-size:1.05rem" }, a.artist_name),
            h("span", { class: "chip sm ok" }, "DUST OFF LIBRARY")
          ),
          a.revisit_rationale ? h("p", { class: "muted small", style: "margin:0" }, a.revisit_rationale) : null,
          a.album_to_play ? h("div", { class: "well", style: "padding:8px 10px;margin-top:4px" },
            h("div", { class: "section-header", style: "margin-bottom:4px" }, "Album to Spin"),
            h("div", { style: "font-weight:600;font-size:0.85rem;margin-top:2px" }, a.album_to_play)
          ) : null,
          styleTagsRow(a.styles),
          h("div", { class: "row between", style: "margin-top:auto;padding-top:6px;border-top:1px solid var(--well-border);flex-wrap:wrap;gap:6px" },
            (a.connected_library_artists || []).length ? h("span", { class: "muted small" }, `Kin: ${a.connected_library_artists.slice(0, 2).join(", ")}`) : h("span", {}),
            h("div", { class: "row", style: "gap:6px" },
              ...(st.enable_plex !== false && st.plex_configured !== false ? [libLink("Plex", "plex")] : []),
              ...(st.enable_navidrome && st.navidrome_configured ? [libLink("Navidrome", "navidrome")] : []),
              spinBtn
            )
          )
        ));
      });
    }

    if (!cards.length) {
      gridContainer.replaceChildren(h("p", { class: "muted" }, "No artists found for this filter. Tap 'Dig Crates' above to run discovery."));
    } else {
      gridContainer.replaceChildren(...cards);
    }
  };

  renderGrid();

  const narrativeCard = disc.curation_overview ? h("div", { class: "card" },
    h("div", { class: "section-header", style: "margin-bottom:6px" }, h("span", { class: "icon" }, "💬"), "Musicological Narrative"),
    h("p", { style: "margin:0" }, disc.curation_overview)
  ) : null;

  return h("div", {},
    headerCard,
    renderAskLibraryCard(Boolean(st.local_llm_online)),
    digCard,
    narrativeCard,
    filterContainer,
    gridContainer
  );
}
