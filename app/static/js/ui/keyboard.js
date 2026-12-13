import { isDrawerOpen, closeDrawer } from "./drawer.js";
import { closeDialog } from "./dialog.js";
import { openDialog } from "./dialog.js";
import { el } from "./dom.js";

export function bindKeyboard({ onMove, onOpen, onApprove, onReject }) {
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    if (["INPUT", "TEXTAREA", "SELECT"].includes(tag)) return;

    if (e.key === "Escape") {
      closeDialog();
      if (isDrawerOpen()) closeDrawer();
      return;
    }
    if (e.key === "?") {
      e.preventDefault();
      openDialog({
        title: "Keyboard shortcuts",
        body: el("div", { className: "muted" }, [
          el("p", { text: "j / k — move between rows" }),
          el("p", { text: "Enter — open review" }),
          el("p", { text: "a — approve · r — reject" }),
          el("p", { text: "Esc — close · ? — this sheet" }),
        ]),
        actions: [el("button", { type: "button", className: "btn btn-primary", text: "Got it", onClick: () => closeDialog() })],
      });
      return;
    }
    if (e.key === "a") {
      e.preventDefault();
      onApprove?.();
      return;
    }
    if (e.key === "r") {
      e.preventDefault();
      onReject?.();
      return;
    }
    if (isDrawerOpen()) return;
    if (e.key === "j") onMove?.(1);
    if (e.key === "k") onMove?.(-1);
    if (e.key === "Enter") onOpen?.();
  });
}
