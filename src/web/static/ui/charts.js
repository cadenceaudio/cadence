import { h } from "./dom.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v != null && v !== false) el.setAttribute(k, String(v));
  }
  for (const c of kids.flat()) {
    if (c != null && c !== false) {
      el.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
  }
  return el;
}

/**
 * Renders an SVG Energy & Loudness narrative arc across a playlist sequence.
 */
export function svgArcChart(tracks, width = 600, height = 120) {
  if (!tracks || tracks.length < 2) return null;
  const padding = 24;
  const w = width - padding * 2;
  const h_chart = height - padding * 2;

  const pts = tracks.map((t, i) => {
    const rawEnergy = t.energy ?? t.acoustic_energy_score ?? (0.3 + (i / tracks.length) * 0.4);
    const x = padding + (i / (tracks.length - 1)) * w;
    const y = padding + (1.0 - Math.max(0.05, Math.min(0.95, rawEnergy))) * h_chart;
    return { x, y, energy: rawEnergy, title: t.title };
  });

  let pathD = `M ${pts[0].x} ${pts[0].y}`;
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[i];
    const p1 = pts[i + 1];
    const mx = (p0.x + p1.x) / 2;
    pathD += ` C ${mx} ${p0.y}, ${mx} ${p1.y}, ${p1.x} ${p1.y}`;
  }

  const fillD = `${pathD} L ${pts[pts.length - 1].x} ${height - padding} L ${pts[0].x} ${height - padding} Z`;

  const dots = pts.map((p, i) =>
    svgEl("circle", {
      cx: p.x.toFixed(1),
      cy: p.y.toFixed(1),
      r: "4",
      class: "chart-dot",
      "data-title": p.title || "",
      "data-idx": String(i + 1),
    })
  );

  const grad = svgEl("linearGradient", { id: "arcGrad", x1: "0%", y1: "0%", x2: "0%", y2: "100%" },
    svgEl("stop", { offset: "0%", "stop-color": "var(--accent)", "stop-opacity": "0.35" }),
    svgEl("stop", { offset: "100%", "stop-color": "var(--accent)", "stop-opacity": "0.0" })
  );

  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, class: "arc-chart-svg", preserveAspectRatio: "none" },
    svgEl("defs", {}, grad),
    svgEl("line", { x1: padding, y1: height - padding, x2: width - padding, y2: height - padding, stroke: "currentColor", "stroke-opacity": "0.15", "stroke-dasharray": "4 4" }),
    svgEl("path", { d: fillD, fill: "url(#arcGrad)" }),
    svgEl("path", { d: pathD, fill: "none", stroke: "var(--accent)", "stroke-width": "2.5", "stroke-linecap": "round" }),
    ...dots
  );

  return h("div", { class: "arc-chart-container" }, svg);
}

/**
 * Circadian 24-hour solar arc showing solar phases and user's current circadian alignment.
 */
export function circadianChart(daypart = "Day", currentHour = 14) {
  const width = 320;
  const height = 90;
  const cx = 160;
  const cy = 85;
  const r = 70;

  const numHour = typeof currentHour === "number" && !isNaN(currentHour) ? currentHour : 14;
  const angleDeg = -180 + (Math.max(0, Math.min(24, numHour)) / 24) * 180;
  const rad = (angleDeg * Math.PI) / 180;
  const sunX = cx + r * Math.cos(rad);
  const sunY = cy + r * Math.sin(rad);

  const grad = svgEl("linearGradient", { id: "circGrad", x1: "0%", y1: "0%", x2: "100%", y2: "0%" },
    svgEl("stop", { offset: "0%", "stop-color": "var(--accent2)", "stop-opacity": "0.3" }),
    svgEl("stop", { offset: "50%", "stop-color": "var(--accent)", "stop-opacity": "0.8" }),
    svgEl("stop", { offset: "100%", "stop-color": "var(--accent2)", "stop-opacity": "0.3" })
  );

  const svg = svgEl("svg", { viewBox: `0 0 ${width} ${height}`, class: "circadian-svg" },
    svgEl("defs", {}, grad),
    svgEl("path", { d: "M 90 85 A 70 70 0 0 1 230 85", fill: "none", stroke: "url(#circGrad)", "stroke-width": "3", "stroke-dasharray": "3 3" }),
    svgEl("circle", { cx: sunX.toFixed(1), cy: sunY.toFixed(1), r: "6", fill: "var(--accent)", class: "circadian-sun" }),
    svgEl("text", { x: "160", y: "45", "text-anchor": "middle", class: "circadian-label", fill: "var(--text)" }, String(daypart))
  );

  return h("div", { class: "circadian-chart" }, svg);
}

/**
 * Head-to-head model win rate bar.
 */
export function winRateChart(geminiWins = 10, chatgptWins = 8, claudeWins = 0) {
  const total = Math.max(1, geminiWins + chatgptWins + claudeWins);
  const pctG = Math.round((geminiWins / total) * 100);
  const pctO = Math.round((chatgptWins / total) * 100);
  const pctC = Math.max(0, 100 - pctG - pctO);

  return h("div", { class: "win-rate-container" },
    h("div", { class: "win-rate-bar", style: "display:flex;height:12px;border-radius:6px;overflow:hidden;background:var(--surface2)" },
      h("div", { class: "bar-seg gemini", style: `width:${pctG}%;background:var(--accent)` }),
      h("div", { class: "bar-seg openai", style: `width:${pctO}%;background:var(--ok)` }),
      claudeWins > 0 ? h("div", { class: "bar-seg claude", style: `width:${pctC}%;background:var(--warn)` }) : null
    ),
    h("div", { class: "row between", style: "margin-top:6px;font-size:0.82rem;color:var(--muted)" },
      h("span", {}, `Gemini ${pctG}% (${geminiWins} wins)`),
      h("span", {}, `ChatGPT ${pctO}% (${chatgptWins} wins)`),
      claudeWins > 0 ? h("span", {}, `Claude ${pctC}% (${claudeWins} wins)`) : null
    )
  );
}

/**
 * Mini sparkline for stats telemetry.
 */
export function sparkline(values = [4, 6, 8, 5, 9, 12, 14], width = 90, height = 24, color = "var(--accent)") {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = Math.max(1, max - min);

  const pts = values.map((v, i) => {
    const x = (i / (values.length - 1)) * width;
    const y = height - ((v - min) / range) * (height - 4) - 2;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  return svgEl("svg", { viewBox: `0 0 ${width} ${height}`, width: String(width), height: String(height), class: "sparkline-svg" },
    svgEl("polyline", { points: pts.join(" "), fill: "none", stroke: color, "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round" })
  );
}
