/**
 * Monotonic dead-reckoning playback clock and scrubbable progress bar for Remote Web.
 * Mirrors macOS PlayerPlaybackClock.swift so 10s Plexamp heartbeats never make the bar jump.
 */
import { h } from "./dom.js";
import { canEdit, READ_ONLY_HINT } from "./permissions.js";

const _anchors = new Map();
let _tickTimer = null;
let _draggingSeek = false;
let _draggingVolume = false;
let _activeRefs = null;

export function makeSvgIcon(paths, size = 15, filled = false) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", String(size));
  svg.setAttribute("height", String(size));
  svg.setAttribute("fill", filled ? "currentColor" : "none");
  if (!filled) {
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.9");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
  }
  svg.setAttribute("aria-hidden", "true");
  for (const d of paths) {
    const p = document.createElementNS(ns, "path");
    p.setAttribute("d", d);
    svg.appendChild(p);
  }
  return svg;
}

const TRANSPORT_PATHS = {
  previous: ["M4 6h2.2v12H4z", "M6.5 12l7.5-6v12l-7.5-6z", "M13.5 12l7.5-6v12l-7.5-6z"],
  next: ["M3 6l7.5 6L3 18V6z", "M10 6l7.5 6L10 18V6z", "M17.8 6H20v12h-2.2z"],
  pause: ["M6.5 5h4v14h-4z", "M13.5 5h4v14h-4z"],
  play: ["M7 5l12 7-12 7V5z"],
};
export function makeTransportIcon(cmd, size = 16) {
  return makeSvgIcon(TRANSPORT_PATHS[cmd] || TRANSPORT_PATHS.play, size, true);
}

const SPEAKER_ON_PATHS = [
  "M11 5L6 9H3v6h3l5 4V5z",
  "M15.5 8.5a5 5 0 0 1 0 7",
  "M18.8 5.8a9 9 0 0 1 0 12.4",
];
const SPEAKER_MUTE_PATHS = [
  "M11 5L6 9H3v6h3l5 4V5z",
  "M22 9l-6 6",
  "M16 9l6 6",
];
export const CLOCK_ICON_PATHS = [
  "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z",
  "M12 6v6l4 2",
];

function setSpeakerIcon(btn, vol) {
  btn.replaceChildren(makeSvgIcon(vol === 0 ? SPEAKER_MUTE_PATHS : SPEAKER_ON_PATHS, 15));
}

export function isDraggingControl() {
  return _draggingSeek || _draggingVolume;
}

export function buildStars(track, onRate) {
  const current = Number(track.rating_stars || Math.round((track.user_rating || 0) / 2) || 0);
  const wrap = h("div", {
    class: "np-stars",
    role: "group",
    "aria-label": `Rate ${track.title || "track"} (${current} of 5 stars)`,
  });
  for (let s = 1; s <= 5; s++) {
    const filled = s <= current;
    const nextStars = s === current ? 0 : s;
    wrap.append(h("button", {
      type: "button",
      class: `np-star ${filled ? "filled" : ""}`,
      disabled: !canEdit(),
      "aria-pressed": filled ? "true" : "false",
      "aria-label": nextStars === 0 ? `Clear ${s}-star rating` : `Rate ${s} star${s === 1 ? "" : "s"}`,
      title: !canEdit()
        ? READ_ONLY_HINT
        : (nextStars === 0 ? "Tap again to clear rating" : `Rate ${s} star${s === 1 ? "" : "s"}`),
      onclick: () => onRate(track, nextStars),
    }, "★"));
  }
  return wrap;
}

function buildVolumePopover(track, sliderEl, valEl, volBtn, onVolume) {
  const curVol = typeof track.volume === "number" ? track.volume : 50;
  sliderEl.value = String(curVol);
  valEl.textContent = `${curVol}%`;
  const syncUI = (v) => {
    sliderEl.value = String(v);
    valEl.textContent = `${v}%`;
    setSpeakerIcon(volBtn, v);
    volBtn.title = `Volume: ${v}%`;
  };
  sliderEl.addEventListener("pointerdown", () => { _draggingVolume = true; });
  sliderEl.addEventListener("pointerup", () => { _draggingVolume = false; });
  sliderEl.addEventListener("input", () => {
    const v = Math.max(0, Math.min(100, Math.round(Number(sliderEl.value))));
    syncUI(v);
    onVolume(track, v, false);
  });
  sliderEl.addEventListener("change", () => { _draggingVolume = false; });

  const stepBtn = (delta, glyph, label) => h("button", {
    type: "button",
    class: "np-vol-step",
    "aria-label": label,
    title: label,
    onclick: () => {
      const next = Math.max(0, Math.min(100, Math.round(Number(sliderEl.value)) + delta));
      syncUI(next);
      onVolume(track, next, true);
    },
  }, glyph);

  return h("div", { class: "np-vol-pop", role: "group", "aria-label": "Volume slider" },
    stepBtn(-5, "−", "Decrease volume 5%"),
    sliderEl,
    stepBtn(5, "+", "Increase volume 5%"),
    valEl
  );
}

export function buildPlaybackControls(track, { showVolume, onToggleVolume, onCommand, onVolume }) {
  if (!track || !track.controllable || !track.control_backend || !track.control_target) return null;
  const paused = track.state === "paused";
  const btn = (cmd, label, cls = "") => h("button", {
    type: "button",
    class: `np-transport-btn ${cls}`.trim(),
    "aria-label": label,
    title: label,
    onclick: () => onCommand(track, cmd),
  }, makeTransportIcon(cmd, 15));

  const volLabel = typeof track.volume === "number" ? `Volume: ${track.volume}%` : "Adjust volume";
  const volBtn = h("button", {
    type: "button",
    class: `np-transport-btn np-vol-btn ${showVolume ? "active" : ""}`.trim(),
    "aria-expanded": showVolume ? "true" : "false",
    "aria-label": volLabel,
    title: volLabel,
    onclick: onToggleVolume,
  });
  setSpeakerIcon(volBtn, track.volume);

  const transport = h("div", { class: "np-transport", role: "group", "aria-label": "Playback controls" },
    btn("previous", "Previous track"),
    btn(paused ? "play" : "pause", paused ? "Play" : "Pause", "np-play-toggle"),
    btn("next", "Next track"),
    volBtn
  );
  if (!showVolume) return transport;

  const sliderEl = h("input", { type: "range", class: "np-vol-slider", min: "0", max: "100", step: "1", "aria-label": "Volume" });
  const valEl = h("span", { class: "np-vol-val" });
  return h("div", { class: "np-transport-wrap" }, transport, buildVolumePopover(track, sliderEl, valEl, volBtn, onVolume));
}

export function formatTrackTime(ms) {
  const totalSec = Math.max(0, Math.floor((Number(ms) || 0) / 1000));
  const hrs = Math.floor(totalSec / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  const pad = (n) => String(n).padStart(2, "0");
  return hrs > 0 ? `${hrs}:${pad(mins)}:${pad(secs)}` : `${mins}:${pad(secs)}`;
}

function trackKey(t) {
  return `${t.source || ""}|${t.control_target || ""}|${t.player_label || ""}`;
}

export function syncPlaybackClock(tracks, nowMs = Date.now()) {
  const liveKeys = new Set();
  for (const t of tracks) {
    const key = trackKey(t);
    liveKeys.add(key);
    const rawOffset = Math.max(0, Number(t.view_offset_ms) || 0);
    const paused = t.state === "paused";
    const dur = Math.max(0, Number(t.duration_ms) || 0);
    const prev = _anchors.get(key);

    if (!prev || prev.ratingKey !== t.rating_key) {
      _anchors.set(key, {
        ratingKey: t.rating_key,
        anchorOffsetMs: rawOffset,
        anchorDateMs: nowMs,
        lastRawOffsetMs: rawOffset,
        isPaused: paused,
      });
      continue;
    }

    const elapsedSinceAnchor = prev.isPaused ? 0 : Math.max(0, nowMs - prev.anchorDateMs);
    const predictedMs = dur > 0
      ? Math.min(dur, prev.anchorOffsetMs + elapsedSinceAnchor)
      : prev.anchorOffsetMs + elapsedSinceAnchor;

    if (paused) {
      const nextOff = rawOffset !== prev.lastRawOffsetMs ? rawOffset : predictedMs;
      _anchors.set(key, {
        ratingKey: t.rating_key,
        anchorOffsetMs: nextOff,
        anchorDateMs: nowMs,
        lastRawOffsetMs: rawOffset,
        isPaused: true,
      });
      continue;
    }

    if (prev.isPaused) {
      const resumeOff = Math.abs(rawOffset - prev.anchorOffsetMs) > 3000 ? rawOffset : prev.anchorOffsetMs;
      _anchors.set(key, {
        ratingKey: t.rating_key,
        anchorOffsetMs: resumeOff,
        anchorDateMs: nowMs,
        lastRawOffsetMs: rawOffset,
        isPaused: false,
      });
      continue;
    }

    // Playing on same track: ignore repeated stale heartbeats and <=3s jitter
    if (rawOffset === prev.lastRawOffsetMs) continue;
    const drift = rawOffset - predictedMs;
    if (Math.abs(drift) > 3000) {
      _anchors.set(key, {
        ratingKey: t.rating_key,
        anchorOffsetMs: rawOffset,
        anchorDateMs: nowMs,
        lastRawOffsetMs: rawOffset,
        isPaused: false,
      });
    } else {
      prev.lastRawOffsetMs = rawOffset;
    }
  }
  for (const k of _anchors.keys()) {
    if (!liveKeys.has(k)) _anchors.delete(k);
  }
}

export function setExplicitClockOffset(track, offsetMs, nowMs = Date.now()) {
  if (!track) return;
  const clamped = Math.max(0, Math.round(Number(offsetMs) || 0));
  _anchors.set(trackKey(track), {
    ratingKey: track.rating_key,
    anchorOffsetMs: clamped,
    anchorDateMs: nowMs,
    lastRawOffsetMs: clamped,
    isPaused: track.state === "paused",
  });
}

export function getLiveElapsedMs(track, nowMs = Date.now()) {
  const dur = Math.max(0, Number(track?.duration_ms) || 0);
  const a = track ? _anchors.get(trackKey(track)) : null;
  if (!a || a.ratingKey !== track.rating_key) {
    const raw = Math.max(0, Number(track?.view_offset_ms) || 0);
    return dur > 0 ? Math.min(dur, raw) : raw;
  }
  const extra = a.isPaused ? 0 : Math.max(0, nowMs - a.anchorDateMs);
  const val = a.anchorOffsetMs + extra;
  return dur > 0 ? Math.min(dur, Math.max(0, val)) : Math.max(0, val);
}

function paintProgress(refs, elapsedMs, durMs) {
  const clamped = Math.max(0, Math.min(durMs, Math.round(elapsedMs)));
  const pct = durMs > 0 ? Math.max(0, Math.min(100, (clamped / durMs) * 100)) : 0;
  refs.elapsedEl.textContent = formatTrackTime(clamped);
  refs.remainEl.textContent = `-${formatTrackTime(Math.max(0, durMs - clamped))}`;
  refs.slider.value = String(clamped);
  refs.slider.style.setProperty("--pct", `${pct.toFixed(2)}%`);
}

export function stopProgressTicker() {
  if (_tickTimer) {
    clearInterval(_tickTimer);
    _tickTimer = null;
  }
  _activeRefs = null;
}

export function buildProgressRow(track, { onSeek } = {}) {
  stopProgressTicker();
  const durMs = Math.max(0, Number(track?.duration_ms) || 0);
  if (!durMs || track?.source === "navidrome") return null;

  const canSeek = Boolean(onSeek && track.controllable && track.control_backend && track.control_target);
  const elapsedEl = h("span", { class: "np-time np-elapsed" });
  const remainEl = h("span", { class: "np-time np-remaining" });
  const slider = h("input", {
    type: "range",
    class: `np-seek-slider ${canSeek ? "seekable" : ""}`.trim(),
    min: "0",
    max: String(durMs),
    step: "1000",
    disabled: !canSeek,
    "aria-label": canSeek ? "Seek playback position" : "Playback progress",
  });

  const refs = { track, durMs, elapsedEl, remainEl, slider };
  paintProgress(refs, getLiveElapsedMs(track), durMs);

  if (canSeek) {
    let pendingMs = null;
    const finishDrag = () => {
      if (!_draggingSeek) return;
      _draggingSeek = false;
      if (pendingMs !== null) {
        const target = pendingMs;
        pendingMs = null;
        onSeek(target);
      }
    };
    slider.addEventListener("pointerdown", () => { _draggingSeek = true; });
    slider.addEventListener("input", () => {
      _draggingSeek = true;
      pendingMs = Math.max(0, Math.min(durMs, Math.round(Number(slider.value) || 0)));
      paintProgress(refs, pendingMs, durMs);
    });
    slider.addEventListener("pointerup", finishDrag);
    slider.addEventListener("change", () => {
      if (_draggingSeek) {
        finishDrag();
      } else {
        const target = Math.max(0, Math.min(durMs, Math.round(Number(slider.value) || 0)));
        paintProgress(refs, target, durMs);
        onSeek(target);
      }
    });
  }

  _activeRefs = refs;
  if (track.state !== "paused") {
    _tickTimer = setInterval(() => {
      if (!_activeRefs || !_activeRefs.slider.isConnected) {
        stopProgressTicker();
        return;
      }
      if (_draggingSeek) return;
      paintProgress(_activeRefs, getLiveElapsedMs(_activeRefs.track), _activeRefs.durMs);
    }, 1000);
  }

  return h("div", { class: "np-progress-row" }, elapsedEl, slider, remainEl);
}
