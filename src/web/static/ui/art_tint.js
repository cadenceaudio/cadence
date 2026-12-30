/**
 * Theme-safe cover tint. The theme owns the chrome (--accent, --surface, --canvas, text, status colors);
 * art only sets a scoped --art on one element, mixed into that element's own surface at a low percentage.
 */
import { store } from "./dom.js";

export const TINT_LEVELS = [["off", "Off"], ["subtle", "Subtle"], ["rich", "Rich"]];
const MIX = { subtle: 10, rich: 18 };

export const isMonochromeActive = () =>
  typeof document !== "undefined" && document.documentElement?.dataset?.mono === "true";

export const tintLevel = () => {
  const v = store.get("cadence.arttint");
  return MIX[v] ? v : v === "off" ? "off" : "subtle";
};
export const setTintLevel = (v) => store.set("cadence.arttint", v);

function rgbToHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b), l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min, s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return [h * 60, s, l];
}

/** Average colour of an image, clamped to a mid lightness and moderate saturation so it can't clash. */
export function artColor(img) {
  try {
    const c = document.createElement("canvas");
    c.width = c.height = 16;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(img, 0, 0, 16, 16);
    const px = ctx.getImageData(0, 0, 16, 16).data;
    let r = 0, g = 0, b = 0, n = 0;
    for (let i = 0; i < px.length; i += 4) {
      const lum = (px[i] + px[i + 1] + px[i + 2]) / 3;
      if (px[i + 3] < 200 || lum < 20 || lum > 235) continue;
      r += px[i]; g += px[i + 1]; b += px[i + 2]; n++;
    }
    if (!n) return null;
    const [h, s, l] = rgbToHsl(r / n, g / n, b / n);
    return `hsl(${Math.round(h)} ${Math.round(Math.min(s, 0.6) * 100)}% ${Math.round(Math.max(0.35, Math.min(0.65, l)) * 100)}%)`;
  } catch (e) {
    return null;
  }
}

/** Tint `target` from `img`, or clear the tint when off, Monochrome is active, or colour can't be read. */
export function applyArtTint(target, img) {
  const level = tintLevel();
  const color = (level === "off" || isMonochromeActive()) ? null : artColor(img);
  if (!color) {
    target.style.removeProperty("--art");
    target.removeAttribute("data-art");
    return;
  }
  target.style.setProperty("--art", color);
  target.style.setProperty("--art-mix", `${MIX[level]}%`);
  target.setAttribute("data-art", level);
}

export function clearArtTint(target) {
  target.style.removeProperty("--art");
  target.removeAttribute("data-art");
}
