// This device's Edit permission, learned from `ping`. The server enforces it; this only shapes the UI.
import { toast } from "./toast.js";

let edit = true;

export const canEdit = () => edit;

export function setCanEdit(value) {
  edit = value !== false;
  document.body.classList.toggle("read-only", !edit);
}

export const READ_ONLY_HINT = "This device is read-only. Enable Edit for it in Remote Web Access on the Mac.";

export function gateEditBtn(...buttons) {
  if (!edit) buttons.forEach((b) => { if (b) { b.disabled = true; b.title = READ_ONLY_HINT; } });
  return buttons[0];
}

// Called by api() on a 403. Deferred so the reason replaces a caller's generic "Failed" toast.
export function explainDenied(data) {
  if (data && data.code === "edit_not_allowed") setTimeout(() => toast(data.error || READ_ONLY_HINT), 50);
}
