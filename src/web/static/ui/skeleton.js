import { h } from "./dom.js";

export function skeleton(width = "100%", height = "16px", borderRadius = "6px") {
  return h("div", {
    class: "skeleton-box",
    style: `width:${width};height:${height};border-radius:${borderRadius};`,
  });
}

export function skeletonCard(lines = 3) {
  const rowEls = [];
  for (let i = 0; i < lines; i++) {
    const w = i === 0 ? "40%" : (i === lines - 1 ? "60%" : "90%");
    rowEls.push(skeleton(w, "14px"));
  }
  return h("div", { class: "card skeleton-card" },
    skeleton("25%", "22px"),
    h("div", { style: "height:12px" }),
    ...rowEls
  );
}

export function skeletonTrackRows(count = 5) {
  const rows = [];
  for (let i = 0; i < count; i++) {
    rows.push(
      h("div", { class: "track skeleton-track" },
        h("div", { class: "idx" }, skeleton("14px", "14px", "4px")),
        h("div", { class: "info" },
          skeleton("55%", "15px"),
          h("div", { style: "height:6px" }),
          skeleton("35%", "12px")
        ),
        h("div", { class: "dur" }, skeleton("28px", "12px"))
      )
    );
  }
  return rows;
}
