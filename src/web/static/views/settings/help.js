import { h } from "../../ui/dom.js";
import { settingCard } from "../../ui/settings_kit.js";

const TOPICS = [
  {
    title: "AI DJ Curation Methods",
    keywords: "ai dj adaptive sonic chain deep dynamics album vault instrumental external radar bass showcase rotate",
    bullets: [
      "Adaptive (Default): Blends favorites, listening history, and prompt mood.",
      "Sonic Chain: Chains sound-alike tracks via AudioMuse and Plex Sonic embeddings.",
      "Deep Dynamics & Album Vault: Surfaces overlooked deep cuts and full album highlights.",
      "External Radar & Bass Showcase: Uses ListenBrainz signals or low-end dynamics focus.",
    ],
  },
  {
    title: "Flow & Circadian Shifts",
    keywords: "daily cadence pulse morning afternoon evening circadian mirror context archetype picks hybrid sonic drift",
    bullets: [
      "Schedules up to 3 shifts (Morning, Afternoon, Evening) with catch-up if offline.",
      "Context Archetype adapts to sleep/recovery, local weather, workouts, and weekday.",
      "Circadian Mirror reflects what you naturally listen to around that hour.",
    ],
  },
  {
    title: "Equilibrium Bridge (Local, iCloud & LAN HTTPS/mDNS)",
    keywords: "equilibrium bridge pairing token lan address cloud developer cadence bridge copy token wifi subnet bonjour mdns readiness",
    bullets: [
      "Path in Equilibrium: Equilibrium Studio › Settings › Cloud & Developer › Cadence Bridge (LAN Sync).",
      "Turn on Enable Cadence Bridge (LAN Sync) (shows a green Running badge), then click Copy Token.",
      "If connecting over local Wi-Fi while Equilibrium's Remote Web is Tailscale-only, enable Allow home Wi-Fi subnet.",
      "In Continuum, paste into Pairing Token and click Save / Test Connection (LAN Address is advertised via Bonjour _equilibrium._tcp.local.).",
      "Auto mode checks Local & iCloud snapshots first and falls back to LAN only when missing, >1 hour old, or from a prior day.",
    ],
  },
  {
    title: "Sonic Bridges, Cooldowns & Guardrails",
    keywords: "sonic bridges cohesion artist cooldown playback guard excluded genres cap",
    bullets: [
      "Sonic Bridges insert smooth stepping-stone tracks between contrasting genres or tempos.",
      "Artist Cooldown & Min Spacing prevent repeat artists across back-to-back playlists.",
      "Playback Guard skips tracks you recently skipped or heard.",
    ],
  },
  {
    title: "Remote Web & Docker Access",
    keywords: "remote web pairing read-only edit docker server tls certificate",
    bullets: [
      "Pair browsers using one-time 8-character codes; new devices start read-only until Edit is enabled.",
      "Settings changes in editable panes save immediately to the Continuum server.",
      "Download the optional .cer certificate under Remote Web Access to trust local HTTPS.",
      "Private LAN / VPN Only: Never port-forward or expose Continuum to the public internet. Provided as-is under GPLv3 with no warranty or liability.",
    ],
  },
];

export function renderHelpSettings() {
  const input = h("input", {
    type: "search",
    placeholder: "Search setup guide, Equilibrium pairing token, bridges, methods…",
    style: "max-width:480px",
  });
  const grid = h("div", { class: "sc-help-grid", style: "margin-top:12px" });

  const renderList = (q) => {
    const term = q.trim().toLowerCase();
    const matches = term
      ? TOPICS.filter((t) => t.title.toLowerCase().includes(term) || t.keywords.includes(term) || t.bullets.some((b) => b.toLowerCase().includes(term)))
      : TOPICS;

    if (!matches.length) {
      grid.replaceChildren(h("p", { class: "muted small" }, "No matching help topics found."));
      return;
    }
    grid.replaceChildren(...matches.map((t) =>
      h("div", { class: "sc-help-topic" },
        h("h3", {}, t.title),
        h("ul", {}, ...t.bullets.map((b) => h("li", {}, b)))
      )
    ));
  };

  input.oninput = () => renderList(input.value);
  renderList("");

  return [settingCard({
    icon: "settings-help",
    accent: "#0a84ff",
    title: "Help & Setup Guide",
    subtitle: "Ecosystem documentation, Equilibrium Bridge pairing steps, and curation method reference.",
    children: [input, grid],
  })];
}
