import { el, clear } from "./dom.js";

let backdrop;
let dialog;
let lastFocus;
let trapHandler;

const FOCUSABLE =
  'button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

function ensure() {
  if (backdrop) return;
  backdrop = el("div", { className: "dialog-backdrop" });
  dialog = el("div", {
    className: "dialog",
    role: "dialog",
    "aria-modal": "true",
    tabIndex: "-1",
  });
  backdrop.addEventListener("click", closeDialog);
  document.body.append(backdrop, dialog);
}

function trapFocus(e) {
  if (e.key !== "Tab" || !dialog?.classList.contains("open")) return;
  const nodes = [...dialog.querySelectorAll(FOCUSABLE)].filter(
    (n) => n.offsetParent !== null || n === document.activeElement
  );
  if (!nodes.length) {
    e.preventDefault();
    dialog.focus();
    return;
  }
  const first = nodes[0];
  const last = nodes[nodes.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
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
  if (trapHandler) document.removeEventListener("keydown", trapHandler);
  trapHandler = trapFocus;
  document.addEventListener("keydown", trapHandler);
  const focusable = dialog.querySelector(FOCUSABLE);
  (focusable || dialog).focus();
}

export function closeDialog() {
  if (!dialog) return;
  backdrop.classList.remove("open");
  dialog.classList.remove("open");
  if (trapHandler) {
    document.removeEventListener("keydown", trapHandler);
    trapHandler = null;
  }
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
