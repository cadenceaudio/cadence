import { $, store } from "./dom.js";

const STORAGE_KEY = "cadence_experience_mode";

export function getExperienceMode() {
  const saved = store.get(STORAGE_KEY);
  if (saved === "essentials" || saved === "advanced") return saved;
  // Existing paired sessions default to advanced; fresh browsers start in essentials.
  return store.get("cadence.key") ? "advanced" : "essentials";
}

export function isAdvancedExperience() {
  return getExperienceMode() === "advanced";
}

export function setExperienceMode(mode) {
  const next = mode === "essentials" ? "essentials" : "advanced";
  store.set(STORAGE_KEY, next);
  const sel = $("experienceMode");
  if (sel && sel.value !== next) sel.value = next;
  return next;
}

export function initExperienceMode(onChange) {
  const sel = $("experienceMode");
  if (!sel) return;
  sel.value = getExperienceMode();
  sel.addEventListener("change", () => {
    const next = setExperienceMode(sel.value);
    if (typeof onChange === "function") onChange(next);
  });
}
