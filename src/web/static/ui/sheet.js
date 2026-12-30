import { h } from "./dom.js";
import { appIcon } from "./icons.js";

let activeSheet = null;

export function showSheet(title, contentEl, onCloseOrOptions, maybeOptions) {
  hideSheet();

  let onClose = null;
  let options = {};
  if (typeof onCloseOrOptions === "function") {
    onClose = onCloseOrOptions;
    if (maybeOptions && typeof maybeOptions === "object") options = maybeOptions;
  } else if (onCloseOrOptions && typeof onCloseOrOptions === "object") {
    options = onCloseOrOptions;
    if (typeof options.onClose === "function") onClose = options.onClose;
  }

  const isModal = Boolean(options.modal);
  const pfx = isModal ? "cadence-modal" : "sheet";

  const closeBtn = h("button", {
    type: "button",
    class: `${pfx}-close`,
    "aria-label": "Close",
    onclick: () => hideSheet(),
  }, "✕");

  const headerLeftChildren = [];
  if (options.icon) {
    const ico = typeof options.icon === "string" ? appIcon(options.icon) : options.icon;
    headerLeftChildren.push(ico);
  }

  const titleGroup = h("div", { class: `${pfx}-title-group` },
    h("h3", { class: `${pfx}-title` }, title),
    options.subtitle ? h("div", { class: `${pfx}-subtitle`, title: options.subtitle }, options.subtitle) : null
  );
  headerLeftChildren.push(titleGroup);

  const headerRightChildren = [];
  if (options.doneText) {
    headerRightChildren.push(h("button", {
      type: "button",
      class: `btn sm primary ${pfx}-done-btn`,
      onclick: () => {
        if (typeof options.onDone === "function") options.onDone();
        hideSheet();
      }
    }, options.doneText));
  }
  headerRightChildren.push(closeBtn);

  const header = h("div", { class: `${pfx}-header` },
    h("div", { class: `${pfx}-header-left` }, ...headerLeftChildren),
    h("div", { class: `${pfx}-header-right` }, ...headerRightChildren)
  );

  const body = h("div", { class: `${pfx}-body` }, contentEl);

  const containerClasses = [isModal ? "cadence-modal-dialog" : "sheet-container"];
  if (isModal) containerClasses.push("modal-window");
  if (options.className) containerClasses.push(options.className);

  const container = h("div", {
    class: containerClasses.join(" "),
    role: "dialog",
    "aria-modal": "true"
  },
    isModal ? null : h("div", { class: "sheet-grabber", "aria-hidden": "true" }),
    header,
    body
  );

  if (options.maxWidth) {
    container.style.maxWidth = options.maxWidth;
  }

  const backdropClasses = [isModal ? "cadence-modal-backdrop" : "sheet-backdrop"];
  if (isModal) backdropClasses.push("modal-mode");

  const backdrop = h("div", {
    class: backdropClasses.join(" "),
    onclick: (e) => {
      if (e.target === backdrop) hideSheet();
    },
  }, container);

  const onKey = (e) => {
    if (e.key === "Escape") hideSheet();
  };
  window.addEventListener("keydown", onKey);

  activeSheet = {
    backdrop,
    close: () => {
      window.removeEventListener("keydown", onKey);
      backdrop.classList.add("closing");
      setTimeout(() => {
        backdrop.remove();
        if (onClose) onClose();
      }, 200);
      activeSheet = null;
    },
  };

  document.body.append(backdrop);
  requestAnimationFrame(() => backdrop.classList.add("open"));
  return activeSheet;
}

export function hideSheet() {
  if (activeSheet) {
    activeSheet.close();
  }
}
