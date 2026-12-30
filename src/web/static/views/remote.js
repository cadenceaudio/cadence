/**
 * Full-screen mobile-first Remote view (#remote) for quick rating & playback control.
 */
import { h } from "../ui/dom.js";
import { getCoverArtUrl } from "../ui/art_client.js";
import { applyArtTint, clearArtTint } from "../ui/art_tint.js";
import {
  buildProgressRow,
  buildStars,
  makeSvgIcon,
  makeTransportIcon,
  stopProgressTicker,
} from "../ui/now_playing_bar.js";
import {
  getNowPlayingState,
  subscribeNowPlaying,
  selectPlayer,
  handleRate,
  handlePlayback,
  handleSeek,
  sendVolume,
  refreshNowPlaying,
  playerKey,
} from "../ui/now_playing.js";

const BACK_ICON = ["M19 12H5", "M12 19l-7-7 7-7"];
const REFRESH_ICON = [
  "M21 12a9 9 0 1 1-2.64-6.36",
  "M21 3v6h-6",
];
const MUSIC_ICON = [
  "M9 18V5l12-2v13",
  "M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  "M18 19a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
];

let _lastRoute = "create";
let _unsub = null;
let _localDraggingVol = false;
let _recentOpen = null;
let _lastArtKey = null;
let _lastArtUrl = null;

export function setLastNonRemoteRoute(id) {
  if (id && id !== "remote") _lastRoute = id;
}

export function unmountRemoteView() {
  if (_unsub) {
    _unsub();
    _unsub = null;
  }
  _localDraggingVol = false;
  stopProgressTicker();
}

function syncSliderVars(slider, val) {
  slider.style.setProperty("--attr-min", slider.min || "0");
  slider.style.setProperty("--attr-max", slider.max || "100");
  slider.style.setProperty("--control-value", String(val));
  slider.setAttribute("aria-valuetext", `${val}%`);
}

function buildVolumeRow(track) {
  const curVol = typeof track.volume === "number" ? track.volume : 50;
  const valEl = h("span", { class: "remote-vol-val" }, `${curVol}%`);
  const slider = h("input", {
    type: "range",
    class: "remote-vol-slider",
    min: "0",
    max: "100",
    step: "1",
    value: String(curVol),
    "aria-label": "Volume",
  });
  syncSliderVars(slider, curVol);

  const updateUI = (v) => {
    slider.value = String(v);
    valEl.textContent = `${v}%`;
    syncSliderVars(slider, v);
  };

  slider.addEventListener("pointerdown", () => { _localDraggingVol = true; });
  slider.addEventListener("pointerup", () => { _localDraggingVol = false; });
  slider.addEventListener("pointercancel", () => { _localDraggingVol = false; });
  slider.addEventListener("input", () => {
    const v = Math.max(0, Math.min(100, Math.round(Number(slider.value) || 0)));
    updateUI(v);
    sendVolume(track, v, false);
  });
  slider.addEventListener("change", () => { _localDraggingVol = false; });

  const stepBtn = (delta, glyph, label) => h("button", {
    type: "button",
    class: "remote-vol-step",
    "aria-label": label,
    title: label,
    onclick: () => {
      const next = Math.max(0, Math.min(100, Math.round(Number(slider.value) || 0) + delta));
      updateUI(next);
      sendVolume(track, next, true);
    },
  }, glyph);

  return h("div", { class: "remote-volume", role: "group", "aria-label": "Volume" },
    stepBtn(-5, "−", "Decrease volume 5%"),
    slider,
    stepBtn(5, "+", "Increase volume 5%"),
    valEl
  );
}

function buildRecentDrawer(recent, hasActive) {
  const isOpen = _recentOpen !== null ? _recentOpen : !hasActive;
  const details = h("details", { class: "remote-recent-details" });
  if (isOpen) details.open = true;
  details.addEventListener("toggle", () => { _recentOpen = details.open; });

  const list = h("div", { class: "remote-recent-list" });
  for (const item of recent) {
    const rImg = h("img", { class: "remote-recent-art", alt: "", width: 36, height: 36 });
    if (item.rating_key) {
      getCoverArtUrl(item.rating_key, 120, item.title || "", item.artist || "").then((url) => {
        if (url && rImg.isConnected) rImg.src = url;
      });
    }
    list.append(
      h("div", { class: "remote-recent-row" },
        rImg,
        h("div", { class: "remote-recent-info" },
          h("div", { class: "remote-recent-title" }, item.title || "Untitled"),
          h("div", { class: "remote-recent-sub" }, item.artist || "")
        ),
        buildStars(item, handleRate)
      )
    );
  }

  details.append(
    h("summary", { class: "remote-recent-summary" }, `Recently Played (${recent.length})`),
    list
  );
  return h("div", { class: "remote-recent" }, details);
}

export async function renderRemoteView() {
  unmountRemoteView();
  const root = h("section", { class: "remote-shell", "aria-label": "Continuum Remote" });
  let _mounted = false;
  let _renderToken = 0;

  const render = (state) => {
    if (_mounted && !root.isConnected) {
      unmountRemoteView();
      return;
    }
    if (_localDraggingVol) return;

    const token = ++_renderToken;
    const active = (state && Array.isArray(state.active)) ? state.active : [];
    const recent = (state && Array.isArray(state.recent)) ? state.recent : [];
    const selectedKey = (state && state.selectedPlayerKey) || "";
    const selectedIdx = Math.max(0, active.findIndex((t) => playerKey(t) === selectedKey));
    const primary = active[selectedIdx] || active[0] || null;

    const speakerText = primary
      ? `${primary.player_label || primary.source || "Player"}${primary.state === "paused" ? " · Paused" : ""}`
      : "Idle";

    const topBar = h("header", { class: "remote-top" },
      h("button", {
        type: "button",
        class: "btn sm remote-back-btn",
        "aria-label": "Back to Studio",
        onclick: () => { location.hash = _lastRoute || "create"; },
      }, makeSvgIcon(BACK_ICON, 16), h("span", {}, "Studio")),
      h("span", { class: `chip sm remote-status-chip ${primary ? "ok" : ""}`.trim() }, speakerText),
      h("button", {
        type: "button",
        class: "btn sm remote-refresh-btn",
        "aria-label": "Refresh now playing",
        title: "Refresh",
        onclick: () => refreshNowPlaying(),
      }, makeSvgIcon(REFRESH_ICON, 16))
    );

    const nodes = [topBar];

    if (active.length > 1) {
      const switcher = h("div", { class: "remote-players", role: "group", "aria-label": "Active players" });
      active.forEach((t, idx) => {
        const key = playerKey(t);
        const isSel = idx === selectedIdx;
        switcher.append(
          h("button", {
            type: "button",
            class: `chip sm remote-player-pill ${isSel ? "active" : ""}`.trim(),
            "aria-pressed": isSel ? "true" : "false",
            onclick: () => selectPlayer(key),
          }, `${t.player_label || t.source || "Player"}${t.state === "paused" ? " · Paused" : ""}`)
        );
      });
      nodes.push(switcher);
    }

    if (primary) {
      const artImg = h("img", { class: "remote-art", alt: "", width: 512, height: 512 });
      const artWrap = h("div", { class: "remote-art-wrap" },
        h("span", { class: "remote-art-fallback", "aria-hidden": "true" }, "♫"),
        artImg
      );
      artImg.addEventListener("load", () => {
        artWrap.classList.add("has-art");
        if (token === _renderToken && root.isConnected) applyArtTint(root, artImg);
      });
      if (primary.rating_key) {
        if (primary.rating_key === _lastArtKey && _lastArtUrl) {
          artImg.src = _lastArtUrl;
          artWrap.classList.add("has-art");
        }
        getCoverArtUrl(primary.rating_key, 512, primary.title || "", primary.artist || "").then((url) => {
          if (url) {
            _lastArtKey = primary.rating_key;
            _lastArtUrl = url;
            if (token === _renderToken && artImg.isConnected && artImg.src !== url) artImg.src = url;
          }
        });
      } else {
        _lastArtKey = null;
        _lastArtUrl = null;
        clearArtTint(root);
      }

      const metaLine = [primary.artist, primary.album].filter(Boolean).join(" · ");
      const stars = Number(primary.rating_stars || Math.round((primary.user_rating || 0) / 2) || 0);
      const starCaption = stars > 0 ? `${stars} / 5 stars · tap to change` : "Tap a star to rate";

      const progressRow = buildProgressRow(primary, { onSeek: (ms) => handleSeek(primary, ms) });
      const controllable = Boolean(primary.controllable && primary.control_backend && primary.control_target);

      let transportBlock;
      if (controllable) {
        const paused = primary.state === "paused";
        const tBtn = (cmd, label, cls = "") => h("button", {
          type: "button",
          class: `remote-tbtn ${cls}`.trim(),
          "aria-label": label,
          title: label,
          onclick: () => handlePlayback(primary, cmd),
        }, makeTransportIcon(cmd, cmd === "play" || cmd === "pause" ? 26 : 22));
        transportBlock = h("div", { class: "remote-transport", role: "group", "aria-label": "Playback controls" },
          tBtn("previous", "Previous track"),
          tBtn(paused ? "play" : "pause", paused ? "Play" : "Pause", "remote-play-btn"),
          tBtn("next", "Next track")
        );
      } else {
        transportBlock = h("p", { class: "remote-unavailable muted" },
          "Playback controls unavailable on this player — ratings still sync"
        );
      }

      nodes.push(
        h("div", { class: "remote-stage" },
          artWrap,
          h("div", { class: "remote-details" },
            h("div", { class: "remote-meta" },
              h("h2", { class: "remote-title" }, primary.title || "Untitled"),
              metaLine ? h("p", { class: "remote-sub" }, metaLine) : null
            ),
            h("div", { class: "remote-stars-card" },
              buildStars(primary, handleRate),
              h("p", { class: "remote-stars-caption" }, starCaption)
            ),
            progressRow ? h("div", { class: "remote-progress" }, progressRow) : null,
            transportBlock,
            controllable ? buildVolumeRow(primary) : null
          )
        )
      );
    } else {
      stopProgressTicker();
      clearArtTint(root);
      nodes.push(
        h("div", { class: "remote-idle card" },
          h("div", { class: "remote-idle-icon" }, makeSvgIcon(MUSIC_ICON, 36)),
          h("h2", { class: "remote-title" }, "Nothing playing right now"),
          h("p", { class: "muted" }, "Start playback on Plex, Plexamp, Sonos, or Navidrome to control it here."),
          h("button", {
            type: "button",
            class: "btn primary",
            onclick: () => refreshNowPlaying(),
          }, "Check Again")
        )
      );
    }

    if (recent.length) {
      nodes.push(buildRecentDrawer(recent, Boolean(primary)));
    }

    root.replaceChildren(...nodes);
  };

  _unsub = subscribeNowPlaying(render);
  render(getNowPlayingState());
  _mounted = true;
  refreshNowPlaying();
  return root;
}
