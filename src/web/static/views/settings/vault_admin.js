import { h, KEY, toast, route } from "../../ui/dom.js";
import { settingCard, settingGrid, settingGridRow } from "../../ui/settings_kit.js";

// In-memory only: never persisted to localStorage/sessionStorage.
let _adminToken = "";

async function adminFetch(path, { method = "GET", body = null } = {}) {
  const headers = { Authorization: "Bearer " + KEY };
  if (_adminToken) headers["X-Cadence-Admin-Token"] = _adminToken;
  if (body !== null) headers["Content-Type"] = "application/json";
  const r = await fetch("/api/admin/vault/" + path, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try { data = await r.json(); } catch (_) {}
  if (r.status === 401 && data.code === "admin_locked") {
    _adminToken = "";
  }
  return { status: r.status, data };
}

function secretFieldRow(label, key, configuredMap, pendingUpdates, pendingClears, help = "") {
  const isSet = Boolean(configuredMap[key]);
  const input = h("input", {
    type: "password",
    class: "input",
    autocomplete: "new-password",
    placeholder: isSet ? "•••••••• (saved — enter to replace)" : "Enter value…",
    oninput: (e) => {
      const v = e.target.value.trim();
      if (v) {
        pendingUpdates[key] = v;
        pendingClears.delete(key);
      } else {
        delete pendingUpdates[key];
      }
    },
  });
  const badge = h("span", { class: "chip sm " + (isSet ? "ok" : "") }, isSet ? "Configured" : "Not Set");
  const clearBtn = isSet
    ? h("button", {
        type: "button",
        class: "btn sm",
        onclick: () => {
          if (pendingClears.has(key)) {
            pendingClears.delete(key);
            clearBtn.textContent = "Clear";
            badge.textContent = "Configured";
          } else {
            pendingClears.add(key);
            delete pendingUpdates[key];
            input.value = "";
            clearBtn.textContent = "Undo Clear";
            badge.textContent = "Will Clear";
          }
        },
      }, "Clear")
    : null;
  const wrap = h("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
    input, badge, clearBtn);
  return settingGridRow(label, wrap, help);
}

function textFieldRow(label, key, values, pendingUpdates, { placeholder = "", help = "" } = {}) {
  const input = h("input", {
    type: "text",
    class: "input",
    value: values[key] || "",
    placeholder,
    oninput: (e) => { pendingUpdates[key] = e.target.value.trim(); },
  });
  return settingGridRow(label, input, help);
}

function toggleFieldRow(label, key, values, pendingUpdates, help = "") {
  const cur = String(values[key] || "").toLowerCase();
  const checked = cur === "true" || cur === "1" || cur === "yes";
  const cb = h("input", {
    type: "checkbox",
    checked,
    onchange: (e) => { pendingUpdates[key] = e.target.checked ? "true" : "false"; },
  });
  return settingGridRow(label, h("label", { style: "display:inline-flex;align-items:center;gap:8px" }, cb, checked ? "Enabled" : "Disabled"), help);
}

function renderLockedCard(st) {
  const pwInput = h("input", {
    type: "password",
    class: "input",
    autocomplete: "current-password",
    placeholder: st.vault_exists ? "Enter vault master passphrase…" : "Create vault master passphrase…",
  });
  const unlockBtn = h("button", {
    type: "button",
    class: "btn primary",
    onclick: async () => {
      const pw = pwInput.value;
      if (!pw.trim()) return toast("Enter your vault master passphrase.");
      unlockBtn.disabled = true;
      const { status, data } = await adminFetch("unlock", { method: "POST", body: { passphrase: pw } });
      unlockBtn.disabled = false;
      if (status === 200 && data.success) {
        _adminToken = data.admin_token || "";
        toast("Vault admin unlocked for 10 minutes.");
        route(true);
      } else {
        toast(data.error || "Unlock failed.");
      }
    },
  }, st.vault_exists ? "Unlock Vault Admin" : "Initialize & Unlock Vault");

  pwInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") unlockBtn.click();
  });

  const info = st.vault_exists
    ? `Vault exists on host (passphrase source: ${st.passphrase_source || "unconfigured"}). Re-enter passphrase to edit secrets.`
    : "No vault.enc found yet on this host. Enter a master passphrase to initialize an encrypted vault.";

  return settingCard({
    title: "Headless Vault & Credentials",
    subtitle: "Passphrase-gated admin session (CADENCE_HEADLESS_ADMIN=1)",
    actions: [h("span", { class: "chip sm" }, "Locked")],
    children: [
      h("p", { class: "muted", style: "margin:0 0 8px" }, info),
      h("p", { class: "small", style: "margin:0 0 12px;color:var(--warn, #f59e0b)" }, "Private LAN / VPN only — never expose Headless Vault Admin to the public internet. Provided as-is under GPLv3 with no warranty or liability."),
      settingGrid(
        settingGridRow("Master Passphrase:", h("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" }, pwInput, unlockBtn),
          "Session token is kept in memory only and expires after 10 minutes.")
      ),
    ],
  });
}

export async function renderVaultAdminSettings() {
  const { status, data } = await adminFetch("status");
  if (status === 404 || !data.enabled) {
    return [settingCard({
      title: "Headless Vault Admin",
      subtitle: "Disabled on this host",
      children: [h("p", { class: "muted" }, "Set CADENCE_HEADLESS_ADMIN=1 on the host to enable browser-based vault editing.")],
    })];
  }
  if (!data.unlocked) {
    return [renderLockedCard(data)];
  }

  const values = data.values || {};
  const secrets = data.configured_secrets || {};
  const backup = data.backup || {};
  const pendingUpdates = {};
  const pendingClears = new Set();

  const saveBtn = h("button", {
    type: "button",
    class: "btn primary",
    onclick: async () => {
      if (!Object.keys(pendingUpdates).length && !pendingClears.size) {
        return toast("No changes to save.");
      }
      saveBtn.disabled = true;
      const { data: res } = await adminFetch("save", {
        method: "POST",
        body: { updates: pendingUpdates, clear: Array.from(pendingClears) },
      });
      saveBtn.disabled = false;
      if (res && res.success) {
        toast(`Saved ${res.saved.length} setting(s) to encrypted vault.`);
        route(true);
      } else {
        toast((res && res.error) || "Save failed.");
      }
    },
  }, "Save to Encrypted Vault");

  const lockBtn = h("button", {
    type: "button",
    class: "btn sm",
    onclick: async () => {
      await adminFetch("lock", { method: "POST", body: {} });
      _adminToken = "";
      toast("Vault admin locked.");
      route(true);
    },
  }, "Lock Session");

  const headerCard = settingCard({
    title: "Headless Vault Admin",
    subtitle: `Unlocked (${Math.ceil((data.expires_in || 0) / 60)}m remaining) · Secrets are write-only`,
    actions: [h("span", { class: "chip ok sm" }, "Unlocked"), saveBtn, lockBtn],
    children: [
      h("p", { class: "muted", style: "margin:0" },
        "Secrets are encrypted into vault.enc on the host volume and never sent back to the browser."),
    ],
  });

  const mediaCard = settingCard({
    title: "Media Servers",
    subtitle: "Plex, Navidrome, Jellyfin & AudioMuse",
    children: [
      settingGrid(
        textFieldRow("Primary Source:", "LIBRARY_SOURCE", values, pendingUpdates, { placeholder: "plex | navidrome | jellyfin" }),
        toggleFieldRow("Enable Plex:", "ENABLE_PLEX", values, pendingUpdates),
        textFieldRow("Plex URL:", "PLEX_URL", values, pendingUpdates, { placeholder: "http://192.168.1.10:32400" }),
        secretFieldRow("Plex Token:", "PLEX_TOKEN", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable Navidrome:", "ENABLE_NAVIDROME", values, pendingUpdates),
        textFieldRow("Navidrome URL:", "NAVIDROME_URL", values, pendingUpdates, { placeholder: "http://navidrome:4533" }),
        textFieldRow("Navidrome User:", "NAVIDROME_USERNAME", values, pendingUpdates),
        secretFieldRow("Navidrome Password:", "NAVIDROME_PASSWORD", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable Jellyfin:", "ENABLE_JELLYFIN", values, pendingUpdates),
        textFieldRow("Jellyfin URL:", "JELLYFIN_URL", values, pendingUpdates),
        secretFieldRow("Jellyfin API Key:", "JELLYFIN_API_KEY", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable AudioMuse:", "ENABLE_AUDIOMUSE", values, pendingUpdates),
        textFieldRow("AudioMuse URL:", "AUDIOMUSE_URL", values, pendingUpdates)
      ),
    ],
  });

  const aiCard = settingCard({
    title: "AI Curators & Keys",
    subtitle: "Cloud API keys and Local LLM endpoint",
    children: [
      settingGrid(
        secretFieldRow("Gemini API Key:", "GEMINI_API_KEY", secrets, pendingUpdates, pendingClears),
        secretFieldRow("OpenAI API Key:", "OPENAI_API_KEY", secrets, pendingUpdates, pendingClears),
        secretFieldRow("Anthropic API Key:", "ANTHROPIC_API_KEY", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable Local LLM:", "ENABLE_LOCAL_LLM", values, pendingUpdates),
        textFieldRow("Local LLM Base URL:", "LOCAL_LLM_BASE_URL", values, pendingUpdates, { placeholder: "http://host.docker.internal:1234/v1" }),
        textFieldRow("Local LLM Model:", "LOCAL_LLM_MODEL", values, pendingUpdates),
        secretFieldRow("Local LLM API Key:", "LOCAL_LLM_API_KEY", secrets, pendingUpdates, pendingClears)
      ),
    ],
  });

  const integrationsCard = settingCard({
    title: "Integrations",
    subtitle: "Last.fm, ListenBrainz, Koito & Hevy",
    children: [
      settingGrid(
        toggleFieldRow("Enable Last.fm:", "ENABLE_LASTFM", values, pendingUpdates),
        secretFieldRow("Last.fm API Key:", "LASTFM_API_KEY", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable ListenBrainz:", "ENABLE_LISTENBRAINZ", values, pendingUpdates),
        secretFieldRow("ListenBrainz Token:", "LISTENBRAINZ_TOKEN", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable Koito:", "ENABLE_KOITO", values, pendingUpdates),
        textFieldRow("Koito URL:", "KOITO_URL", values, pendingUpdates),
        secretFieldRow("Koito API Key:", "KOITO_API_KEY", secrets, pendingUpdates, pendingClears),
        toggleFieldRow("Enable Hevy:", "ENABLE_HEVY", values, pendingUpdates),
        secretFieldRow("Hevy API Key:", "HEVY_API_KEY", secrets, pendingUpdates, pendingClears)
      ),
    ],
  });

  const backupBtn = h("button", {
    type: "button",
    class: "btn sm primary",
    onclick: async () => {
      backupBtn.disabled = true;
      const { data: res } = await adminFetch("backup-now", { method: "POST", body: {} });
      backupBtn.disabled = false;
      if (res && res.success) {
        toast(`Backup created: ${res.filename || "OK"}`);
        route(true);
      } else {
        toast((res && res.error) || "Backup failed.");
      }
    },
  }, "Run Backup Now");

  const backupCard = settingCard({
    title: "Host Backups",
    subtitle: "Persistent backup volume status",
    actions: [backupBtn],
    children: [
      settingGrid(
        settingGridRow("Backup Directory:", h("code", {}, backup.dir || "(unconfigured)")),
        settingGridRow("Latest Backup:", h("span", {}, backup.last_backup_file ? `${backup.last_backup_file} (${backup.last_backup_at})` : "None yet")),
        settingGridRow("Total Archives:", h("span", {}, String(backup.count ?? 0)))
      ),
    ],
  });

  return [headerCard, mediaCard, aiCard, integrationsCard, backupCard];
}
