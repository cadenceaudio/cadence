import { h, api } from "../ui/dom.js";
import { renderSourcesSettings } from "./settings/sources.js";
import { renderAiSettings } from "./settings/ai.js";
import { renderCadenceSettings } from "./settings/cadence.js";
import { renderFitnessSettings } from "./settings/fitness.js";
import { renderThemeSettings } from "./settings/theme.js";
import { renderHelpSettings } from "./settings/help.js";
import { renderVaultAdminSettings } from "./settings/vault_admin.js";

let _prefetched = false;
export function prefetchSettingsData() {
  if (_prefetched) return;
  _prefetched = true;
  for (const ep of ["app_settings", "status", "models_catalog", "theme_pref"]) {
    api(ep).catch(() => {});
  }
}

export async function renderSettingsView(section = "sources") {
  prefetchSettingsData();
  if (section === "theme") {
    return h("div", { class: "settings-stack" }, ...(await renderThemeSettings()));
  }
  if (section === "help") {
    return h("div", { class: "settings-stack" }, ...renderHelpSettings());
  }
  if (section === "vault") {
    return h("div", { class: "settings-stack" }, ...(await renderVaultAdminSettings()));
  }

  const needCatalog = section === "ai" || section === "cadence" || section === "fitness";
  const [cfgRes, stRes, catRes] = await Promise.all([
    api("app_settings"),
    api("status"),
    needCatalog ? api("models_catalog").catch(() => ({})) : Promise.resolve({}),
  ]);

  const ctx = {
    cfg: (cfgRes && cfgRes.settings) || {},
    specs: (cfgRes && cfgRes.spec) || [],
    st: stRes.status || stRes || {},
    catalog: (catRes && catRes.models) || [],
  };

  let nodes = [];
  if (section === "ai") nodes = renderAiSettings(ctx);
  else if (section === "cadence") nodes = renderCadenceSettings(ctx);
  else if (section === "fitness") nodes = renderFitnessSettings(ctx);
  else nodes = renderSourcesSettings(ctx);

  return h("div", { class: "settings-stack" }, ...nodes);
}

export const renderSettingsSection = (section) => () => renderSettingsView(section);
