import { h, api, actionBtn, toast, route } from "./dom.js";
import { gateEditBtn } from "./permissions.js";

export function locationSourceLabel(weather) {
  if (!weather || typeof weather !== "object") return "";
  if (weather.device_location_active || weather.location_source === "device") return "Travel";
  if (weather.location_source === "home") return "Home";
  if (weather.location_source === "ip") return "IP";
  return "";
}

export function locationSubtitle(weather) {
  if (!weather || typeof weather !== "object") return "Seasonal & Acoustic Alignment";
  const city = (weather.city || "").trim();
  const src = locationSourceLabel(weather);
  if (city && src) return `${city} • ${src}`;
  if (city) return city;
  return "Seasonal & Acoustic Alignment";
}

export async function detectAndSetLocation({ onDone } = {}) {
  if (!window.isSecureContext) {
    toast("Browser location requires HTTPS (use Tailscale Serve or LAN TLS).");
    return { success: false, reason: "insecure_context" };
  }
  if (!navigator.geolocation) {
    toast("Geolocation is not supported in this browser.");
    return { success: false, reason: "unsupported" };
  }
  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const lat = Math.round(pos.coords.latitude * 100) / 100;
          const lon = Math.round(pos.coords.longitude * 100) / 100;
          const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
          const res = await api("set_location", { lat, lon, timezone, source: "web" });
          if (res && res.success) {
            const city = res.weather?.city || "Current Location";
            toast(`Weather location updated to ${city} (24h travel override)`);
            if (onDone) onDone(res);
            else route(true);
          } else {
            toast(res?.error || "Failed to update location");
          }
          resolve(res);
        } catch (err) {
          toast(String(err));
          resolve({ success: false, error: String(err) });
        }
      },
      (err) => {
        const msgs = {
          1: "Location permission denied. Allow location access in your browser settings.",
          2: "Location unavailable on this device.",
          3: "Location request timed out.",
        };
        toast(msgs[err.code] || "Could not detect location.");
        resolve({ success: false, error: err.message });
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 }
    );
  });
}

export async function resetLocationToHome({ onDone } = {}) {
  const res = await api("clear_location", {});
  if (res && res.success) {
    const city = res.weather?.city || "Home";
    toast(`Location reset to ${city}`);
    if (onDone) onDone(res);
    else route(true);
  } else {
    toast(res?.error || "Failed to reset location");
  }
  return res;
}

export function buildLocationButtons(weather, { compact = false, onUpdated } = {}) {
  const wrap = h("div", { class: "row", style: "gap:6px;align-items:center;flex-wrap:wrap" });
  const detectLabel = compact ? "📍 Update" : "Use My Location";
  const detectBtn = gateEditBtn(actionBtn(detectLabel, compact ? "sm" : "", async () => {
    detectBtn.disabled = true;
    try {
      await detectAndSetLocation({ onDone: onUpdated });
    } finally {
      detectBtn.disabled = false;
    }
  }));
  if (!window.isSecureContext) {
    detectBtn.title = "Requires HTTPS (Tailscale Serve or LAN TLS)";
  }
  wrap.append(detectBtn);

  if (weather && weather.device_location_active) {
    const resetBtn = gateEditBtn(actionBtn(compact ? "Reset" : "Reset to Home", "sm", async () => {
      resetBtn.disabled = true;
      try {
        await resetLocationToHome({ onDone: onUpdated });
      } finally {
        resetBtn.disabled = false;
      }
    }));
    wrap.append(resetBtn);
  }
  return wrap;
}
