import { el } from "./dom.js";

let host;

function ensureHost() {
  if (!host) {
    host = el("div", { className: "toast-host", "aria-live": "polite" });
    document.body.appendChild(host);
  }
  return host;
}

export function toast(message, { requestId, timeout = 4200, actionLabel, onAction } = {}) {
  const node = el("div", { className: "toast", role: "status" }, [
    el("div", {}, [
      el("div", { text: message }),
      requestId
        ? el("button", {
            type: "button",
            className: "btn-sm",
            text: `ID ${requestId.slice(0, 8)}…`,
            title: "Copy request ID",
            onClick: async () => {
              try {
                await navigator.clipboard.writeText(requestId);
              } catch {
                /* ignore */
              }
            },
          })
        : null,
      actionLabel && onAction
        ? el("button", {
            type: "button",
            className: "btn-sm toast-action",
            text: actionLabel,
            onClick: () => {
              node.remove();
              onAction();
            },
          })
        : null,
    ]),
    el("button", {
      type: "button",
      text: "×",
      "aria-label": "Dismiss",
      onClick: () => node.remove(),
    }),
  ]);
  ensureHost().appendChild(node);
  setTimeout(() => node.remove(), timeout);
}
