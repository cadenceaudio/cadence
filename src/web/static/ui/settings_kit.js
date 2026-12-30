import { h, api, optionsEl } from "./dom.js";
import { toast } from "./toast.js";
import { canEdit, READ_ONLY_HINT } from "./permissions.js";
import { appIcon } from "./icons.js";
import { showSheet } from "./sheet.js";

export async function saveSetting(key, value, ctxCfg = null) {
  const res = await api("app_settings_update", { values: { [key]: value } });
  if (!res.success) throw new Error(res.error || "Could not save setting");
  if (ctxCfg) ctxCfg[key] = value;
}

export function settingStatusChip(editable = true) {
  if (!editable) {
    return h("span", { class: "chip sm", title: "Configured on the host server" }, "Host-managed");
  }
  return canEdit()
    ? h("span", { class: "chip sm ok" }, "Auto-saved")
    : h("span", { class: "chip sm warn", title: READ_ONLY_HINT }, "Read-only device");
}

export function settingCard({
  icon = "settings",
  accent = "#0a84ff",
  title,
  subtitle = "",
  actions = null,
  helpTitle = "",
  helpBody = null,
  children = [],
}) {
  const badge = h("span", {
    class: "sc-icon-badge",
    style: `color:${accent};background:color-mix(in srgb, ${accent} 16%, transparent)`,
  }, appIcon(icon));

  const right = [];
  if (actions) right.push(...(Array.isArray(actions) ? actions.filter(Boolean) : [actions]));
  if (helpBody) {
    const qBtn = h("button", {
      type: "button",
      class: "btn ghost sm sc-help-btn",
      title: helpTitle || `${title} Help`,
      "aria-label": helpTitle || `${title} Help`,
      onclick: () => showSheet(helpTitle || title, typeof helpBody === "function" ? helpBody() : helpBody, { modal: true, icon }),
    }, "?");
    right.push(qBtn);
  }

  return h("section", { class: "card sc-card" },
    h("div", { class: "sc-head" },
      h("div", { class: "sc-head-left" },
        badge,
        h("div", { class: "sc-title-wrap" },
          h("h2", { class: "sc-title" }, title),
          subtitle ? h("p", { class: "sc-sub" }, subtitle) : null
        )
      ),
      right.length ? h("div", { class: "sc-head-right" }, ...right) : null
    ),
    ...children.filter(Boolean)
  );
}

export function settingGrid(...rows) {
  return h("div", { class: "sc-grid" }, ...rows.flat().filter(Boolean));
}

export function settingGridRow(label, controlEl, help = "") {
  const nodes = [controlEl];
  if (help) {
    nodes.push(typeof help === "string" ? h("div", { class: "sc-help" }, help) : help);
  }
  return [
    h("div", { class: "sc-label" }, label),
    h("div", { class: "sc-control-col" }, ...nodes),
  ];
}

export function checkboxRow(title, help, checked, onChange) {
  const id = "chk_" + Math.random().toString(36).slice(2, 8);
  const input = h("input", { type: "checkbox", id, checked: !!checked });
  if (!canEdit()) { input.disabled = true; input.title = READ_ONLY_HINT; }
  input.onchange = async () => {
    const next = input.checked;
    try { await onChange(next); toast("Saved"); }
    catch (e) { input.checked = !next; toast(e.message); }
  };
  return h("div", { class: "sc-check-row" },
    input,
    h("div", { style: "min-width:0;flex:1" },
      h("label", { class: "sc-check-title", for: id }, title),
      help ? h("div", { class: "sc-help", style: "margin-top:2px" }, help) : null
    )
  );
}

export function settingSwitchControl(key, checked, ctxCfg = null, onUpdated = null) {
  const el = h("input", { type: "checkbox", role: "switch", class: "switch", checked: !!checked });
  if (!canEdit()) { el.disabled = true; el.title = READ_ONLY_HINT; }
  el.onchange = async () => {
    const next = el.checked;
    try {
      await saveSetting(key, next, ctxCfg);
      if (onUpdated) onUpdated(next);
      toast("Saved");
    } catch (e) {
      el.checked = !next;
      toast(e.message);
    }
  };
  return el;
}

export function settingSelectControl(key, pairs, currentVal, ctxCfg = null, { toNative = (v) => v, onUpdated = null, title = "" } = {}) {
  const valStr = String(currentVal ?? "");
  const list = pairs.some(([v]) => String(v) === valStr) ? pairs : [[valStr, valStr], ...pairs];
  const sel = optionsEl(list, valStr);
  if (title) sel.title = title;
  if (!canEdit()) { sel.disabled = true; sel.title = READ_ONLY_HINT; }
  let last = sel.value;
  sel.onchange = async () => {
    try {
      const native = toNative(sel.value);
      await saveSetting(key, native, ctxCfg);
      last = sel.value;
      if (onUpdated) onUpdated(native);
      toast("Saved");
    } catch (e) {
      sel.value = last;
      toast(e.message);
    }
  };
  return sel;
}

export function settingSegmented(key, options, currentVal, ctxCfg = null, { captionFn = null, onUpdated = null } = {}) {
  let active = String(currentVal ?? "");
  const cap = captionFn ? h("div", { class: "sc-help" }, captionFn(active)) : null;
  const group = h("div", { class: "sc-seg", role: "group" });
  const btns = options.map(([val, label]) => {
    const b = h("button", {
      type: "button",
      "aria-pressed": String(String(val) === active),
      disabled: !canEdit(),
      title: canEdit() ? label : READ_ONLY_HINT,
      onclick: async () => {
        if (String(val) === active) return;
        const prev = active;
        setActive(String(val));
        try {
          await saveSetting(key, val, ctxCfg);
          if (onUpdated) onUpdated(val);
          toast("Saved");
        } catch (e) {
          setActive(prev);
          toast(e.message);
        }
      },
    }, label);
    return [String(val), b];
  });
  function setActive(v) {
    active = v;
    for (const [val, b] of btns) b.setAttribute("aria-pressed", String(val === v));
    if (cap && captionFn) cap.textContent = captionFn(v);
  }
  group.append(...btns.map(([, b]) => b));
  return h("div", { style: "display:flex;flex-direction:column;gap:5px;align-items:flex-start" }, group, cap);
}

export function formatDurationBadge(mins) {
  const m = Number(mins) || 60;
  if (m < 60) return `${m}m (${m} mins)`;
  const hrs = Math.floor(m / 60);
  const rem = m % 60;
  const label = rem ? `${hrs}h ${rem}m` : `${hrs}h`;
  return `${label} (${m} mins)`;
}

export function durationSliderControl(key, currentMins, ctxCfg = null, { min = 15, max = 480, presets = [15, 30, 45, 60, 75, 90, 120, 180, 240, 300, 360, 420, 480], formatLabel = formatDurationBadge } = {}) {
  let val = Math.max(min, Math.min(max, Number(currentMins) || 60));
  const range = h("input", { type: "range", min: String(min), max: String(max), step: "15", value: String(val) });
  const presetList = presets.includes(val) ? presets : [...presets, val].sort((a, b) => a - b);
  const pill = h("select", { class: "sc-duration-pill", "aria-label": "Duration preset" },
    presetList.map((m) => h("option", { value: String(m), selected: m === val }, formatLabel(m)))
  );
  if (!canEdit()) { range.disabled = true; pill.disabled = true; range.title = READ_ONLY_HINT; pill.title = READ_ONLY_HINT; }

  const commit = async (next, prev) => {
    try { await saveSetting(key, next, ctxCfg); val = next; toast("Saved"); }
    catch (e) { range.value = String(prev); pill.value = String(prev); toast(e.message); }
  };
  range.oninput = () => {
    const v = Number(range.value);
    if (![...pill.options].some((o) => Number(o.value) === v)) {
      pill.append(h("option", { value: String(v) }, formatLabel(v)));
    }
    pill.value = String(v);
  };
  range.onchange = () => commit(Number(range.value), val);
  pill.onchange = () => {
    const next = Number(pill.value);
    range.value = String(next);
    commit(next, val);
  };

  return h("div", { class: "sc-slider-row" },
    h("span", { class: "sc-slider-bound" }, `${min}m`),
    range,
    h("span", { class: "sc-slider-bound" }, `${Math.round(max / 60)}h`),
    pill
  );
}

export function settingTimeControl(key, currentVal, ctxCfg = null) {
  const el = h("input", { type: "time", value: currentVal || "07:00" });
  if (!canEdit()) { el.disabled = true; el.title = READ_ONLY_HINT; }
  let last = el.value;
  el.onchange = async () => {
    if (!el.value) { el.value = last; return; }
    try { await saveSetting(key, el.value, ctxCfg); last = el.value; toast("Saved"); }
    catch (e) { el.value = last; toast(e.message); }
  };
  return el;
}

export function settingTextControl(key, currentVal, ctxCfg = null, { type = "text", min = null, max = null, placeholder = "" } = {}) {
  const isNum = type === "number";
  const el = h("input", { type, value: String(currentVal ?? ""), placeholder });
  if (isNum && min != null) el.min = String(min);
  if (isNum && max != null) el.max = String(max);
  if (!canEdit()) { el.disabled = true; el.title = READ_ONLY_HINT; }
  let last = el.value;
  el.onchange = async () => {
    const next = isNum ? parseInt(el.value, 10) : el.value;
    try { await saveSetting(key, next, ctxCfg); last = el.value; toast("Saved"); }
    catch (e) { el.value = last; toast(e.message); }
  };
  return el;
}

export function modelSelectControl(key, catalog, currentVal, ctxCfg = null, { provider = null, includeDefault = false, includeLocal = false, onUpdated = null } = {}) {
  const models = Array.isArray(catalog) ? catalog : [];
  const val = String(currentVal ?? (includeDefault ? "default" : ""));
  const sel = h("select", {});
  if (includeDefault) sel.append(h("option", { value: "default", selected: val === "default" }, "Default Active Provider"));
  if (includeLocal) sel.append(h("option", { value: "local", selected: val === "local" }, "Smart Local (Offline / Fallback)"));

  const filtered = provider ? models.filter((m) => m.provider === provider) : models;
  const groups = new Map();
  for (const m of filtered) {
    const grp = m.provider_label || m.provider || "Models";
    if (!groups.has(grp)) groups.set(grp, []);
    groups.get(grp).push(m);
  }
  const fmtModel = (m) => {
    const parts = [m.label || m.id];
    if (m.verdict === "recommended") parts.push("★ Recommended");
    else if (m.verdict === "caution" || m.verdict === "short_mixes") parts.push("⚠ Caution");
    if (m.cost) parts.push(m.cost);
    return parts.join(" · ");
  };

  if (provider || groups.size <= 1) {
    for (const m of filtered) sel.append(h("option", { value: m.id, selected: m.id === val }, fmtModel(m)));
  } else {
    for (const [grpLabel, items] of groups.entries()) {
      const og = h("optgroup", { label: grpLabel },
        ...items.map((m) => h("option", { value: m.id, selected: m.id === val }, fmtModel(m)))
      );
      sel.append(og);
    }
  }
  if (val && ![...sel.options].some((o) => o.value === val)) {
    sel.append(h("option", { value: val, selected: true }, val));
  }
  if (!canEdit()) { sel.disabled = true; sel.title = READ_ONLY_HINT; }
  let last = sel.value;
  sel.onchange = async () => {
    try {
      await saveSetting(key, sel.value, ctxCfg);
      last = sel.value;
      if (onUpdated) onUpdated(sel.value);
      toast("Saved");
    } catch (e) {
      sel.value = last;
      toast(e.message);
    }
  };
  return sel;
}

export function chipListInput(key, initialItems, ctxCfg = null, placeholder = "Add item…") {
  let items = Array.isArray(initialItems) ? [...initialItems] : [];
  const chipsRow = h("div", { class: "sc-chips" });
  const input = h("input", { type: "text", placeholder, disabled: !canEdit() });
  const addBtn = h("button", { type: "button", class: "btn sm", disabled: !canEdit() }, "Add");

  const persist = async (nextItems, prevItems) => {
    try { await saveSetting(key, nextItems, ctxCfg); items = nextItems; renderChips(); toast("Saved"); }
    catch (e) { items = prevItems; renderChips(); toast(e.message); }
  };

  const renderChips = () => {
    if (!items.length) {
      chipsRow.replaceChildren(h("span", { class: "sc-help" }, "None configured."));
      return;
    }
    chipsRow.replaceChildren(...items.map((item) =>
      h("span", { class: "sc-chip-tag" },
        h("span", {}, item),
        canEdit() ? h("button", {
          type: "button",
          class: "sc-chip-x",
          title: `Remove ${item}`,
          onclick: () => persist(items.filter((x) => x !== item), items),
        }, "×") : null
      )
    ));
  };

  const addItem = () => {
    const raw = input.value.trim().toLowerCase();
    if (!raw) return;
    if (items.includes(raw)) { input.value = ""; return; }
    input.value = "";
    persist([...items, raw], items);
  };
  addBtn.onclick = addItem;
  input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); addItem(); } };
  if (!canEdit()) { input.title = READ_ONLY_HINT; addBtn.title = READ_ONLY_HINT; }
  renderChips();

  return h("div", { class: "sc-chips-wrap" },
    chipsRow,
    h("div", { class: "sc-chip-add" }, input, addBtn)
  );
}

export function subTabBar(tabs, activeId, onSelect) {
  return h("div", { class: "settings-subtabs", role: "tablist" },
    ...tabs.map((t) =>
      h("button", {
        type: "button",
        role: "tab",
        class: `settings-subtab ${t.id === activeId ? "active" : ""}`,
        "aria-selected": String(t.id === activeId),
        onclick: () => onSelect(t.id),
      },
        t.icon ? appIcon(t.icon) : null,
        h("span", {}, t.label),
        t.count != null ? h("span", { class: "sc-count" }, String(t.count)) : null
      )
    )
  );
}

export function telemetryBar(metrics, footerEl = null) {
  return h("div", { class: "sc-telemetry" },
    h("div", { class: "sc-telemetry-grid" },
      ...metrics.map((m) =>
        h("div", { class: "sc-metric" },
          h("span", { class: "sc-metric-label" }, m.label),
          h("span", { class: "sc-metric-val", style: m.color ? `color:${m.color}` : null }, String(m.value ?? "—"))
        )
      )
    ),
    footerEl ? h("div", { class: "sc-telemetry-foot" }, footerEl) : null
  );
}
