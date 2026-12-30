import { h, api, toast, optionsEl } from "../ui/dom.js";

export function categoryColor(cat) {
  if (cat === "influencer_roots" || cat === "roots") return "warn";
  if (cat === "lateral_peer" || cat === "peers") return "accent";
  if (cat === "modern_scion" || cat === "scions") return "ok";
  return "";
}

export function categoryTitle(cat) {
  if (cat === "influencer_roots") return "ROOTS & INFLUENCER";
  if (cat === "lateral_peer") return "MISSING PEER";
  if (cat === "modern_scion") return "NEXT-WAVE SCION";
  return (cat || "DISCOVERY").replace(/_/g, " ").toUpperCase();
}

export async function curateArtistMix(a) {
  const res = await api("artist_mix", { artist: a.artist_name, album: a.album_to_play || undefined, minutes: 90 });
  if (!res || !res.success) { toast((res && res.error) || "Couldn't build the mix"); return; }
  toast(`${res.track_count} ${a.artist_name} tracks staged for review`);
  location.hash = "staged";
}

export function collectDiscoveryStyles(unownedList, dormantList) {
  const counts = new Map();
  [...(unownedList || []), ...(dormantList || [])].forEach((a) => {
    const seen = new Set();
    (a.styles || []).forEach((raw) => {
      const s = String(raw || "").trim();
      const k = s.toLowerCase();
      if (!s || seen.has(k)) return;
      seen.add(k);
      const prev = counts.get(k);
      counts.set(k, { label: prev ? prev.label : s, count: (prev ? prev.count : 0) + 1 });
    });
  });
  return [...counts.values()].sort((a, b) => (b.count - a.count) || a.label.localeCompare(b.label));
}

export function matchesDiscoveryStyle(artist, activeStyle) {
  if (!activeStyle || activeStyle === "All") return true;
  const target = activeStyle.toLowerCase();
  return (artist.styles || []).some((s) => String(s || "").toLowerCase() === target);
}

export function buildStyleSelect(sortedStyles, totalCount, activeStyle, onChange) {
  if (!sortedStyles.length) return null;
  const sel = optionsEl(
    [["All", `Style: All (${totalCount})`], ...sortedStyles.map((x) => [x.label, `${x.label} (${x.count})`])],
    activeStyle
  );
  sel.style.marginLeft = "auto";
  sel.onchange = () => onChange(sel.value);
  return sel;
}

export function buildStyleTagsRow(styles, activeStyle, onPick) {
  if (!styles || !styles.length) return null;
  return h(
    "div",
    { class: "row cd-signals" },
    h("span", { class: "muted small", style: "font-weight:700" }, "Styles:"),
    ...styles.slice(0, 3).map((tag) => {
      const active = activeStyle.toLowerCase() === String(tag).toLowerCase();
      return h(
        "button",
        {
          type: "button",
          class: `chip sm ${active ? "accent" : ""}`,
          style: "cursor:pointer",
          onclick: () => onPick(active ? "All" : tag),
        },
        tag
      );
    })
  );
}
