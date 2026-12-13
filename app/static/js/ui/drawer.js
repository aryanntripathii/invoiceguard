import { el } from "./dom.js";

let backdrop;
let panel;
let lastFocus;
let onCloseCb;

function ensure() {
  if (backdrop) return;
  backdrop = el("div", { className: "drawer-backdrop" });
  panel = el("aside", {
    className: "drawer",
    role: "dialog",
    "aria-modal": "true",
    "aria-label": "Invoice review",
  });
  backdrop.addEventListener("click", () => closeDrawer());
  document.body.append(backdrop, panel);
}

export function openDrawer(content, { onClose } = {}) {
  ensure();
  lastFocus = document.activeElement;
  onCloseCb = onClose;
  while (panel.firstChild) panel.removeChild(panel.firstChild);
  panel.appendChild(content);
  backdrop.classList.add("open");
  panel.classList.add("open");
  const focusable = panel.querySelector("button, [href], input, select, textarea");
  (focusable || panel).focus();
}

export function closeDrawer() {
  if (!panel) return;
  backdrop.classList.remove("open");
  panel.classList.remove("open");
  if (typeof onCloseCb === "function") onCloseCb();
  onCloseCb = null;
  if (lastFocus && lastFocus.focus) lastFocus.focus();
}

export function getDrawerEl() {
  ensure();
  return panel;
}

export function isDrawerOpen() {
  return !!(panel && panel.classList.contains("open"));
}
