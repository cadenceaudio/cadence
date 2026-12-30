import { h, fmtTs } from "../ui/dom.js";

export function publishAuditCard(auditRes) {
  const auditEntries = (auditRes && auditRes.entries) || [];
  const auditRows = auditEntries.length ? auditEntries.slice(0, 15).map((e) => {
    const who = [e.device, e.user].filter(Boolean).join(" · ") || e.ip || "Web Client";
    const dest = (e.destinations || []).join(", ");
    const label = e.title ? `${e.action.replace(/_/g, " ")}: ${e.title}` : e.action.replace(/_/g, " ");
    const sub = [who, dest, e.ts ? fmtTs(e.ts) : "", e.error || ""].filter(Boolean).join(" · ");
    return h("div", { class: "list-row" },
      h("div", { class: "info" },
        h("div", { class: "row between" },
          h("div", { class: "t" }, label),
          h("span", { class: `chip sm ${e.success ? "ok" : "bad"}` }, e.success ? "Published" : "Failed")
        ),
        h("div", { class: "muted small" }, sub)
      )
    );
  }) : [h("p", { class: "muted small" }, "No web publish actions recorded yet.")];

  return h("div", { class: "card" },
    h("h2", {}, `Recent Web Publish Audit (${auditEntries.length})`),
    ...auditRows
  );
}
