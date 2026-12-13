import { el, clear } from "../ui/dom.js";
import { icons } from "../ui/icons.js";
import { api } from "../api.js";
import { toast } from "../ui/toast.js";
import { getState } from "../state.js";
import { openDialog, closeDialog } from "../ui/dialog.js";
import { openLeadDialog } from "./leadForm.js";

const EXPORT_CTA_KEY = "ig_export_lead_cta";

export function renderExport(host) {
  clear(host);
  const stats = getState().stats;
  const approved = (stats.counts && stats.counts.approved) || 0;

  host.appendChild(
    el("div", { className: "card" }, [
      el("div", { className: "toolbar" }, [
        el("div", {}, [
          el("strong", { text: "Export to CSV" }),
          el("div", {
            className: "muted",
            text: `${approved} approved invoice${approved === 1 ? "" : "s"} ready · books-ready columns`,
          }),
        ]),
        el("button", {
          type: "button",
          className: "btn btn-primary",
          text: "Export…",
          onClick: () => openExportDialog(),
        }),
      ]),
    ])
  );
}

function openExportDialog() {
  const stats = getState().stats;
  const counts = stats.counts || {};
  const select = el("select", { className: "select", "aria-label": "Export status" }, [
    opt("approved", `Approved (${counts.approved || 0})`, true),
    opt("validated", `Validated (${counts.validated || 0})`),
    opt("needs_review", `Needs review (${counts.needs_review || 0})`),
    opt("", `All (${stats.total || 0})`),
  ]);

  openDialog({
    title: "Export CSV",
    body: el("div", { className: "field-grid" }, [
      el("p", { className: "muted", text: "Downloads a books-ready CSV for the selected status." }),
      el("label", { className: "muted", text: "Status" }),
      select,
    ]),
    actions: [
      el("button", { type: "button", className: "btn btn-ghost", text: "Cancel", onClick: () => closeDialog() }),
      el("button", {
        type: "button",
        className: "btn btn-primary",
        onClick: async () => {
          closeDialog();
          await downloadExport(select.value);
        },
      }, [icons.download(), el("span", { text: "Download" })]),
    ],
  });
}

function opt(value, label, selected = false) {
  const o = el("option", { value, text: label });
  if (selected) o.selected = true;
  return o;
}

async function downloadExport(status) {
  try {
    const qs = status ? `?status=${encodeURIComponent(status)}` : "";
    const res = await api(`/v1/invoices/export.csv${qs}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `invoiceguard-export-${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast("CSV downloaded");
    maybeExportLeadCta();
  } catch (err) {
    toast(err.message || "Export failed", { requestId: err.request_id });
  }
}

function maybeExportLeadCta() {
  const me = getState().me;
  if (!me?.is_demo) return;
  try {
    if (sessionStorage.getItem(EXPORT_CTA_KEY)) return;
    sessionStorage.setItem(EXPORT_CTA_KEY, "1");
  } catch {
    return;
  }
  toast("Like this for your firm?", {
    timeout: 8000,
    actionLabel: "Use this for your firm →",
    onAction: () => openLeadDialog({ sourcePage: "export" }),
  });
}
