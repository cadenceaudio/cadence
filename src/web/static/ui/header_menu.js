import { $ } from "./dom.js";
import { initExperienceMode } from "./experience_mode.js";
import { nav } from "./router.js";

/**
 * Compact header overflow menu for mobile portrait and short landscape viewports.
 * Desktop keeps #headerMenuTray as `display: contents` so controls stay inline.
 */
export function initHeaderMenu() {
  const btn = $("headerMenuBtn");
  const tray = $("headerMenuTray");
  if (!btn || !tray) return;

  const close = () => {
    tray.classList.remove("open");
    btn.setAttribute("aria-expanded", "false");
  };

  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const opening = !tray.classList.contains("open");
    tray.classList.toggle("open", opening);
    btn.setAttribute("aria-expanded", opening ? "true" : "false");
  });

  document.addEventListener("click", (e) => {
    if (tray.classList.contains("open") && !tray.contains(e.target) && e.target !== btn) {
      close();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && tray.classList.contains("open")) close();
  });

  const logout = $("logout");
  if (logout) logout.addEventListener("click", close);

  initExperienceMode((mode) => {
    const cur = location.hash.replace("#", "").split("?")[0] || "create";
    if (mode === "essentials" && cur === "status") {
      location.hash = "settings";
    } else {
      nav(cur);
    }
  });
}
