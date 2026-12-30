/**
 * Persistent Now Playing & 1-5 star rating bar for Plex (Sonos) & Navidrome.
 * Polls /api/now_playing every 10s while the tab is visible; hidden when idle.
 */
import { $, h, api, toast } from "./dom.js";
import { getCoverArtUrl } from "./art_client.js";
import { canEdit } from "./permissions.js";
import {
  buildPlaybackControls,
  buildProgressRow,
  buildStars,
  CLOCK_ICON_PATHS,
  isDraggingControl,
  makeSvgIcon,
  setExplicitClockOffset,
  stopProgressTicker,
  syncPlaybackClock,
} from "./now_playing_bar.js";

let _timer = null;
let _pollIntervalMs = 10000;
let _initialized = false;
let _showRecent = false;
let _showVolume = false;
let _volDebounceTimer = null;
let _selectedPlayerKey = "";
let _lastPayload = { active: [], recent: [] };
let _lastSig = "";
let _pendingStates = new Map();
let _pendingVolumes = new Map();
let _pendingRatings = new Map();
let _pendingOffsets = new Map();
let _commandEpoch = 0;
let _remoteViewActive = false;
const _listeners = new Set();

export const playerKey = (t) => `${t.source || ""}|${t.control_target || ""}|${t.player_label || ""}`;
export const getNowPlayingState = () => ({ active: _lastPayload.active, recent: _lastPayload.recent, selectedPlayerKey: _selectedPlayerKey });
export function subscribeNowPlaying(fn) { _listeners.add(fn); return () => _listeners.delete(fn); }
export function setRemoteViewActive(active) {
  _remoteViewActive = Boolean(active);
  const host = $("nowPlayingBar");
  if (_remoteViewActive && host) { host.hidden = true; host.replaceChildren(); }
  else if (!_remoteViewActive) renderBar();
}
export function selectPlayer(key) { _selectedPlayerKey = key; renderBar(); }

function applyPendingRatings(tracks, now) {
  for (const t of tracks) {
    const rk = Number(t.rating_key);
    const hold = _pendingRatings.get(rk);
    if (!hold) continue;
    if (now >= hold.until || Number(t.rating_stars || 0) === hold.stars) {
      _pendingRatings.delete(rk);
    } else {
      t.rating_stars = hold.stars;
      t.user_rating = hold.rating10;
    }
  }
}

function applyPendingOverrides(active, recent) {
  const now = Date.now();
  applyPendingRatings(active, now);
  applyPendingRatings(recent, now);
  for (const t of active) {
    const key = playerKey(t);
    const sHold = _pendingStates.get(key);
    if (sHold) {
      if (now >= sHold.until || t.state === sHold.state) _pendingStates.delete(key);
      else t.state = sHold.state;
    }
    const vHold = _pendingVolumes.get(key);
    if (vHold) {
      if (now >= vHold.until || t.volume === vHold.volume) _pendingVolumes.delete(key);
      else t.volume = vHold.volume;
    }
    const oHold = _pendingOffsets.get(key);
    if (oHold) {
      if (now >= oHold.until || Math.abs((Number(t.view_offset_ms) || 0) - oHold.offsetMs) <= 2500) {
        _pendingOffsets.delete(key);
      } else {
        t.view_offset_ms = oHold.offsetMs;
      }
    }
  }
}

export function attachArt(imgEl, track) {
  if (!track || !track.rating_key) return;
  getCoverArtUrl(track.rating_key, 200, track.title || "", track.artist || "").then((url) => {
    if (url && imgEl.isConnected) imgEl.src = url;
  });
}

export async function handleSeek(track, targetMs) {
  if (!track || !track.controllable || !track.control_backend || !track.control_target) return;
  const maxMs = Math.max(0, Number(track.duration_ms) || targetMs);
  const clamped = Math.max(0, Math.min(maxMs, Math.round(Number(targetMs) || 0)));
  const key = playerKey(track);
  _commandEpoch++;
  _pendingOffsets.set(key, { offsetMs: clamped, until: Date.now() + 4000 });
  track.view_offset_ms = clamped;
  setExplicitClockOffset(track, clamped);
  try {
    const res = await api("playback_control", {
      command: "seek_to",
      backend: track.control_backend,
      target: track.control_target,
      offset_ms: clamped,
    });
    if (!res || res.success === false) throw new Error((res && res.error) || "Seek failed");
    if (typeof res.offset_ms === "number") {
      _pendingOffsets.set(key, { offsetMs: res.offset_ms, until: Date.now() + 4000 });
      track.view_offset_ms = res.offset_ms;
      setExplicitClockOffset(track, res.offset_ms);
    }
    setTimeout(refreshNowPlaying, 800);
  } catch (err) {
    _pendingOffsets.delete(key);
    toast(err?.message || "Seek failed");
  }
}

export async function handlePlayback(track, command) {
  if (!track || !track.controllable || !track.control_backend || !track.control_target) return;
  const prevState = track.state;
  const key = playerKey(track);
  const isPlayPause = command === "play" || command === "pause" || command === "toggle";
  _commandEpoch++;
  if (isPlayPause) {
    const nextState = command === "play" ? "playing" : (command === "pause" ? "paused" : (prevState === "paused" ? "playing" : "paused"));
    _pendingStates.set(key, { state: nextState, until: Date.now() + 5000 });
    track.state = nextState;
    _lastSig = "";
    renderBar();
  }
  try {
    const res = await api("playback_control", {
      command,
      backend: track.control_backend,
      target: track.control_target,
    });
    if (!res || res.success === false) {
      throw new Error((res && res.error) || "Playback command failed");
    }
    if (res.state) {
      _pendingStates.set(key, { state: res.state, until: Date.now() + 5000 });
      track.state = res.state;
      _lastSig = "";
      renderBar();
    }
    setTimeout(refreshNowPlaying, isPlayPause ? 2000 : 750);
  } catch (err) {
    if (isPlayPause) {
      _pendingStates.delete(key);
      track.state = prevState;
      _lastSig = "";
      renderBar();
    }
    toast(err?.message || "Playback command failed");
  }
}

export function sendVolume(track, vol, immediate = false) {
  if (!track || !track.controllable || !track.control_backend || !track.control_target) return;
  const v = Math.max(0, Math.min(100, Math.round(Number(vol) || 0)));
  const key = playerKey(track);
  _commandEpoch++;
  track.volume = v;
  _pendingVolumes.set(key, { volume: v, until: Date.now() + 4000 });

  if (_volDebounceTimer) clearTimeout(_volDebounceTimer);
  _volDebounceTimer = setTimeout(async () => {
    try {
      const res = await api("playback_control", {
        command: "volume",
        backend: track.control_backend,
        target: track.control_target,
        volume: v,
      });
      if (!res || res.success === false) throw new Error((res && res.error) || "Volume adjustment failed");
    } catch (err) {
      _pendingVolumes.delete(key);
      toast(err?.message || "Volume adjustment failed");
    }
  }, immediate ? 0 : 140);
}

export async function handleRate(track, nextStars) {
  if (!canEdit()) return;
  const rk = Number(track.rating_key);
  const prevStars = track.rating_stars || 0;
  const prev10 = track.user_rating || 0;
  const next10 = nextStars * 2;
  _commandEpoch++;
  _pendingRatings.set(rk, { stars: nextStars, rating10: next10, until: Date.now() + 6000 });
  for (const list of [_lastPayload.active || [], _lastPayload.recent || []]) {
    for (const item of list) {
      if (Number(item.rating_key) === rk) {
        item.rating_stars = nextStars;
        item.user_rating = next10;
      }
    }
  }
  _lastSig = "";
  renderBar();

  try {
    const res = await api("rate_track", {
      rating_key: rk,
      rating: next10,
    });
    if (res && res.success === false) {
      throw new Error(res.error || "Rating failed");
    }
    toast(nextStars > 0 ? `Rated "${track.title}" ${nextStars}★` : `Cleared rating for "${track.title}"`);
  } catch (err) {
    _pendingRatings.delete(rk);
    for (const list of [_lastPayload.active || [], _lastPayload.recent || []]) {
      for (const item of list) {
        if (Number(item.rating_key) === rk) {
          item.rating_stars = prevStars;
          item.user_rating = prev10;
        }
      }
    }
    _lastSig = "";
    renderBar();
    toast(err?.message || "Failed to save rating");
  }
}

const EXPAND_ICON_PATHS = ["M15 3h6v6", "M9 21H3v-6", "M21 3l-7 7", "M3 21l7-7"];

function renderBar() {
  for (const fn of _listeners) fn(getNowPlayingState());
  const host = $("nowPlayingBar");
  if (!host) return;
  if (_remoteViewActive) { if (host) { host.hidden = true; host.replaceChildren(); } return; }
  const active = _lastPayload.active || [];
  const recent = _lastPayload.recent || [];
  if (!active.length) {
    stopProgressTicker();
    host.hidden = true;
    host.replaceChildren();
    _showRecent = false;
    _showVolume = false;
    return;
  }

  const selectedIdx = Math.max(0, active.findIndex((t) => playerKey(t) === _selectedPlayerKey));
  const primary = active[selectedIdx] || active[0];
  const img = h("img", { class: "np-art", alt: "", width: 42, height: 42 });
  attachArt(img, primary);

  const metaLine = [primary.artist, primary.album].filter(Boolean).join(" · ");
  const speaker = primary.player_label || "Plex";
  const stateSuffix = primary.state === "paused" ? " · Paused" : "";
  const speakerChip = active.length > 1
    ? h("button", {
        type: "button",
        class: "chip sm np-speaker np-speaker-switch",
        title: `Switch active player (${active.map((t) => `${t.player_label || t.source}: ${t.title}`).join(" | ")})`,
        onclick: () => {
          const next = active[(selectedIdx + 1) % active.length];
          _selectedPlayerKey = playerKey(next);
          renderBar();
        },
      }, `${speaker}${stateSuffix} (${selectedIdx + 1}/${active.length})`)
    : h("span", { class: "chip sm np-speaker", title: speaker }, `${speaker}${stateSuffix}`);

  const toggleBtn = recent.length
    ? h("button", {
        type: "button",
        class: `np-transport-btn np-recent-btn ${_showRecent ? "active" : ""}`.trim(),
        "aria-expanded": _showRecent ? "true" : "false",
        "aria-label": "Recently played tracks",
        title: "Rate recently played tracks",
        onclick: () => {
          _showRecent = !_showRecent;
          renderBar();
        },
      }, makeSvgIcon(CLOCK_ICON_PATHS, 15))
    : null;

  const mainRow = h("div", { class: "np-main" },
    img,
    h("div", { class: "np-info" },
      h("div", { class: "np-title-row" },
        h("span", { class: "np-title", title: primary.title || "" }, primary.title || "Untitled")
      ),
      h("div", { class: "np-sub-row" },
        metaLine ? h("span", { class: "np-sub", title: metaLine }, metaLine) : null,
        speakerChip
      )
    ),
    h("div", { class: "np-controls" },
      buildPlaybackControls(primary, {
        showVolume: _showVolume,
        onToggleVolume: () => { _showVolume = !_showVolume; renderBar(); },
        onCommand: handlePlayback,
        onVolume: sendVolume,
      }),
      buildStars(primary, handleRate),
      toggleBtn
    )
  );

  const expandBtn = h("button", {
    type: "button",
    class: "np-transport-btn np-expand-btn",
    "aria-label": "Open full-screen Remote",
    title: "Open Remote view",
    onclick: () => { location.hash = "remote"; }
  }, makeSvgIcon(EXPAND_ICON_PATHS, 14));

  const progressRow = buildProgressRow(primary, { onSeek: (ms) => handleSeek(primary, ms) });
  const children = progressRow ? [expandBtn, mainRow, progressRow] : [expandBtn, mainRow];

  if (_showRecent && recent.length) {
    const list = h("div", { class: "np-recent-list" });
    for (const item of recent) {
      const rImg = h("img", { class: "np-recent-art", alt: "", width: 28, height: 28 });
      attachArt(rImg, item);
      list.append(
        h("div", { class: "np-recent-row" },
          rImg,
          h("div", { class: "np-recent-info" },
            h("div", { class: "np-recent-title" }, item.title || "Untitled"),
            h("div", { class: "np-recent-sub" }, item.artist || "")
          ),
          buildStars(item, handleRate)
        )
      );
    }
    children.push(list);
  }

  host.replaceChildren(...children);
  host.hidden = false;
}

export async function refreshNowPlaying() {
  const appEl = $("app");
  if (!appEl || appEl.hidden) return;
  if (document.visibilityState === "hidden") return;
  const fetchEpoch = _commandEpoch;
  try {
    const res = await api("now_playing", undefined, { bypassCache: true });
    if (fetchEpoch !== _commandEpoch) return;
    if (!res || res.success === false) return;
    const active = Array.isArray(res.active) ? res.active : [];
    const recent = Array.isArray(res.recent) ? res.recent : [];
    applyPendingOverrides(active, recent);
    syncPlaybackClock(active);
    const sig = JSON.stringify({
      active: active.map((t) => ({ ...t, view_offset_ms: 0 })),
      recent,
    });
    if (!isDraggingControl() && sig !== _lastSig) {
      _lastSig = sig;
      _lastPayload = { active, recent };
      renderBar();
    }
    reschedulePoll(active.length ? 3000 : 10000);
  } catch (e) {
    // Fail silent on transient network poll
  }
}

function reschedulePoll(ms) {
  if (_timer && _pollIntervalMs === ms) return;
  if (_timer) clearInterval(_timer);
  _pollIntervalMs = ms;
  _timer = setInterval(refreshNowPlaying, ms);
}

export function hideNowPlaying() {
  stopProgressTicker();
  const host = $("nowPlayingBar");
  if (host) {
    host.hidden = true;
    host.replaceChildren();
  }
  _lastSig = "";
  _lastPayload = { active: [], recent: [] };
}

export function initNowPlaying() {
  refreshNowPlaying();
  if (_initialized) return;
  _initialized = true;
  reschedulePoll(10000);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshNowPlaying();
  });
}
