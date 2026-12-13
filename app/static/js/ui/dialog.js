import { el, clear } from "./dom.js";

let backdrop;
let dialog;
let lastFocus;

function ensure() {
  if (backdrop) return;
  backdrop = el("div", { className: "dialog-backdrop" });
  dialog = el("div", { className: "dialog", role: "dialog", "aria-modal": "true" });
  backdrop.addEventListener("click", closeDialog);
  document.body.append(backdrop, dialog);
}

export function openDialog({ title, body, actions }) {
  ensure();
  lastFocus = document.activeElement;
  clear(dialog);
  dialog.append(
    el("h3", { text: title }),
    typeof body === "string" ? el("p", { className: "muted", text: body }) : body,
    el("div", { className: "actions" }, actions || [])
  );
  backdrop.classList.add("open");
  dialog.classList.add("open");
  const focusable = dialog.querySelector("button, input, textarea, select, [href]");
  (focusable || dialog).focus();
}

export function closeDialog() {
  if (!dialog) return;
  backdrop.classList.remove("open");
  dialog.classList.remove("open");
  if (lastFocus && lastFocus.focus) lastFocus.focus();
}

export function promptDialog({
  title,
  label,
  message,
  placeholder = "",
  confirmLabel = "Confirm",
  danger = false,
}) {
  return new Promise((resolve) => {
    const input = el("textarea", {
      className: "input",
      rows: "3",
      placeholder,
      "aria-label": label || title,
    });
    openDialog({
      title,
      body: el("div", { className: "field-grid" }, [
        message ? el("p", { className: "muted", text: message }) : null,
        el("label", { className: "muted", text: label || "" }),
        input,
      ]),
      actions: [
        el("button", {
          type: "button",
          className: "btn btn-ghost",
          text: "Cancel",
          onClick: () => {
            closeDialog();
            resolve(null);
          },
        }),
        el("button", {
          type: "button",
          className: danger ? "btn btn-danger" : "btn btn-primary",
          text: confirmLabel,
          onClick: () => {
            const value = input.value.trim();
            if (!value) {
              input.focus();
              return;
            }
            closeDialog();
            resolve(value);
          },
        }),
      ],
    });
    setTimeout(() => input.focus(), 20);
  });
}

export function confirmDialog({ title, message, confirmLabel = "Confirm", danger = false }) {
  return new Promise((resolve) => {
    openDialog({
      title,
      body: el("p", { className: "muted", text: message || "" }),
      actions: [
        el("button", {
          type: "button",
          className: "btn btn-ghost",
          text: "Cancel",
          onClick: () => {
            closeDialog();
            resolve(false);
          },
        }),
        el("button", {
          type: "button",
          className: danger ? "btn btn-danger" : "btn btn-primary",
          text: confirmLabel,
          onClick: () => {
            closeDialog();
            resolve(true);
          },
        }),
      ],
    });
  });
}
