import { el, clear, money } from "../ui/dom.js";
import { getState, setState } from "../state.js";

export function renderStats(host) {
  const { stats, filter } = getState();
  const counts = stats.counts || {};
  const tiles = [
    { key: "needs_review", label: "Needs review", value: String(counts.needs_review || 0) },
    { key: "validated", label: "Validated", value: String(counts.validated || 0) },
    { key: "approved", label: "Approved", value: String(counts.approved || 0) },
    { key: "failed", label: "Failed", value: String((counts.failed || 0) + (counts.rejected || 0)) },
  ];
  const approvedPairs = Object.entries(stats.approved_total || {});
  const approvedLabel =
    approvedPairs.length === 0
      ? money(0, "INR")
      : approvedPairs.map(([c, v]) => money(v, c)).join(" · ");

  clear(host);
  const grid = el("div", { className: "stats", "aria-label": "Invoice statistics" });
  for (const t of tiles) {
    grid.appendChild(
      el("button", {
        type: "button",
        className: `stat-tile${filter === t.key ? " active" : ""}`,
        onClick: () => setState({ filter: filter === t.key ? "" : t.key }),
      }, [
        el("div", { className: "label", text: t.label }),
        el("div", { className: "value", text: t.value }),
      ])
    );
  }
  // Display-only value; click still filters to approved, but does not steal the "active" look
  // from the Approved count tile (avoids looking selected when filter is empty).
  grid.appendChild(
    el("button", {
      type: "button",
      className: "stat-tile stat-tile-value",
      onClick: () => setState({ filter: filter === "approved" ? "" : "approved" }),
    }, [
      el("div", { className: "label", text: "Approved value" }),
      el("div", { className: "value", text: approvedLabel }),
    ])
  );
  host.appendChild(grid);
}
