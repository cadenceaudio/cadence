import { h } from "../ui/dom.js";
import { appIcon } from "../ui/icons.js";
import { showSheet } from "../ui/sheet.js";

function summaryPill(iconName, title, value, tintClass = "accent") {
  return h("div", { class: `provenance-summary-pill chip sm ${tintClass}`, style: "padding:4px 8px;gap:6px" },
    appIcon(iconName),
    h("span", { class: "muted small", style: "font-weight:600" }, `${title}:`),
    h("span", { style: "font-weight:700" }, value)
  );
}

function auditCard(title, label, summary, extraItems = []) {
  if (!label && !summary) return null;
  return h("div", { class: "provenance-audit-card card", style: "padding:12px;margin-bottom:8px;background:var(--well)" },
    h("div", { class: "row between", style: "margin-bottom:4px" },
      h("span", { style: "font-size:0.75rem;font-weight:700;text-transform:uppercase;color:var(--muted)" }, title),
      label ? h("span", { class: "chip sm accent" }, label) : null
    ),
    summary ? h("p", { class: "muted small", style: "margin:0 0 6px 0;line-height:1.35" }, summary) : null,
    extraItems.length ? h("div", { class: "row", style: "gap:6px;flex-wrap:wrap;margin-top:6px" }, ...extraItems) : null
  );
}

export function getActiveLlmInfo(p) {
  const prov = p || {};
  const modules = Array.isArray(prov.modules) ? prov.modules : [];
  const llmMod = modules.find((m) => {
    const cat = (m.category || "").toLowerCase();
    const id = (m.module_id || "").toLowerCase();
    const status = (m.status || "").toLowerCase();
    return (cat === "llm" || id === "llm_curator" || id === "ai_curator") && status === "active";
  });
  if (llmMod) {
    let modelName = "";
    if (Array.isArray(llmMod.metrics)) {
      const modelMetric = llmMod.metrics.find((x) => (x.label || "").toLowerCase() === "model");
      if (modelMetric && modelMetric.value) modelName = modelMetric.value;
    }
    if (!modelName && llmMod.display_name) {
      const match = llmMod.display_name.match(/\(([^)]+)\)/);
      if (match) modelName = match[1].trim();
    }
    return { active: true, model: modelName || prov.model || "Cloud AI", module: llmMod };
  }
  if (prov.model && !["smart_local", "local", "offline"].includes(prov.model.toLowerCase())) {
    return { active: true, model: prov.model, module: null };
  }
  return { active: false, model: "", module: null };
}

function formatLlmUsage(p) {
  const totalTokens = p.total_tokens || (p.total_prompt_tokens || 0) + (p.total_completion_tokens || 0);
  const cost = p.estimated_cost_usd || 0;
  const llmInfo = getActiveLlmInfo(p);

  if (totalTokens > 0) {
    const tokStr = totalTokens >= 1000 ? `${(totalTokens / 1000).toFixed(1)}k tok` : `${totalTokens} tok`;
    if (cost > 0) {
      if (cost < 0.0001) return `${tokStr} • <$0.0001`;
      return `${tokStr} • $${cost.toFixed(4)}`;
    }
    return `${tokStr} • Free Tier`;
  }

  if (llmInfo.active) {
    if (cost > 0) {
      return `${llmInfo.model} • $${cost.toFixed(4)}`;
    }
    return `${llmInfo.model} • Free Tier`;
  }

  return "Local / Offline";
}

function statusWord(m) {
  const s = (m.status || "").toLowerCase();
  if (s === "active") return "Active";
  if (s === "fallback") return "Backup Used";
  if (s === "error") return "Failed";
  return "Not Used";
}

function statusTone(m) {
  const s = (m.status || "").toLowerCase();
  if (s === "active") return "ok";
  if (s === "fallback") return "warn";
  if (s === "error") return "danger";
  return "muted";
}

function statusExplanation(m) {
  const reason = m.output_summary || m.input_summary || "";
  const s = (m.status || "").toLowerCase();
  if (s === "active") return `Active: used in this mix. ${reason}`.trim();
  if (s === "fallback") return `Fallback: preferred source unavailable or found nothing, so Continuum used a backup. ${reason}`.trim();
  if (s === "error") return `Error: this step failed. ${reason}`.trim();
  return `Not used in this mix. ${reason}`.trim();
}

function createModuleCard(m, defaultExpanded = false) {
  const s = (m.status || "").toLowerCase();
  let isExpanded = defaultExpanded;

  const statusClass = s === "active" ? "status-active" : (s === "fallback" ? "status-fallback" : (s === "error" ? "status-error" : "status-not-used"));
  const card = h("div", { class: `provenance-module-card ${statusClass}` });

  const word = statusWord(m);
  const tone = statusTone(m);
  const tooltip = statusExplanation(m);

  const statusBadge = h("span", {
    class: `provenance-status-badge ${tone}`,
    title: tooltip
  }, word);

  const titleText = m.display_name || m.name || m.module_id || "Module";
  const titleEl = h("span", { class: "provenance-module-title", title: titleText }, titleText);

  const category = (m.category || "general").toUpperCase();
  const catTag = h("span", { class: "provenance-category-tag" }, category);

  const latencyEl = m.latency_ms != null ? h("span", { class: "provenance-latency" }, `${m.latency_ms} ms`) : null;

  const chevron = h("span", { class: `provenance-chevron ${isExpanded ? "expanded" : ""}` }, appIcon("chevronDown"));

  const header = h("div", {
    class: `provenance-module-header ${isExpanded ? "expanded" : ""}`,
    role: "button",
    tabindex: "0",
    title: "Click to toggle telemetry details",
    onclick: () => {
      isExpanded = !isExpanded;
      updateExpand();
    },
    onkeydown: (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        isExpanded = !isExpanded;
        updateExpand();
      }
    }
  }, statusBadge, titleEl, catTag, latencyEl, chevron);

  const bodyRows = [];

  // Data Applied
  if (m.output_summary) {
    bodyRows.push(h("div", { class: "provenance-data-row applied" },
      appIcon("check"),
      h("div", { class: "meta-wrap" }, h("span", { class: "meta-label" }, "Data Applied:"), h("span", { class: "meta-val" }, m.output_summary))
    ));
  }

  // Data Returned
  if (m.data_returned) {
    bodyRows.push(h("div", { class: "provenance-data-row returned" },
      appIcon("arrowDown"),
      h("div", { class: "meta-wrap" }, h("span", { class: "meta-label", style: "color:#0a84ff" }, "Data Returned:"), h("span", { class: "meta-val" }, m.data_returned))
    ));
  }

  // Input Sent
  if (m.input_summary) {
    bodyRows.push(h("div", { class: "provenance-data-row", style: "margin-top:4px" },
      appIcon("arrowRight"),
      h("div", { class: "meta-wrap" }, h("span", { class: "meta-label" }, "Input Sent:"), h("div", { class: "provenance-input-well" }, m.input_summary))
    ));
  }

  // Metrics Grid
  if (Array.isArray(m.metrics) && m.metrics.length > 0) {
    const metricEls = m.metrics.map((met) => h("div", { class: "provenance-metric-item" },
      h("span", { class: "provenance-metric-label" }, met.label || ""),
      h("span", { class: "provenance-metric-val" }, met.value || "")
    ));
    bodyRows.push(h("div", { class: "provenance-metrics-row" }, ...metricEls));
  }

  // Sample items
  if (Array.isArray(m.sample_items) && m.sample_items.length > 0) {
    const trackLis = m.sample_items.map((item) => h("li", {}, item));
    bodyRows.push(h("div", { class: "provenance-sample-tracks" },
      h("span", { class: "tracks-label" }, "Sample Contributed Tracks:"),
      h("ul", {}, ...trackLis)
    ));
  }

  const hasBodyContent = bodyRows.length > 0;
  if (!hasBodyContent) {
    chevron.style.display = "none";
  }

  const body = h("div", {
    class: "provenance-module-body",
    style: (isExpanded && hasBodyContent) ? "display:flex" : "display:none"
  }, ...bodyRows);

  function updateExpand(forceState) {
    if (typeof forceState === "boolean") isExpanded = forceState;
    if (!hasBodyContent) isExpanded = false;
    header.classList.toggle("expanded", isExpanded);
    chevron.classList.toggle("expanded", isExpanded);
    body.style.display = (isExpanded && hasBodyContent) ? "flex" : "none";
  }

  card.append(header, body);
  card._setExpanded = (state) => updateExpand(state);
  return card;
}

export function getProvenanceMethodLabel(p) {
  const modules = Array.isArray((p || {}).modules) ? p.modules : [];
  const mod = modules.find((m) => (m.module_id || "").toLowerCase() === "curation_method");
  if (!mod) return "";
  const dn = String(mod.display_name || "");
  const m = dn.match(/\((.+)\)/);
  if (m && m[1]) return m[1].trim();
  const met = Array.isArray(mod.metrics) ? mod.metrics.find((x) => (x.label || "").toLowerCase() === "method") : null;
  return met && met.value ? String(met.value) : "";
}

export function openProvenanceInspector(prov, playlistTitle = "Playlist Data Attribution") {
  const p = prov || {};
  const modules = Array.isArray(p.modules) ? p.modules : [];
  const activeMods = modules.filter((m) => (m.status || "").toLowerCase() === "active");
  const methodLabel = getProvenanceMethodLabel(p);

  const llmInfo = getActiveLlmInfo(p);
  const hasLlm = (p.total_tokens > 0) || llmInfo.active;

  const summaryStrip = h("div", { class: "provenance-highlights-strip" },
    summaryPill("clock", "Active Modules", modules.length ? `${activeMods.length} / ${modules.length}` : "Legacy (Unaudited)", activeMods.length ? "accent" : "muted"),
    methodLabel ? summaryPill("sparkles", "Method", methodLabel, "accent") : null,
    summaryPill("bridge", "Sonic Engine", p.sonic_label || p.sonic_engine || "Standard Library", p.sonic_status === "active" ? "ok" : "accent"),
    summaryPill("check", "Volume Matched", p.volume_matched ? `Δ ≤ ${p.max_loudness_delta_db || 0} dB` : "Not Measured", p.volume_matched ? "accent" : "muted"),
    p.bridges_count > 0 ? summaryPill("swap", "Sound-Alike Bridges", `${p.bridges_count} tracks`, "ok") : null,
    summaryPill("sparkles", "LLM Usage & Cost", formatLlmUsage(p), hasLlm ? "accent" : "muted"),
    (p.trigger_label || p.trigger) ? summaryPill("bolt", "Trigger", p.trigger_label || p.trigger, "accent") : null
  );

  const cards = [];

  if (modules.length > 0) {
    // Parity with Mac companion app: render full telemetry module audit cards
    for (let i = 0; i < modules.length; i++) {
      const mod = modules[i], s = (mod.status || "").toLowerCase();
      const isPri = ["llm", "acoustic"].includes((mod.category || "").toLowerCase()) || i < 2;
      const defExp = modules.length <= 4 ? s === "active" : ((s === "active" && isPri) || s === "fallback" || s === "error");
      cards.push(createModuleCard(mod, defExp));
    }
  } else {
    // Fallback to legacy overview cards when modules telemetry is not recorded
    cards.push(
      auditCard("Sonic Analysis & Transitions", p.sonic_label || p.sonic_engine || "Plex Library Ratings & Tempo", p.sonic_summary || "Curated using tempo, harmonic flow, and favorite tracks.", [
        p.bridges_count > 0 ? h("span", { class: "chip sm ok" }, `${p.bridges_count} Bridges Inserted`) : null,
        p.audiomuse_bridges > 0 ? h("span", { class: "chip sm" }, `${p.audiomuse_bridges} Neural (AudioMuse)`) : null,
        p.plex_bridges > 0 ? h("span", { class: "chip sm" }, `${p.plex_bridges} Plex Sonic`) : null,
      ].filter(Boolean)),
      auditCard("Volume & Dynamic Range Normalization", p.volume_label || (p.volume_matched ? "Loudness Matched" : "Standard Playback"), p.volume_summary || (p.volume_matched ? "Track volumes measured with LUFS normalization." : "Standard gain applied."), p.volume_matched ? [h("span", { class: "chip sm ok" }, `Max Delta: ${p.max_loudness_delta_db || 0} dB`)] : []),
      auditCard("Playback & Skip Protection", p.skip_protection_label || "Standard Safeguards", p.skip_summary || "Selected with artist separation and cooldown safeguards.", p.benched_skips_count > 0 ? [h("span", { class: "chip sm warn" }, `${p.benched_skips_count} High-Skip Tracks Benched`)] : []),
      (p.biometric_label || p.biometric_summary) ? auditCard("Physiological & Biometric Anchor", p.biometric_label || "Active Recovery", p.biometric_summary || "Paced according to daily readiness baseline.") : null,
      p.weather_summary ? auditCard("Environmental & Seasonal Context", "Living Context", p.weather_summary) : null,
      (p.trigger_label || p.trigger) ? auditCard("Curation Trigger", p.trigger_label || p.trigger, p.trigger_description || `Playlist generation initiated via ${p.trigger_label || p.trigger}.`) : null
    );
  }

  const expandCollapseBtn = h("button", {
    type: "button",
    class: "btn sm secondary",
    style: "padding:2px 8px;font-size:0.72rem;border-radius:6px;cursor:pointer"
  }, "Expand All");

  let allExpanded = false;
  expandCollapseBtn.onclick = () => {
    allExpanded = !allExpanded;
    expandCollapseBtn.textContent = allExpanded ? "Collapse All" : "Expand All";
    for (const c of cards) {
      if (c._setExpanded) c._setExpanded(allExpanded);
    }
  };

  const listHeader = h("div", { class: "provenance-list-header" },
    h("span", { class: "provenance-list-header-title" }, `Pipeline Telemetry (${modules.length || cards.length} Modules)`),
    cards.length > 0 ? expandCollapseBtn : null
  );

  const scrollableContent = h("div", { class: "provenance-content-scroll" },
    ...cards.filter(Boolean)
  );

  const content = h("div", { class: "provenance-inspector-content", style: "display:flex;flex-direction:column;flex:1;min-height:0" },
    summaryStrip,
    listHeader,
    scrollableContent
  );

  showSheet("Curation Provenance & Data Audit", content, {
    modal: true,
    subtitle: playlistTitle || "Playlist Data Attribution",
    icon: "chart",
    doneText: "Done",
    maxWidth: "760px",
    className: "provenance-modal-container"
  });
}

export function renderProvenancePills(prov, onInspect) {
  const p = prov || {};
  const chips = [];
  const llmInfo = getActiveLlmInfo(p);

  const modelName = p.ai_model || p.model || (llmInfo.active ? llmInfo.model : "");
  if (modelName) {
    chips.push(h("span", { class: "chip sm" }, modelName));
  }
  if (p.sonic_label) {
    chips.push(h("span", { class: "chip sm accent" }, p.sonic_label));
  }
  if (p.bridges_count > 0) {
    chips.push(h("span", { class: "chip sm ok" }, `✦ ${p.bridges_count} bridges`));
  }
  if (p.volume_matched) {
    chips.push(h("span", { class: "chip sm" }, `🔊 Δ ≤ ${p.max_loudness_delta_db || 0} dB`));
  }
  if (p.biometric_label) {
    chips.push(h("span", { class: "chip sm ok" }, `♥ ${p.biometric_label}`));
  }
  if (p.weather_summary) {
    chips.push(h("span", { class: "chip sm" }, `⛅ ${p.weather_summary}`));
  }
  if (p.trigger_label) {
    chips.push(h("span", { class: "chip sm accent" }, `⚡ ${p.trigger_label}`));
  }

  if (onInspect) {
    const inspectBtn = h("button", {
      type: "button",
      class: "btn sm icon-btn",
      style: "padding:1px 6px;font-size:0.7rem;font-weight:600;border-radius:99px",
      title: "View detailed curation provenance and data attribution audit",
      onclick: (e) => {
        e.stopPropagation();
        onInspect(p);
      }
    }, "Audit ↗");
    chips.push(inspectBtn);
  }

  return chips;
}

export function renderStoryCard(prov, playlistTitle = "Curator Intelligence") {
  if (!prov || typeof prov !== "object") return null;

  return h("div", { class: "card curation-story-card", style: "background:var(--well);border-color:var(--card-border);padding:12px;margin-bottom:12px" },
    h("div", { class: "row between", style: "align-items:center;margin-bottom:8px" },
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        appIcon("sparkles"),
        h("span", { style: "font-size:0.8rem;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;color:var(--accent)" }, "CURATOR INTELLIGENCE & DATA SOURCES")
      ),
      h("button", {
        type: "button",
        class: "btn sm",
        style: "padding:2px 8px;font-size:0.75rem",
        onclick: () => openProvenanceInspector(prov, playlistTitle)
      }, "Provenance Audit ↗")
    ),
    h("div", { class: "row", style: "gap:6px;flex-wrap:wrap" },
      ...renderProvenancePills(prov)
    )
  );
}
