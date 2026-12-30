import { h, api, actionBtn, toast, route } from "../ui/dom.js";
import { appIcon } from "../ui/icons.js";
import { gateEditBtn } from "../ui/permissions.js";

export function rateRowControls(entry) {
  const cur = entry.user_rating || "";
  const mkBtn = (val, labelNode, title, activeCls) => {
    const active = cur === val;
    return h("button", {
      type: "button",
      class: `btn sm${active ? " " + activeCls : ""}`,
      title,
      style: "padding:2px 6px;min-height:24px;display:inline-flex;align-items:center;gap:3px",
      onclick: async () => {
        const next = active ? "clear" : val;
        await api("rate_pulse_mix", { entry_id: entry.id, rating: next });
        entry.user_rating = next === "clear" ? null : next;
        route(true);
      },
    }, labelNode);
  };
  return h("div", { class: "row", style: "gap:3px;flex-shrink:0" },
    mkBtn("up", appIcon("thumbsUp"), "Loved this mix — favor this method", "primary"),
    mkBtn("ok", "OK", "OK — keep in rotation", "primary"),
    mkBtn("down", appIcon("thumbsDown"), "Not a fit — lower weight in rotation", "danger")
  );
}

export function rateArchiveControls(item) {
  const cur = item.user_rating || "";
  const isLinked = Boolean(item.pulse_entry_id);
  const targetId = item.archive_id || item.playlist_id || "";
  const mkBtn = (val, labelNode, title, activeCls) => {
    const active = cur === val;
    return h("button", {
      type: "button",
      class: `btn sm${active ? " " + activeCls : ""}`,
      title,
      style: "padding:2px 6px;min-height:24px;display:inline-flex;align-items:center;gap:3px",
      onclick: async (e) => {
        if (e) e.stopPropagation();
        const next = active ? "clear" : val;
        await api("rate_archived_playlist", { archive_id: targetId, rating: next });
        item.user_rating = next === "clear" ? null : next;
        route(true);
      },
    }, labelNode);
  };
  return h("div", { class: "row", style: "gap:3px;flex-shrink:0" },
    mkBtn("up", appIcon("thumbsUp"), isLinked ? "Loved this mix — favor this method" : "Loved this playlist", "primary"),
    mkBtn("ok", "OK", isLinked ? "OK — keep in rotation" : "OK — solid playlist", "primary"),
    mkBtn("down", appIcon("thumbsDown"), isLinked ? "Not a fit — lower weight in rotation" : "Not a fit", "danger")
  );
}

export function rateActiveControls(item) {
  const cur = item.user_rating || "";
  const isLinked = Boolean(item.pulse_entry_id);
  const targetId = String(item.rating_key || item.navidrome_id || item.jellyfin_id || "");
  const altIds = [item.plex_rating_key, item.navidrome_id, item.jellyfin_id]
    .map((v) => String(v || "").trim())
    .filter((v) => v && v !== targetId);
  const mkBtn = (val, labelNode, title, activeCls) => {
    const active = cur === val;
    return h("button", {
      type: "button",
      class: `btn sm${active ? " " + activeCls : ""}`,
      title,
      style: "padding:2px 6px;min-height:24px;display:inline-flex;align-items:center;gap:3px",
      onclick: async (e) => {
        if (e) e.stopPropagation();
        const next = active ? "clear" : val;
        await api("rate_active_playlist", {
          playlist_id: targetId,
          rating: next,
          alt_ids: altIds,
          title: item.title || item.name || "",
        });
        item.user_rating = next === "clear" ? null : next;
        route(true);
      },
    }, labelNode);
  };
  return h("div", { class: "row", style: "gap:3px;flex-shrink:0" },
    mkBtn("up", appIcon("thumbsUp"), isLinked ? "Loved this mix — favor this method" : "Loved this playlist", "primary"),
    mkBtn("ok", "OK", isLinked ? "OK — keep in rotation" : "OK — solid playlist", "primary"),
    mkBtn("down", appIcon("thumbsDown"), isLinked ? "Not a fit — lower weight in rotation" : "Not a fit", "danger")
  );
}

export function learnedMethodRatingsCard(ratingsSummary) {
  const summary = ratingsSummary || {};
  const ratingMethods = Array.isArray(summary.methods) ? summary.methods : [];
  const fmtScore = (v) => {
    const num = Number(v || 0);
    if (Math.abs(num) < 0.01) return "—";
    return (num > 0 ? "+" : "") + num.toFixed(2);
  };
  const resetRatingsBtn = gateEditBtn(actionBtn("Reset Learned Ratings", "sm danger", async () => {
    if (!confirm("Reset all explicit mix ratings (Up / OK / Down) and learned outcome weights back to neutral? Your playlist history entries will be kept.")) return;
    await api("reset_mix_ratings", {});
    toast("Learned method ratings reset");
    route(true);
  }));
  if (!summary.has_learned_data) resetRatingsBtn.disabled = true;

  return h("div", { class: "card" },
    h("div", { class: "row between", style: "align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px" },
      h("div", { class: "row", style: "gap:8px;align-items:center" },
        appIcon("chart"),
        h("h2", { style: "margin:0;font-size:0.88rem;letter-spacing:0.04em;text-transform:uppercase;color:var(--muted)" }, "LEARNED METHOD RATINGS"),
        h("span", { class: "chip sm" }, `${summary.half_life_days || 30}-day decay`)
      ),
      h("div", { class: "row", style: "gap:6px;align-items:center" },
        summary.total_rated ? h("span", { class: "chip sm ok" }, `${summary.total_up || 0} Up`) : null,
        summary.total_rated ? h("span", { class: "chip sm accent" }, `${summary.total_ok || 0} OK`) : null,
        summary.total_rated ? h("span", { class: "chip sm warn" }, `${summary.total_down || 0} Down`) : null,
        resetRatingsBtn
      )
    ),
    ratingMethods.length ? h("div", { class: "stack", style: "gap:6px" },
      ...ratingMethods.map((m) => {
        const sc = m.scores || {};
        return h("div", { class: "list-row method-rating-row" },
          h("span", { class: "t method-rating-name" }, m.label || m.id),
          h("span", { class: "muted small method-rating-counts" }, `${m.up || 0} / ${m.ok || 0} / ${m.down || 0}`),
          h("div", { class: "method-rating-chips" },
            h("span", { class: "chip sm" }, `AM ${fmtScore(sc.morning)}`),
            h("span", { class: "chip sm" }, `PM ${fmtScore(sc.afternoon)}`),
            h("span", { class: "chip sm" }, `EVE ${fmtScore(sc.evening)}`)
          )
        );
      })
    ) : h("p", { class: "muted small" }, "No method rotation history yet."),
    h("p", { class: "muted small", style: "margin:8px 0 0" }, "Ratings and play outcomes decay with a 30-day half-life and weight Daily Rotate per time of day.")
  );
}
