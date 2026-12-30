import { h, api } from "../ui/dom.js";
import { canEdit, gateEditBtn, READ_ONLY_HINT } from "../ui/permissions.js";
import { toast } from "../ui/toast.js";

async function save(values) {
  const res = await api("fit_genres_set", values);
  if (!res.success) toast(res.error || "Could not save");
  else window.dispatchEvent(new CustomEvent("cadence:fit-genres-changed", { detail: res }));
  return res;
}

// Genre Steering & Vibe Focus: global chips (selected set), Variety Guard and Remember toggles.
export function genreSteeringBlock(g) {
  let selected = new Set(g.selected_global_genres || []);
  const cooldown = new Set(g.cooldown_recent_genres_list || []);
  const chips = h("div", { class: "genre-chips" });
  const paint = () => chips.replaceChildren(...(g.available_global_genres || []).map((name) => {
    const on = selected.has(name);
    return h("button", {
      type: "button", class: `genre-chip ${on ? "on" : ""}`, "aria-pressed": String(on),
      disabled: !canEdit(),
      title: !canEdit() ? READ_ONLY_HINT : (cooldown.has(name) ? "Cooling down (played recently)" : ""),
      onclick: async () => {
        on ? selected.delete(name) : selected.add(name);
        paint();
        const r = await save({ selected: [...selected] });
        if (!r.success) { on ? selected.add(name) : selected.delete(name); paint(); }
      },
    }, name);
  }));
  window.addEventListener("cadence:fit-genres-changed", (ev) => {
    if (!chips.isConnected || !ev.detail) return;
    selected = new Set(ev.detail.selected_global_genres || []);
    paint();
  });
  paint();
  const check = (label, key, val) => {
    const el = h("input", { type: "checkbox", checked: !!val, disabled: !canEdit() });
    el.onchange = async () => {
      const r = await save({ [key]: el.checked });
      if (!r.success) el.checked = !el.checked;
    };
    return h("label", { class: "row", style: "gap:6px;cursor:pointer", title: canEdit() ? "" : READ_ONLY_HINT }, el, label);
  };
  return h("div", {},
    h("div", { style: "font-weight:600;margin-bottom:8px" }, "Genre Steering & Vibe Focus:"),
    chips,
    h("div", { class: "row", style: "gap:18px;margin-top:10px;flex-wrap:wrap" },
      check("Variety Guard (Cooldown Recent Genres)", "cooldown", g.cooldown_recent_genres),
      check("Remember Genre per Routine", "sticky", g.sticky_routine_genres)));
}

// Steer & Re-Roll popover content for one routine; calls onRun(genre|"").
export function steerPanel(routineId, onRun) {
  const box = h("div", { class: "steer-panel", hidden: true });
  const input = h("input", { type: "text", placeholder: "e.g. Dark Cyberpunk 140bpm", maxlength: 120 });
  const pill = (label, extra = "", value = label) => h("button", { type: "button", class: `genre-chip ${extra}`, onclick: () => onRun(value) }, label);
  const list = h("div", { class: "steer-body" });
  const runBtn = h("button", { type: "button", class: "btn sm", style: "margin-top:8px", onclick: () => onRun("") }, "Standard Curate");

  const load = async () => {
    const r = await api("fit_routine_suggestions?routine_id=" + encodeURIComponent(routineId)).catch(() => ({}));
    const sticky = (r.sticky_routine_genres !== false && r.sticky_genre) ? r.sticky_genre : "";
    const allGlobal = r.available_global_genres || [];
    const selectedSet = new Set(r.selected_global_genres || []);
    const nodes = [];

    const draw = () => {
      nodes.length = 0;
      const globalTags = [...selectedSet];

      if (sticky) {
        const clearBtn = gateEditBtn(h("button", {
          type: "button", class: "btn sm secondary",
          onclick: async () => {
            const res = await api("fit_routine_clear", { routine_id: routineId });
            if (res.success) load();
            else toast(res.error || "Could not clear sticky tag");
          },
        }, "Clear"));
        const useGlobalBtn = globalTags.length ? gateEditBtn(h("button", {
          type: "button", class: "btn sm",
          onclick: async () => {
            const res = await api("fit_routine_clear", { routine_id: routineId });
            if (res.success) onRun("");
            else toast(res.error || "Could not switch to global focus");
          },
        }, "Use Global")) : null;
        nodes.push(
          h("div", { class: "row between", style: "gap:6px;flex-wrap:wrap;margin:6px 0;padding:6px 8px;border-radius:6px;background:rgba(255,149,0,.12)" },
            h("span", { style: "font-size:12px" }, h("b", {}, `Sticky Override: ${sticky}`), globalTags.length ? h("span", { class: "muted", style: "display:block;font-size:11px" }, `Replaces your ${globalTags.length} top Genre Steering filter(s).`) : null),
            h("span", { class: "row", style: "gap:4px" }, useGlobalBtn, clearBtn))
        );
      }

      if (allGlobal.length) {
        const badge = (sticky && globalTags.length) ? `Overridden (${globalTags.length})` : (globalTags.length ? `${globalTags.length} Active` : "None selected");
        nodes.push(
          h("div", { class: "steer-h" }, `GENRE STEERING & VIBE FOCUS · ${badge}`),
          h("div", { class: "genre-chips", style: sticky ? "opacity:0.72" : "" }, ...allGlobal.map((g) => {
            const on = selectedSet.has(g);
            return h("button", {
              type: "button", class: `genre-chip ${on ? "on" : ""}`, "aria-pressed": String(on),
              disabled: !canEdit(),
              title: canEdit() ? "" : READ_ONLY_HINT,
              onclick: async () => {
                on ? selectedSet.delete(g) : selectedSet.add(g);
                draw();
                const res = await save({ selected: [...selectedSet] });
                if (!res.success) { on ? selectedSet.add(g) : selectedSet.delete(g); draw(); }
              },
            }, g);
          }))
        );
      }

      const sec = (title, items) => items && items.length ? [h("div", { class: "steer-h" }, title), h("div", { class: "genre-chips" }, ...items.map((x) => pill(x)))] : [];
      nodes.push(...sec("DISCOVER UNDER-PLAYED STYLES", r.underplayed_genres), ...sec("ROUTINE VIBE PRESETS", r.vibe_suggestions));
      list.replaceChildren(...nodes);

      if (sticky) runBtn.textContent = `Re-Roll Sticky (${sticky})`;
      else if (globalTags.length) runBtn.textContent = `Re-Roll Selected Genres (${globalTags.length})`;
      else runBtn.textContent = "Standard Curate";
    };
    draw();
  };

  input.onkeydown = (e) => { if (e.key === "Enter" && input.value.trim()) onRun(input.value.trim()); };
  box.append(h("div", { style: "font-weight:600" }, "Steer & Re-Roll Mix"), list,
    h("div", { class: "steer-h" }, "CUSTOM GENRE OR MOOD"), input, runBtn);
  box.toggle = () => { box.hidden = !box.hidden; if (!box.hidden) load(); };
  return box;
}
