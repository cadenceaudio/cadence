import { h, $, api, store, toast } from "../../ui/dom.js";
import { TINT_LEVELS, tintLevel, setTintLevel, isMonochromeActive } from "../../ui/art_tint.js";
import { settingCard, settingGrid, settingGridRow } from "../../ui/settings_kit.js";

let cachedThemes = null;
async function loadThemes() {
  if (cachedThemes) return cachedThemes;
  try { cachedThemes = await (await fetch("/themes.json")).json(); }
  catch (e) { cachedThemes = []; }
  return cachedThemes;
}

function setHeaderTheme(themeId) {
  const sel = $("theme");
  if (sel) {
    sel.value = themeId;
    sel.dispatchEvent(new Event("change"));
  } else {
    store.set("cadence.theme_manual", "1");
    store.set("cadence.theme", themeId);
  }
}

function setHeaderMode(mode) {
  const sel = $("mode");
  if (sel) {
    sel.value = mode;
    sel.dispatchEvent(new Event("change"));
  } else {
    store.set("cadence.mode", mode);
  }
}

export async function renderThemeSettings() {
  const [themes, tpRes] = await Promise.all([
    loadThemes(),
    api("theme_pref").catch(() => ({})),
  ]);
  const themePref = (tpRes && tpRes.success) ? tpRes : { name: "Continuum Amber", use_24h: false };
  const activeId = store.get("cadence.theme") || (themes[0] && themes[0].id) || "cadenceSignature";
  const activeMode = store.get("cadence.mode") || "auto";

  const gallery = h("div", { class: "sc-palette-grid" });
  const renderGallery = (curId) => {
    gallery.replaceChildren(...themes.map((t) => {
      const lightBg = (t.light && t.light.canvas) || "#f5f5f5";
      const darkBg = (t.dark && t.dark.canvas) || t.surface || "#121214";
      const active = t.id === curId;
      return h("button", {
        type: "button",
        class: `sc-palette-card ${active ? "active" : ""}`,
        onclick: () => {
          setHeaderTheme(t.id);
          renderGallery(t.id);
          toast(`Theme set to ${t.name}`);
        },
      },
        h("div", { class: "row between", style: "width:100%" },
          h("span", { style: "font-weight:700;font-size:0.86rem" }, t.name),
          active ? h("span", { class: "chip sm accent" }, "Active") : null
        ),
        t.subtitle ? h("div", { class: "sc-help" }, t.subtitle) : null,
        h("div", { class: "sc-swatches" },
          h("span", { class: "sc-swatch-dot", style: `background:${t.accent}`, title: `Accent: ${t.accent}` }),
          t.accent2 ? h("span", { class: "sc-swatch-dot", style: `background:${t.accent2}`, title: `Secondary: ${t.accent2}` }) : null,
          h("span", { class: "sc-swatch-tile", style: `background:${darkBg}`, title: `Dark surface: ${darkBg}` }),
          h("span", { class: "sc-swatch-tile", style: `background:${lightBg}`, title: `Light surface: ${lightBg}` }),
          t.shape ? h("span", { class: "chip sm", style: "margin-left:auto" }, t.shape.toUpperCase()) : null
        )
      );
    }));
  };
  renderGallery(activeId);

  const modeSeg = h("div", { class: "sc-seg", role: "group" });
  const modeBtns = [["auto", "Auto"], ["dark", "Dark"], ["light", "Light"]].map(([m, label]) => {
    const b = h("button", {
      type: "button",
      "aria-pressed": String(m === activeMode),
      onclick: () => {
        setHeaderMode(m);
        for (const [mv, mb] of modeBtns) mb.setAttribute("aria-pressed", String(mv === m));
        toast(`Appearance: ${label}`);
      },
    }, label);
    return [m, b];
  });
  modeSeg.append(...modeBtns.map(([, b]) => b));

  const isMono = Boolean(themePref.mono || themePref.isMonochrome || isMonochromeActive());
  const tintSel = h("select", {
    "aria-label": "Cover Art Tint",
    disabled: isMono,
    onchange: (e) => { setTintLevel(e.target.value); toast(`Art tint set to ${e.target.value}`); },
  }, TINT_LEVELS.map(([v, l]) => h("option", { value: v, selected: v === tintLevel() }, l)));

  const paletteCard = settingCard({
    icon: "palette",
    accent: "var(--accent)",
    title: "Theme Studio & Palettes",
    subtitle: "Choose a studio palette and appearance mode for this browser, synced with host defaults.",
    actions: themePref.name ? h("span", { class: "chip sm accent" }, `Host: ${themePref.name}`) : null,
    children: [
      settingGrid(
        settingGridRow("Appearance Mode:", modeSeg, "Auto follows your OS dark/light preference."),
        settingGridRow("Clock Format:", h("span", { class: "chip sm" }, themePref.use_24h ? "24-Hour (13:30)" : "12-Hour (1:30 PM)"), "Synced from host display preferences."),
        settingGridRow("Cover Art Tint:", tintSel, isMono ? "Disabled while a Monochrome theme is active." : "Subtly mixes dominant album art color into Picks previews.")
      ),
      h("div", { class: "sc-divider" }),
      gallery,
    ],
  });

  return [paletteCard];
}
