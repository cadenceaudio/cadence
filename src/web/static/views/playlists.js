import { h, api, actionBtn, toast, route, fmtTs, downloadM3u, playlistExportControl } from "../ui/dom.js";
import { canEdit, gateEditBtn, READ_ONLY_HINT } from "../ui/permissions.js";
import { runJob } from "../ui/progress.js";
import { attachArt } from "../ui/art_client.js";
import { renderShootoutView } from "./shootout.js";
import { renderProvenancePills, openProvenanceInspector } from "./provenance.js";
import { rateActiveControls, rateArchiveControls } from "./pulse_ratings.js";
import {
  idOf, archiveIdOf, displayTitleOf, sortPlaylists, matchesCategory,
  buildSelectionToolbar, parseServerBadges, parseKindBadge,
  createExpandablePlaylistRow, beginSplit, setDetailPane, watchSplitLayout,
} from "../ui/playlist_detail.js";

export async function renderPlaylistsView(requestedSegment = null) {
  const container = h("div", { class: "playlists-studio-view" });

  const [plRes, arRes, pendingRes, queueRes, stRes] = await Promise.all([
    api("playlists"),
    api("archived"),
    api("pending"),
    api("queue"),
    api("status").catch(() => ({}))
  ]);

  const activePlaylists = plRes.playlists || [];
  const archivedPlaylists = arRes.archived_playlists || [];
  const hasPending = Boolean(pendingRes && pendingRes.has_pending);
  const queueItems = (queueRes && queueRes.queue) || [];
  const totalStaged = (hasPending ? 1 : 0) + queueItems.length;

  let activeSegment = requestedSegment != null ? requestedSegment : (activePlaylists.length ? 1 : (totalStaged > 0 ? 0 : 2));
  let sortField = "date";
  let sortAsc = false;
  let activeSelectMode = false;
  let archiveSelectMode = false;

  const topToolbar = h("div", { class: "row between", style: "margin-bottom:16px;padding-bottom:12px;border-bottom:1px solid var(--line)" });
  const headerTitle = h("div", { class: "row", style: "gap:8px" },
    h("span", { style: "color:var(--accent);font-size:14px" }, "♫"),
    h("span", { style: "font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.06em;color:var(--muted)" }, "PLAYLISTS & ARCHIVE")
  );

  const segmentCapsule = h("div", { class: "segmented-capsule", role: "group" });
  const refreshBtn = actionBtn("Refresh", "sm secondary", () => route(true));
  topToolbar.append(headerTitle, segmentCapsule, refreshBtn);

  const contentCard = h("div", { class: "card playlists-studio-card" });

  const buildSortControls = () => h("div", { class: "row", style: "gap:6px" },
    h("button", { type: "button", class: "btn sm secondary", title: "Switch sort field between Date and Name",
      onclick: () => { sortField = sortField === "date" ? "name" : "date"; renderSegment(); }
    }, `↕ Sort: ${sortField === "date" ? "Date" : "Name"}`),
    h("button", { type: "button", class: "btn sm secondary", title: sortAsc ? "Sorted Ascending" : "Sorted Descending",
      onclick: () => { sortAsc = !sortAsc; renderSegment(); }
    }, sortAsc ? "↑" : "↓")
  );

  const updateSegmentUI = () => {
    segmentCapsule.replaceChildren(
      h("button", {
        type: "button",
        class: activeSegment === 0 ? "active" : "",
        "aria-pressed": String(activeSegment === 0),
        onclick: async () => { activeSegment = 0; updateSegmentUI(); await renderSegment(); }
      },
        hasPending ? h("span", { style: "display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--ok);margin-right:5px" }) : null,
        `Staged Queue (${totalStaged})`
      ),
      h("button", {
        type: "button",
        class: activeSegment === 1 ? "active" : "",
        "aria-pressed": String(activeSegment === 1),
        onclick: async () => { activeSegment = 1; updateSegmentUI(); await renderSegment(); }
      }, `Active on Server (${activePlaylists.length})`),
      h("button", {
        type: "button",
        class: activeSegment === 2 ? "active" : "",
        "aria-pressed": String(activeSegment === 2),
        onclick: async () => { activeSegment = 2; updateSegmentUI(); await renderSegment(); }
      }, `Generation Archive (${archivedPlaylists.length})`),
      h("button", {
        type: "button",
        class: activeSegment === 3 ? "active" : "",
        "aria-pressed": String(activeSegment === 3),
        onclick: async () => { activeSegment = 3; updateSegmentUI(); await renderSegment(); }
      }, "Shootout Lab & Audit")
    );
  };

  let afterRender = null;
  const renderSegment = async () => {
    contentCard.replaceChildren();
    setDetailPane(null);
    afterRender = null;
    if (wide.matches && activeSegment !== 3) afterRender = beginSplit(contentCard, activeSegment !== 0);
    await renderSegmentBody();
    if (afterRender) afterRender();
  };
  const wide = watchSplitLayout(container, renderSegment);

  const renderSegmentBody = async () => {
    if (activeSegment === 3) {
      contentCard.append(await renderShootoutView());
      return;
    }

    if (activeSegment === 0) {
      if (!totalStaged) {
        contentCard.append(
          h("div", { class: "card empty" },
            h("p", { class: "muted" }, "No playlists currently staged or queued."),
            h("a", { class: "btn primary", href: "#create", style: "margin-top:10px" }, "✨ Create a Playlist")
          )
        );
        return;
      }

      if (hasPending && pendingRes.playlist) {
        const p = pendingRes.playlist;
        const meta = [
          h("span", { class: "chip sm ok" }, "Active Staged"),
          parseKindBadge(p),
          h("span", {}, `${p.track_count || (p.tracks || []).length} tracks`),
          p.duration_minutes ? h("span", {}, `· ~${Math.round(p.duration_minutes)}m`) : null,
        ];
        const publishStagedBtn = actionBtn("Publish to Server", "sm primary", async () => {
          toast("Publishing staged playlist…");
          const r = await runJob("push", { target: "plex" });
          toast(r.success ? "Playlist published successfully!" : (r.error || "Push failed"));
          if (r.success) route();
        });

        contentCard.append(createExpandablePlaylistRow({
          item: p,
          artEl: h("div", { class: "playlist-art-stack" }, "♫"),
          titleNode: h("span", { class: "playlist-title" }, p.title || "Staged Playlist"),
          metaNodes: meta,
          actions: [
            publishStagedBtn,
            h("a", { class: "btn sm", href: "#staged" }, "Review & Edit ↗")
          ]
        }));
      }

      queueItems.forEach((q) => {
        const qItem = { ...q, _isQueueItem: true };
        const activateBtn = actionBtn("Make Active", "sm primary", async () => {
          const r = await api("queue_activate", { id: q.id });
          toast(r.success ? "Staged for review" : r.error);
          route();
        });
        const discardBtn = actionBtn("Discard", "sm danger", async () => {
          if (!confirm(`Discard parked playlist “${q.title}”?`)) return;
          await api("queue_discard", { id: q.id });
          route();
        });
        gateEditBtn(activateBtn, discardBtn);
        const meta = [
          h("span", { class: "chip sm" }, "Parked"),
          h("span", {}, `${q.track_count || 0} tracks`),
          q.duration_minutes ? h("span", {}, `· ~${Math.round(q.duration_minutes)}m`) : null,
        ];
        contentCard.append(createExpandablePlaylistRow({
          item: qItem,
          artEl: h("div", { class: "playlist-art-stack" }, "⏸"),
          titleNode: h("span", { class: "playlist-title" }, q.title || "Set Aside Playlist"),
          metaNodes: meta,
          actions: [activateBtn, discardBtn]
        }));
      });
      return;
    }

    if (activeSegment === 1) {
      if (!activePlaylists.length) {
        contentCard.append(h("p", { class: "muted", style: "text-align:center;padding:24px 0" }, "No AI playlists found on active media servers."));
        return;
      }

      const selectedKeys = new Set();
      const countLabel = h("span", { class: "muted small" }, `${activePlaylists.length} on server`);
      const bulkDeleteBtn = actionBtn("Delete Selected", "sm danger", async () => {
        if (!selectedKeys.size || !confirm(`Delete ${selectedKeys.size} playlist(s) from server?`)) return;
        const byId = new Map(activePlaylists.map((x) => [idOf(x), displayTitleOf(x)]));
        let deleted = 0;
        for (const id of selectedKeys) {
          const r = await api("delete_playlist", { id, title: byId.get(id) || undefined });
          if (r && r.success) deleted += 1;
        }
        toast(deleted ? `Deleted ${deleted} of ${selectedKeys.size} playlist(s)` : "Delete failed");
        route(true);
      });
      bulkDeleteBtn.disabled = true;

      const updateActiveBulk = () => {
        countLabel.textContent = activeSelectMode ? `${selectedKeys.size} selected` : `${activePlaylists.length} on server`;
        bulkDeleteBtn.disabled = !canEdit() || selectedKeys.size === 0;
        if (!canEdit()) bulkDeleteBtn.title = READ_ONLY_HINT;
        bulkDeleteBtn.textContent = selectedKeys.size ? `Delete Selected (${selectedKeys.size})` : "Delete Selected";
      };

      const applyActiveFilter = (cat) => {
        if (cat === "none") selectedKeys.clear();
        else activePlaylists.forEach((x) => { if (cat === "all" || matchesCategory(x.title || x.name, cat)) selectedKeys.add(idOf(x)); });
        contentCard.querySelectorAll(".active-item-cb").forEach((cb) => { cb.checked = selectedKeys.has(cb.dataset.id); });
        updateActiveBulk();
      };

      contentCard.append(buildSelectionToolbar({
        selectMode: activeSelectMode,
        onToggleSelect: () => { activeSelectMode = !activeSelectMode; renderSegment(); },
        onFilter: applyActiveFilter,
        countLabel,
        actionButtons: [bulkDeleteBtn],
        sortControls: buildSortControls(),
      }));

      sortPlaylists(activePlaylists, sortField, sortAsc, false).forEach((x, idx) => {
        const pId = idOf(x);
        const titleStr = displayTitleOf(x);
        const durMin = x.duration_ms ? Math.round(x.duration_ms / 60000) : 0;
        const artEl = h("div", { class: "playlist-art-stack" }, "♫");
        attachArt(artEl, pId, 88, titleStr);

        const cb = activeSelectMode ? h("input", {
          type: "checkbox",
          class: "active-item-cb",
          "data-id": pId,
          style: "width:auto;margin:0",
          onchange: () => {
            if (cb.checked) selectedKeys.add(pId);
            else selectedKeys.delete(pId);
            updateActiveBulk();
          }
        }) : null;

        const deleteBtn = gateEditBtn(actionBtn("Delete", "sm danger", async () => {
          if (!confirm(`Delete “${titleStr}” from server?`)) return;
          const r = await api("delete_playlist", { id: pId, title: titleStr });
          toast(r.success ? "Deleted from server" : (r.error || "Failed"));
          route(true);
        }));

        const prov = x.curation_provenance || x.provenance;
        const summaryLine = x.summary ? String(x.summary).split("\n")[0] : "";
        const meta = [
          ...parseServerBadges(x),
          parseKindBadge(x),
          h("span", {}, `${x.track_count ?? x.leafCount ?? 0} tracks`),
          durMin > 0 ? h("span", {}, `· ~${durMin}m`) : null,
          prov ? h("button", {
            type: "button",
            class: "btn sm provenance-pill-btn",
            style: "padding:1px 6px;font-size:0.7rem;border-radius:99px",
            onclick: (e) => { e.stopPropagation(); openProvenanceInspector(prov, titleStr); }
          }, "Provenance Audit ↗") : null,
          summaryLine ? h("span", { class: "playlist-summary-snippet" }, `· ${summaryLine}`) : null,
        ];

        contentCard.append(createExpandablePlaylistRow({
          item: x, fetchId: pId, artEl,
          titleNode: h("span", { class: "playlist-title", title: titleStr }, titleStr),
          metaNodes: meta, actions: [rateActiveControls(x), deleteBtn],
          checkbox: cb, deferred: idx >= 6
        }));
      });
      return;
    }

    if (activeSegment === 2) {
      if (!archivedPlaylists.length) {
        contentCard.append(h("p", { class: "muted", style: "text-align:center;padding:24px 0" }, "Generation archive is empty."));
        return;
      }

      const selectedIds = new Set();
      const countLabel = h("span", { class: "muted small" }, `${archivedPlaylists.length} archived`);

      const bulkDeleteBtn = actionBtn("Delete Selected", "sm danger", async () => {
        if (!selectedIds.size || !confirm(`Delete ${selectedIds.size} archived playlist(s)?`)) return;
        const r = await api("delete_archived", { ids: Array.from(selectedIds) });
        toast(r.success ? `Deleted ${selectedIds.size} archived items` : (r.error || "Failed"));
        route();
      });
      bulkDeleteBtn.disabled = true;

      const clearAllBtn = gateEditBtn(actionBtn("Clear All Archive", "sm danger", async () => {
        if (!confirm("Purge entire generation archive? This cannot be undone.")) return;
        const r = await api("delete_archived", { id: "all" });
        toast(r.success ? "Archive cleared" : (r.error || "Failed"));
        route();
      }));

      const updateBulkUI = () => {
        countLabel.textContent = archiveSelectMode ? `${selectedIds.size} of ${archivedPlaylists.length} selected` : `${archivedPlaylists.length} archived`;
        bulkDeleteBtn.disabled = !canEdit() || selectedIds.size === 0;
        if (!canEdit()) bulkDeleteBtn.title = READ_ONLY_HINT;
        bulkDeleteBtn.textContent = selectedIds.size ? `Delete Selected (${selectedIds.size})` : "Delete Selected";
      };

      const applyArchiveFilter = (cat) => {
        if (cat === "none") selectedIds.clear();
        else archivedPlaylists.forEach((x) => { if (cat === "all" || matchesCategory(x.title || x.name, cat)) selectedIds.add(archiveIdOf(x)); });
        contentCard.querySelectorAll(".archive-item-cb").forEach((cb) => { cb.checked = selectedIds.has(cb.dataset.id); });
        updateBulkUI();
      };

      contentCard.append(buildSelectionToolbar({
        selectMode: archiveSelectMode,
        onToggleSelect: () => { archiveSelectMode = !archiveSelectMode; renderSegment(); },
        onFilter: applyArchiveFilter,
        countLabel,
        actionButtons: [bulkDeleteBtn, clearAllBtn],
        sortControls: buildSortControls(),
      }));

      sortPlaylists(archivedPlaylists, sortField, sortAsc, true).forEach((x, idx) => {
        const archId = archiveIdOf(x);
        const dispTitle = displayTitleOf(x, "Archived Playlist");
        const rawTitle = x.title || x.name || dispTitle;
        const durMin = x.duration_ms ? Math.round(x.duration_ms / 60000) : 0;
        const pushedTs = x.pushed_at || x.timestamp || x.archived_at;

        const repushBtn = actionBtn("Re-push", "sm secondary", async () => {
          const override = prompt("Publish title (leave empty for original):", rawTitle);
          if (override === null) return;
          const params = { id: archId };
          if (override.trim()) params.title = override.trim();
          const r = await runJob("repush_archived", params);
          if (r.success) { toast("Republished to server!"); route(); }
          else toast(r.error || "Repush failed");
        });

        const downloadControl = playlistExportControl({
          target: "archive",
          archiveId: archId,
          title: dispTitle,
          isPlaylisty: Boolean(stRes && stRes.enable_playlisty)
        });

        const deleteBtn = gateEditBtn(actionBtn("Delete", "sm danger", async () => {
          if (!confirm(`Delete archive “${dispTitle}”?`)) return;
          const r = await api("delete_archived", { id: archId });
          toast(r.success ? "Deleted" : (r.error || "Failed"));
          route();
        }));

        const cb = archiveSelectMode ? h("input", {
          type: "checkbox",
          class: "archive-item-cb",
          "data-id": archId,
          style: "width:auto;margin:0",
          onchange: () => {
            if (cb.checked) selectedIds.add(archId);
            else selectedIds.delete(archId);
            updateBulkUI();
          }
        }) : null;

        const artEl = h("div", { class: "playlist-art-stack" }, "♫");
        attachArt(artEl, x.playlist_id || archId, 88, rawTitle);

        const prov = x.curation_provenance || x.provenance || {};
        const provChips = renderProvenancePills(prov, (p) => openProvenanceInspector(p, dispTitle));

        const titleNode = h("span", { class: "row", style: "gap:6px;flex-wrap:nowrap;min-width:0" },
          h("span", { class: "playlist-title", title: dispTitle }, dispTitle),
          x.model ? h("span", { class: "chip sm accent", style: "font-weight:600" }, x.model) : null
        );

        const meta = [
          pushedTs ? h("span", {}, fmtTs(pushedTs)) : null,
          durMin > 0 ? h("span", {}, `· ~${durMin}m`) : null,
          h("span", {}, `· ${x.track_count || (x.tracks || []).length} tracks`),
          ...provChips
        ];

        contentCard.append(createExpandablePlaylistRow({
          item: x, fetchId: archId, artEl, titleNode, metaNodes: meta,
          actions: [rateArchiveControls(x), downloadControl, repushBtn, deleteBtn],
          checkbox: cb, deferred: idx >= 6
        }));
      });
    }
  };

  updateSegmentUI();
  renderSegment();

  container.append(topToolbar, contentCard);
  return container;
}
