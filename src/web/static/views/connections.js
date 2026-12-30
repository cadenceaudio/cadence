import { h, $, api, actionBtn, toast, route, optionsEl, fmtTs } from "../ui/dom.js";
import { gateEditBtn } from "../ui/permissions.js";
import { settingCard } from "../ui/settings_kit.js";

function healthBadge(label, enabled, configured, isSource = false, freshness = "") {
  const statusCls = (enabled && configured) ? "ok" : configured ? "accent" : "warn";
  const statusTxt = (enabled && configured) ? "Connected" : configured ? "Configured" : "Offline / Unset";
  return h("div", { class: "stat-card" },
    h("span", { class: "muted small" }, label),
    h("div", { class: `stat-value sm ${statusCls}` }, statusTxt),
    freshness ? h("span", { class: "muted small", style: "display:block;margin-top:4px;font-size:11px" }, freshness) : null,
    isSource ? h("span", { class: "chip accent sm" }, "Primary Library") : null
  );
}

export async function renderConnectionsView() {
  const [stRes, devRes, logRes, alertRes] = await Promise.all([
    api("status"),
    api("devices"),
    api("access-log?limit=100"),
    api("alerts?since=0")
  ]);

  const st = stRes.status || stRes || {};
  const pds = st.provider_data_summaries || {};
  const activeSource = st.library_source || "plex";

  // 1. Integrations Health Overview
  const serverBadges = [
    healthBadge("Plex Media Server", st.enable_plex, st.plex_configured, activeSource === "plex", pds.plex?.freshness),
    healthBadge("Navidrome", st.enable_navidrome, st.navidrome_configured, activeSource === "navidrome", pds.navidrome?.freshness),
    healthBadge("Jellyfin", st.enable_jellyfin, st.jellyfin_configured, activeSource === "jellyfin", pds.jellyfin?.freshness),
  ];

  const integrationBadges = [
    healthBadge("Google Gemini", st.enable_gemini !== false, st.gemini_configured),
    healthBadge("OpenAI", st.enable_openai, st.openai_configured),
    healthBadge("Anthropic Claude", st.enable_anthropic, st.anthropic_configured),
    healthBadge("WHOOP 4.0 Strap", true, st.whoop_configured, false, pds.whoop?.freshness),
    healthBadge("Oura Ring", true, st.oura_configured, false, pds.oura?.freshness),
    healthBadge("Hevy Fitness", true, st.hevy_configured, false, pds.hevy?.freshness),
    healthBadge("Readiness Files", pds.readiness_csv?.status && pds.readiness_csv?.status !== "disabled", pds.readiness_csv?.status === "connected", false, pds.readiness_csv?.freshness),
    healthBadge("Equilibrium", st.equilibrium_available, st.equilibrium_installed),
  ];

  const healthCard = settingCard({
    icon: "settings-connections",
    accent: "#34c759",
    title: "Connection Health",
    subtitle: "Read-only status of linked media servers, AI providers, and health sensors.",
    children: [
      h("div", { class: "grid three" }, ...serverBadges),
      h("div", { class: "grid four", style: "margin-top:12px" }, ...integrationBadges),
    ],
  });

  // 2. Paired Devices Card
  const devices = devRes.devices || logRes.devices || [];
  const deviceRows = devices.length ? devices.map((d) => {
    return h("div", { class: "list-row" },
      h("div", { class: "info" },
        h("div", { class: "t" }, d.name || d.device || "Paired Client", " ",
          d.can_edit === undefined ? null : h("span", { class: `chip sm ${d.can_edit ? "ok" : "warn"}` }, d.can_edit ? "Full Edit" : "Read Only")),
        h("div", { class: "muted small" },
          [d.ip ? `IP: ${d.ip}` : "", d.last_seen ? `Last active: ${fmtTs(d.last_seen)}` : "", d.ok != null ? `${d.ok} ok / ${d.failed || 0} failed` : ""].filter(Boolean).join(" · ")
        )
      )
    );
  }) : [h("p", { class: "muted small" }, "No remote devices paired yet.")];

  const devicesCard = settingCard({
    icon: "server",
    accent: "#0a84ff",
    title: `Paired Devices (${devices.length})`,
    subtitle: "Pair a new browser or rotate pairing keys on the Continuum host.",
    actions: actionBtn("Sign Out This Device", "sm danger", async () => {
      if (!confirm("Sign out of this browser? You will need to pair again with a code from the host.")) return;
      try { await api("logout", {}); } catch (e) {}
      location.reload();
    }),
    children: deviceRows,
  });

  // 2b. HTTPS Certificate (Optional) Card
  const certCard = settingCard({
    icon: "shield",
    accent: "#38bdf8",
    title: "HTTPS Certificate (Optional)",
    subtitle: "Install the Continuum Local CA (.cer) on your device to trust local HTTPS across leaf renewals.",
    children: [
      h("div", { class: "row", style: "margin:4px 0 10px" },
        h("a", {
          class: "btn sm",
          href: "/download/cadence-ca.cer",
          download: "cadence-ca.cer",
          style: "text-decoration:none;display:inline-flex;align-items:center"
        }, "Download Local CA (.cer)")
      ),
      h("p", { class: "muted small", style: "margin:0" },
        "iOS: Open the downloaded file in Settings → General → VPN & Device Management to install, then enable it under Settings → General → About → Certificate Trust Settings. macOS: Add to Keychain Access → System keychain, set Trust to Always Trust, then restart Chromium/Electron browsers."
      ),
    ],
  });

  // 3. System Alerts Card
  const alerts = alertRes.alerts || [];
  const alertKinds = alertRes.kinds || {};
  const alertRows = alerts.length ? alerts.slice(0, 20).map((a) => {
    return h("div", { class: "list-row" },
      h("div", { class: "info" },
        h("div", { class: "t" }, alertKinds[a.kind] || a.kind || "Alert"),
        h("div", { class: "muted small" }, a.text || "")
      ),
      h("div", { class: "muted small", style: "text-align:right;white-space:nowrap" }, a.ts ? fmtTs(new Date(a.ts * 1000).toISOString()) : "")
    );
  }) : [h("p", { class: "muted small" }, "No system alerts to report.")];

  const alertActions = alerts.length ? [
    actionBtn("Mark Read", "btn sm", () => {
      window.dispatchEvent(new CustomEvent("cadence:alerts-updated", { detail: { seenTs: alertRes.now || Date.now() / 1000 } }));
      toast("Alerts marked as read");
    }),
    gateEditBtn(actionBtn("Clear All", "btn sm danger", async () => {
      if (!confirm("Clear all system alerts? This cannot be undone.")) return;
      const r = await api("alerts/clear", {});
      if (!r || !r.success) {
        toast((r && r.error) || "Could not clear alerts");
        return;
      }
      window.dispatchEvent(new CustomEvent("cadence:alerts-updated", { detail: { seenTs: r.now || Date.now() / 1000 } }));
      toast("System alerts cleared");
      route(true);
    })),
  ] : [];

  const alertsCard = settingCard({
    icon: "weather",
    accent: "#ff9f0a",
    title: `System Alerts (${alerts.length})`,
    subtitle: "Recent warnings, failed jobs, and pipeline notifications.",
    actions: alertActions,
    children: alertRows,
  });

  // 4. Access & Activity Log Card
  const entries = logRes.entries || [];
  const logTable = h("div", { class: "tablewrap", style: "margin-top:12px" });

  const renderLog = (filter) => {
    const filtered = filter === "all" ? entries : entries.filter((e) => {
      const res = String(e.result || "").toLowerCase();
      if (filter === "ok") return res === "ok";
      if (filter === "failed") return res !== "ok";
      return true;
    });

    const rows = filtered.slice(0, 50).map((e) => {
      const res = String(e.result || "");
      const chipCls = res === "ok" ? "ok" : (res === "edit_forbidden" || res === "rate_limited") ? "warn" : "bad";
      return h("tr", {},
        h("td", {}, fmtTs(e.ts)),
        h("td", {}, `${e.device || "Unknown"} (${e.ip || "—"})`),
        h("td", {}, `${e.method || "GET"} ${e.action || ""}`),
        h("td", {}, h("span", { class: `chip sm ${chipCls}` }, res), e.count > 1 ? ` ×${e.count}` : "")
      );
    });

    logTable.replaceChildren(
      h("table", {},
        h("tr", {}, h("th", {}, "Time"), h("th", {}, "Device"), h("th", {}, "Action"), h("th", {}, "Result")),
        ...rows
      )
    );
  };

  const filterSel = optionsEl([
    ["all", "All Events"],
    ["ok", "Successful (OK)"],
    ["failed", "Failed / Rejected"]
  ], "all");
  filterSel.onchange = () => renderLog(filterSel.value);
  renderLog("all");

  const logCard = settingCard({
    icon: "settings-status",
    accent: "#a855f7",
    title: `Activity Log (${entries.length})`,
    subtitle: "Audited API requests and authorization outcomes.",
    actions: filterSel,
    children: [logTable],
  });

  return h("div", { class: "settings-stack" }, healthCard, devicesCard, certCard, alertsCard, logCard);
}
