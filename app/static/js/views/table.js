import { el, clear, money } from "../ui/dom.js";
import { statusIcon } from "../ui/icons.js";
import { statusLabel } from "../ui/status.js";
import { getState, setState } from "../state.js";

/** Renders tabs + rows into the invoices card body (toolbar lives outside and stays focused). */
export function renderTable(host, { onOpen }) {
  const { invoices, loading, filter, stats, selectedId, count } = getState();
  clear(host);

  const counts = stats.counts || {};
  const tabs = el("div", { className: "tabs", role: "tablist" });
  const tabDefs = [
    ["", "All", stats.total || 0],
    ["needs_review", "Needs review", counts.needs_review || 0],
    ["validated", "Validated", counts.validated || 0],
    ["approved", "Approved", counts.approved || 0],
    ["failed", "Failed", (counts.failed || 0) + (counts.rejected || 0)],
  ];
  for (const [status, label, n] of tabDefs) {
    tabs.appendChild(
      el("button", {
        type: "button",
        role: "tab",
        className: `tab${filter === status ? " active" : ""}`,
        "aria-selected": filter === status ? "true" : "false",
        onClick: () => setState({ filter: status }),
      }, [
        el("span", { text: label }),
        el("span", { className: "count", text: ` ${n}` }),
      ])
    );
  }
  host.appendChild(tabs);

  if (loading && !invoices.length) {
    host.appendChild(el("div", { className: "empty muted" }, [
      el("div", { className: "skeleton" }),
      el("div", { className: "skeleton" }),
      el("div", { className: "skeleton" }),
    ]));
    return;
  }

  if (!invoices.length) {
    host.appendChild(
      el("div", {
        className: "empty muted",
        text: filter
          ? `No invoices in “${statusLabel(filter)}”.`
          : "No invoices yet. Drop PDFs or load samples.",
      })
    );
    return;
  }

  const table = el("table", { className: "data" });
  table.appendChild(
    el("thead", {}, [
      el("tr", {}, [
        el("th", { text: "Status" }),
        el("th", { text: "Vendor" }),
        el("th", { text: "Number" }),
        el("th", { text: "Date" }),
        el("th", { className: "num", text: "Total" }),
        el("th", { text: "Issues" }),
      ]),
    ])
  );
  const tbody = el("tbody");
  for (const inv of invoices) {
    const pending = inv.status === "queued" || inv.status === "extracting";
    const issueCount = (inv.issues || []).filter((i) => i.severity === "error").length;
    const tr = el("tr", {
      className: `clickable${pending ? " shimmer" : ""}${selectedId === inv.id ? " selected" : ""}`,
      dataset: { id: inv.id },
      tabIndex: "0",
      onClick: () => onOpen(inv.id),
      onKeydown: (e) => {
        if (e.key === "Enter") onOpen(inv.id);
      },
    });
    const pill = el("span", { className: `pill pill-${inv.status}` });
    pill.append(statusIcon(inv.status), document.createTextNode(` ${statusLabel(inv.status)}`));
    tr.append(
      el("td", {}, [pill]),
      el("td", {}, [
        el("div", { text: inv.vendor_name || "—" }),
        el("div", { className: "muted", text: inv.filename || "" }),
      ]),
      el("td", { className: "mono", text: inv.invoice_number || "—" }),
      el("td", { text: inv.invoice_date || "—" }),
      el("td", { className: "num", text: money(inv.total, inv.currency) }),
      el("td", {}, [
        issueCount
          ? el("span", { className: "chip chip-amber", text: `${issueCount} issue${issueCount === 1 ? "" : "s"}` })
          : el("span", { className: "muted", text: "—" }),
      ])
    );
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  host.appendChild(table);
  host.appendChild(
    el("div", {
      className: "table-footer muted",
      text: `${count} invoice${count === 1 ? "" : "s"}`,
    })
  );
}
