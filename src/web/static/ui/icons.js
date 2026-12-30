import { h } from "./dom.js";

export const _svg = (body, size = 24) =>
  `<svg viewBox="0 0 24 24" width="${size}" height="${size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

export const TAB_ICONS = {
  create: _svg('<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 16v4M17 18h4"/>'),
  staged: _svg('<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>'),
  pulse: _svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  library: _svg('<path d="M4 6h16M4 12h16M4 18h16"/>'),
  discover: _svg('<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>'),
  fitness: _svg('<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>'),
  shootout: _svg('<path d="M14.5 4L20 9.5l-9.5 9.5-5.5.5.5-5.5z"/><path d="M4 20l3-3M17 7l-2-2"/>'),
  settings: _svg('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'),
  connections: _svg('<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>'),
  status: _svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="3" fill="currentColor"/>'),
  "settings-sources": _svg('<path d="M3 10l9-7 9 7v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>'),
  "settings-ai": _svg('<path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z"/><path d="M19 16v4M17 18h4"/>'),
  "settings-cadence": _svg('<path d="M12 3v3M4.9 6.9l2.1 2.1M19.1 6.9l-2.1 2.1M3 14h18M17 14a5 5 0 0 0-10 0M5 18h14"/>'),
  "settings-fitness": _svg('<path d="M6 7v10M18 7v10M3 10v4M21 10v4M6 12h12"/>'),
  "settings-theme": _svg('<circle cx="13.5" cy="6.5" r=".8" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".8" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".8" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".8" fill="currentColor"/><path d="M12 2a10 10 0 0 0-10 10c0 4.4 3.6 8 8 8 1.2 0 2-.8 2-2 0-.6-.2-1.1-.6-1.5-.4-.4-.6-.9-.6-1.5 0-1.1.9-2 2-2h2.2a5 5 0 0 0 5-5c0-4.4-4.5-6-8-6z"/>'),
  "settings-connections": _svg('<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/><polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/>'),
  "settings-status": _svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 13h3l2-4 2 6 2-2h1"/>'),
  "settings-help": _svg('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 0 1 4.9.8c0 1.7-2.4 2.2-2.4 3.7"/><circle cx="12" cy="17.2" r=".7" fill="currentColor"/>'),
};

export const VIBE_ICONS = {
  "figure.run": _svg('<path d="M19 17v4M15 11l4 2-2 4-4-2zM5 8l4 2 2-4-4-2z"/><circle cx="13" cy="4" r="2"/><path d="M7 21l3-6 4 2 3-5"/>', 20),
  "dumbbell.fill": _svg('<path d="M6 5v14M18 5v14M3 8v8M21 8v8M6 12h12" stroke-width="2.2"/>', 20),
  "bolt.fill": _svg('<polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" fill="currentColor"/>', 20),
  "waveform": _svg('<path d="M3 12h2M7 8v8M11 4v16M15 6v12M19 9v6M21 12h1"/>', 20),
  "sun.max.fill": _svg('<circle cx="12" cy="12" r="5" fill="currentColor"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/>', 20),
  "moon.stars.fill": _svg('<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" fill="currentColor"/>', 20),
  "sparkles": _svg('<path d="M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2zM19 16l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z"/>', 20),
  "waveform.path.ecg": _svg('<path d="M3 12h4l2-6 4 12 3-8 2 4h4" stroke-width="2"/>', 20),
  "brain.head.profile": _svg('<path d="M9.5 2A4.5 4.5 0 0 0 5 6.5c0 1.2.5 2.3 1.3 3.1A7 7 0 0 0 4 16v3h5l1 2h4l1-2h1a5 5 0 0 0 5-5c0-1.8-1-3.4-2.5-4.3A4.5 4.5 0 0 0 16 2a4.5 4.5 0 0 0-4.5 2.5A4.5 4.5 0 0 0 9.5 2z"/>', 20),
  "leaf.fill": _svg('<path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 21 3c-1.5 4-2 5.5-3.1 11.2A7 7 0 0 1 11 20z" fill="currentColor"/><path d="M2 21c0-4 4-8 9-9"/>', 20),
  "sunrise.fill": _svg('<path d="M12 2v4M4.93 10.93l2.83-2.83M19.07 10.93l-2.83-2.83M2 18h20M20 18a8 8 0 1 0-16 0"/>', 20),
  "building.columns.fill": _svg('<path d="M4 10h16M4 14h16M4 18h16M2 21h20M12 2L2 7h20z"/>', 20),
};

export const GENERAL_ICONS = {
  weather: _svg('<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9z"/>', 18),
  heart: _svg('<path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/>', 18),
  dumbbell: _svg('<path d="m6.5 6.5 11 11M3 21l3-3M9 15l3-3M15 9l3-3M18 3l3 3M2 18l4 4M18 2l4 4"/>', 18),
  check: _svg('<polyline points="20 6 9 17 4 12"/>', 16),
  clock: _svg('<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>', 16),
  swap: _svg('<path d="m16 3 4 4-4 4M20 7H4M8 21l-4-4 4-4M4 17h16"/>', 16),
  plus: _svg('<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>', 16),
  refresh: _svg('<path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/><path d="M16 21h5v-5"/>', 16),
  export: _svg('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>', 16),
  external: _svg('<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14L21 3"/>', 14),
  star: _svg('<polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"/>', 16),
  bridge: _svg('<path d="M4 19c4-10 12-10 16 0M4 19v-3M20 19v-3M12 10v9"/>', 16),
  trash: _svg('<polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>', 16),
  sparkles: _svg('<path d="M12 3l2 5 5 2-5 2-2 5-2-5-5-2 5-2zM19 16l1 2.5 2.5 1-2.5 1-1 2.5-1-2.5-2.5-1 2.5-1z"/>', 16),
  chart: _svg('<path d="M3 3v18h18M7 16l4-6 4 4 5-8" stroke-width="2"/>', 18),
  arrowDown: _svg('<path d="M12 5v14M19 12l-7 7-7-7"/>', 14),
  arrowRight: _svg('<path d="M5 12h14M12 5l7 7-7 7"/>', 14),
  chevronDown: _svg('<polyline points="6 9 12 15 18 9"/>', 14),
  chevronUp: _svg('<polyline points="18 15 12 9 6 15"/>', 14),
  thumbsUp: _svg('<path d="M7 10v12H3V10h4zm4 12h6.3a2 2 0 0 0 2-1.7l1.2-7A2 2 0 0 0 18.5 11H14V6.5A2.5 2.5 0 0 0 11.5 4L7 10"/>', 13),
  thumbsDown: _svg('<path d="M17 14V2h4v12h-4zm-4-12H6.7a2 2 0 0 0-2 1.7l-1.2 7A2 2 0 0 0 5.5 13H10v4.5A2.5 2.5 0 0 0 12.5 20L17 14"/>', 13),
  server: _svg('<rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/><circle cx="7" cy="7" r=".8" fill="currentColor"/><circle cx="7" cy="17" r=".8" fill="currentColor"/>', 18),
  shield: _svg('<path d="M12 2l7 4v6c0 5-3.5 8.5-7 10-3.5-1.5-7-5-7-10V6z"/>', 18),
  sliders: _svg('<line x1="4" y1="7" x2="20" y2="7"/><line x1="4" y1="12" x2="20" y2="12"/><line x1="4" y1="17" x2="20" y2="17"/><circle cx="9" cy="7" r="2" fill="var(--surface)"/><circle cx="15" cy="12" r="2" fill="var(--surface)"/><circle cx="10" cy="17" r="2" fill="var(--surface)"/>', 18),
  help: _svg('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 0 1 4.9.8c0 1.7-2.4 2.2-2.4 3.7"/><circle cx="12" cy="17.2" r=".7" fill="currentColor"/>', 16),
  sun: _svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>', 15),
  sunrise: _svg('<path d="M12 3v3M4.9 7.9l2.1 2.1M19.1 7.9l-2.1 2.1M3 16h18M17 16a5 5 0 0 0-10 0"/>', 15),
  moon: _svg('<path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/>', 15),
  palette: _svg('<circle cx="13.5" cy="6.5" r=".8" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".8" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".8" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".8" fill="currentColor"/><path d="M12 2a10 10 0 0 0-10 10c0 4.4 3.6 8 8 8 1.2 0 2-.8 2-2 0-.6-.2-1.1-.6-1.5-.4-.4-.6-.9-.6-1.5 0-1.1.9-2 2-2h2.2a5 5 0 0 0 5-5c0-4.4-4.5-6-8-6z"/>', 18),
};

export function appIcon(name, size = 16) {
  const span = h("span", { class: `app-icon icon-${name}`, "aria-hidden": "true" });
  if (GENERAL_ICONS[name]) {
    span.innerHTML = GENERAL_ICONS[name];
  } else if (TAB_ICONS[name]) {
    span.innerHTML = TAB_ICONS[name];
  } else {
    span.textContent = "•";
  }
  return span;
}

export function tabIcon(id, glyph) {
  const span = h("span", { class: "ico", "aria-hidden": "true" });
  if (TAB_ICONS[id]) {
    span.innerHTML = TAB_ICONS[id];
  } else {
    span.textContent = glyph || "•";
  }
  return span;
}

export function vibeIcon(iconName) {
  const span = h("span", { class: "vibe-icon", "aria-hidden": "true" });
  if (VIBE_ICONS[iconName]) {
    span.innerHTML = VIBE_ICONS[iconName];
  } else {
    span.innerHTML = TAB_ICONS.pulse;
  }
  return span;
}
