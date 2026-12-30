import { h, api, actionBtn, toast, route } from "../../ui/dom.js";
import { canEdit, READ_ONLY_HINT } from "../../ui/permissions.js";
import {
  settingCard, settingStatusChip, settingGrid, settingGridRow,
  settingSwitchControl, settingSelectControl, settingTextControl,
  modelSelectControl,
} from "../../ui/settings_kit.js";

const PROVIDERS = [
  ["gemini", "Google Gemini"],
  ["openai", "OpenAI ChatGPT"],
  ["anthropic", "Anthropic Claude"],
  ["local", "Local LLM (LM Studio)"],
  ["both", "Dual Shootout (Gemini + Partner)"],
  ["compare", "Compare All Active"],
  ["smart_local", "Smart Local (Zero-LLM)"],
];

const PARTNERS = [
  ["", "None"],
  ["gemini", "Google Gemini"],
  ["openai", "OpenAI ChatGPT"],
  ["anthropic", "Anthropic Claude"],
  ["local", "Local LLM (LM Studio)"],
];

function verdictChip(modelObj) {
  if (!modelObj) return h("span", { class: "chip sm" }, "Custom / Uncataloged");
  const v = modelObj.verdict || "untested";
  const cls = v === "recommended" ? "ok" : (v === "caution" || v === "short_mixes") ? "warn" : "";
  const label = v === "recommended" ? "Recommended"
    : v === "short_mixes" ? "Caution: Short Mixes"
      : v === "caution" ? "Caution"
        : v === "ok" ? "Verified"
          : "Untested";
  return h("span", { class: `chip sm ${cls}` }, label);
}

function providerCard({ id, name, accent, keyPresent, enabled, modelKey, currentModel, catalog, extraActions = [], extraRows = [] }) {
  const provModels = (catalog || []).filter((m) => m.provider === id);
  const byId = Object.fromEntries(provModels.map((m) => [m.id, m]));
  const mObj = byId[currentModel];
  const isUntested = !mObj || mObj.verdict === "untested";
  const untestedModels = provModels.filter((m) => !m.verdict || m.verdict === "untested");

  const benchBtn = actionBtn(isUntested ? "Benchmark Model" : "Re-benchmark", "btn sm", async () => {
    toast(`Benchmarking ${currentModel} (~15–40s)…`);
    const r = await api("benchmark_model", { model: currentModel });
    const warn = r.verdict === "caution" || r.verdict === "short_mixes";
    toast(r.success ? (warn ? `${currentModel}: ${r.tagline}` : `Benchmarked ${currentModel}: ${r.tagline}`) : (r.error || "Benchmark failed"));
    route(true);
  });

  const runBatch = async (onlyUntested) => {
    const targets = onlyUntested ? untestedModels : provModels;
    if (!targets.length) return;
    let passed = 0;
    for (let i = 0; i < targets.length; i++) {
      const m = targets[i];
      toast(`Batch ${i + 1}/${targets.length}: benchmarking ${m.id}…`);
      const r = await api("benchmark_model", { model: m.id });
      if (r && r.success) passed += 1;
    }
    toast(`Benchmarked ${passed}/${targets.length} ${name} models.`);
    route(true);
  };

  const benchUntestedBtn = actionBtn(`Benchmark Untested (${untestedModels.length})`, "btn sm", () => runBatch(true));
  const benchAllBtn = actionBtn(`Benchmark All (${provModels.length})`, "btn sm", () => runBatch(false));

  if (!canEdit() || !keyPresent || !currentModel) {
    benchBtn.disabled = true;
    if (!canEdit()) benchBtn.title = READ_ONLY_HINT;
  }
  if (!canEdit() || !keyPresent || !untestedModels.length) {
    benchUntestedBtn.disabled = true;
    if (!canEdit()) benchUntestedBtn.title = READ_ONLY_HINT;
  }
  if (!canEdit() || !keyPresent || !provModels.length) {
    benchAllBtn.disabled = true;
    if (!canEdit()) benchAllBtn.title = READ_ONLY_HINT;
  }

  return settingCard({
    icon: "settings-ai",
    accent,
    title: name,
    subtitle: mObj?.tagline || "Select a catalog model and run single-model curation benchmarks.",
    actions: [
      h("span", { class: `chip sm ${keyPresent ? "ok" : "warn"}` }, keyPresent ? "Key Configured" : "Key Missing"),
      enabled === false ? h("span", { class: "chip sm" }, "Disabled") : null,
      benchBtn,
      benchUntestedBtn,
      benchAllBtn,
      ...extraActions,
    ],
    children: [
      settingGrid(
        settingGridRow(
          "Selected Model:",
          h("div", { class: "sc-control-line" },
            modelSelectControl(modelKey, catalog, currentModel, null, {
              provider: id,
              onUpdated: () => route(true),
            }),
            verdictChip(mObj)
          ),
          mObj?.cost ? `Estimated cost: ${mObj.cost}` : "Live provider catalog refreshed every 12h."
        ),
        ...extraRows
      ),
    ],
  });
}

export function renderAiSettings({ st, cfg, catalog }) {
  const REASONING_OPTS = [
    ["off", "Off (Fastest)"],
    ["low", "Low (Recommended)"],
    ["default", "Server Default"],
  ];
  const usage = st.ai_usage || {};
  const todayReqs = Number(usage.today_requests || 0);
  const limit = Number(cfg.AI_DAILY_REQUEST_LIMIT || usage.daily_limit || 250);
  const pct = limit > 0 ? Math.min(100, Math.round((todayReqs / limit) * 100)) : 0;

  const refreshBtn = actionBtn("Refresh Catalog", "btn sm", async () => {
    toast("Refreshing live provider model catalogs…");
    await api("models_catalog?refresh=1");
    toast("Model catalog refreshed");
    route(true);
  });

  const curatorCard = settingCard({
    icon: "sparkles",
    accent: "#0a84ff",
    title: "AI Curators, Shootout & Rate Guard",
    subtitle: "Choose the primary AI curator, A/B shootout partner, and daily request cap.",
    actions: [settingStatusChip(true), refreshBtn],
    children: [
      settingGrid(
        settingGridRow(
          "Default Curator:",
          settingSelectControl("AI_PROVIDER", PROVIDERS, cfg.AI_PROVIDER, cfg),
          "Primary provider used when generating playlists in AI DJ and scheduled jobs."
        ),
        settingGridRow(
          "Shootout Partner:",
          settingSelectControl("AI_SHOOTOUT_PARTNER", PARTNERS, cfg.AI_SHOOTOUT_PARTNER, cfg),
          "Secondary provider paired in Dual A/B Shootout comparisons."
        ),
        settingGridRow(
          "Dual Compare Default:",
          settingSwitchControl("DEFAULT_DUAL_COMPARE", cfg.DEFAULT_DUAL_COMPARE, cfg),
          "Automatically stage two competing mixes side-by-side when curating manually."
        ),
        settingGridRow(
          "Daily Request Limit:",
          h("div", { style: "display:flex;flex-direction:column;gap:6px;width:100%" },
            h("div", { class: "sc-control-line" },
              settingTextControl("AI_DAILY_REQUEST_LIMIT", cfg.AI_DAILY_REQUEST_LIMIT, cfg, { type: "number", min: 0, max: 5000 }),
              h("span", { class: "chip sm" }, `${todayReqs} / ${limit || "∞"} today`)
            ),
            limit > 0 ? h("div", { class: "sc-meter" }, h("div", { class: "sc-meter-fill", style: `width:${pct}%` })) : null
          ),
          "Soft daily request ceiling (0 disables the cap) to protect API spend."
        )
      ),
    ],
  });

  const geminiCard = providerCard({
    id: "gemini",
    name: "Google Gemini",
    accent: "#4285f4",
    keyPresent: st.gemini_key_present,
    enabled: st.enable_gemini,
    modelKey: "AI_MODEL",
    currentModel: cfg.AI_MODEL,
    catalog,
  });

  const openaiCard = providerCard({
    id: "openai",
    name: "OpenAI ChatGPT",
    accent: "#10a37f",
    keyPresent: st.openai_key_present,
    enabled: st.enable_openai,
    modelKey: "OPENAI_MODEL",
    currentModel: cfg.OPENAI_MODEL,
    catalog,
  });

  const anthropicCard = providerCard({
    id: "anthropic",
    name: "Anthropic Claude",
    accent: "#d97757",
    keyPresent: st.anthropic_key_present,
    enabled: st.enable_anthropic,
    modelKey: "ANTHROPIC_MODEL",
    currentModel: cfg.ANTHROPIC_MODEL,
    catalog,
  });

  const libBtn = actionBtn("Benchmark Library", "btn sm", async () => {
    const r = await api("benchmark_local_library", { only_untested: false });
    toast(r && r.success ? "LM Studio library benchmark started (Load → Test → Unload)…" : ((r && r.error) || "Failed to start"));
  });
  if (!canEdit() || !st.local_llm_configured) {
    libBtn.disabled = true;
    if (!canEdit()) libBtn.title = READ_ONLY_HINT;
  }
  const reasoningRow = settingGridRow(
    "Reasoning Level:",
    settingSelectControl("LOCAL_LLM_REASONING_EFFORT", REASONING_OPTS, cfg.LOCAL_LLM_REASONING_EFFORT || "low", cfg),
    "Lowers internal thinking tokens on reasoning models (Gemma 4, Qwen, GPT-OSS) for faster curation & benchmarks."
  );

  const localCard = providerCard({
    id: "local",
    name: "Local LLM (LM Studio)",
    accent: "#8b5cf6",
    keyPresent: st.local_llm_configured,
    enabled: st.enable_local_llm,
    modelKey: "LOCAL_LLM_MODEL",
    currentModel: cfg.LOCAL_LLM_MODEL || st.local_llm_model,
    catalog,
    extraActions: [libBtn],
    extraRows: [reasoningRow],
  });

  return [curatorCard, geminiCard, openaiCard, anthropicCard, localCard];
}
