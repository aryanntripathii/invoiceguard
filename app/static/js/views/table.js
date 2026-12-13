import { el, clear, money, formatDate, relativeTime, truncText } from "../ui/dom.js?v=3";
import { statusIcon } from "../ui/icons.js";
import { statusLabel } from "../ui/status.js?v=3";
import { getState, setState } from "../state.js";

/** Renders tabs + rows into the invoices card body (toolbar lives outside and stays focused). */
export function renderTable(host, { onOpen }) {
  const { invoices, loading, filter, stats, selectedId, count, error } = getState();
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

  if (error && !invoices.length) {
    host.appendChild(
      el("div", { className: "empty" }, [
        el("p", { text: error }),
        el("button", {
          type: "button",
          className: "btn btn-ghost",
          text: "Retry",
          onClick: () => setState({ refreshToken: Date.now(), error: null }),
        }),
      ])
    );
    return;
  }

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

  const wrap = el("div", { className: "table-wrap" });
  const table = el("table", { className: "data" });
  table.appendChild(
    el("thead", {}, [
      el("tr", {}, [
        el("th", { text: "Status" }),
        el("th", { text: "Vendor" }),
        el("th", { text: "Number" }),
        el("th", { text: "Date" }),
        el("th", { className: "num", text: "Total" }),
        el("th", { text: "Uploaded" }),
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
      el("td", { className: "cell-vendor" }, [
        truncText(inv.vendor_name || "—", "truncate"),
        el("div", { className: "muted truncate", text: inv.filename || "", title: inv.filename || undefined }),
      ]),
      el("td", { className: "mono" }, [truncText(inv.invoice_number || "—", "truncate mono")]),
      el("td", { text: formatDate(inv.invoice_date) }),
      el("td", { className: "num", text: money(inv.total, inv.currency) }),
      el("td", {
        className: "muted",
        text: relativeTime(inv.created_at) || "—",
        title: inv.created_at || undefined,
      }),
      el("td", {}, [
        issueCount
          ? el("span", { className: "chip chip-amber", text: `${issueCount} issue${issueCount === 1 ? "" : "s"}` })
          : el("span", { className: "muted", text: "—" }),
      ])
    );
    tbody.appendChild(tr);
  }
  table.appendChild(tbody);
  wrap.appendChild(table);
  host.appendChild(wrap);
  host.appendChild(
    el("div", {
      className: "table-footer muted",
      text: `${count} invoice${count === 1 ? "" : "s"}`,
    })
  );
}
