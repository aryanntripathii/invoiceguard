import { el, clear, money, relativeTime, formatDate, truncText } from "../ui/dom.js?v=3";
import { statusIcon, icons } from "../ui/icons.js";
import { statusLabel } from "../ui/status.js?v=3";
import { api } from "../api.js";
import { toast } from "../ui/toast.js";
import { confirmDialog, promptDialog } from "../ui/dialog.js?v=3";
import { openDrawer, closeDrawer, getDrawerEl } from "../ui/drawer.js";
import { getState, setState } from "../state.js";

const ISSUE_EXPLAIN = {
  MATH_TOTAL: "Subtotal + tax doesn't equal the total",
  MATH_LINE_ITEMS: "Line items don't add up to the subtotal",
  MATH_LINE_ITEM: "A line item's qty × price doesn't match its amount",
  GSTIN_INVALID: "GSTIN failed the checksum — possibly mistyped or fake",
  GSTIN_MISSING: "No GSTIN/VAT number was found on the invoice",
  DUPLICATE: "Same vendor, number and amount already exist",
  DATE_FUTURE: "Invoice date is in the future",
  DATE_TOO_OLD: "Invoice date is older than the allowed window",
  DATE_MISSING: "Invoice date is missing",
  NEGATIVE_AMOUNT: "An amount field is negative",
};

const ISSUE_FIELD = {
  MATH_TOTAL: "total",
  MATH_LINE_ITEMS: "subtotal",
  MATH_LINE_ITEM: "total",
  GSTIN_INVALID: "gstin",
  GSTIN_MISSING: "gstin",
  DUPLICATE: "invoice_number",
  DATE_FUTURE: "invoice_date",
  DATE_TOO_OLD: "invoice_date",
  DATE_MISSING: "invoice_date",
  NEGATIVE_AMOUNT: "total",
};

const FIELD_LABELS = {
  total: "Total",
  subtotal: "Subtotal",
  gstin: "GSTIN / VAT",
  invoice_number: "Invoice number",
  invoice_date: "Invoice date",
};

let objectUrl = null;

export async function openReview(id) {
  setState({ selectedId: id });
  const shell = el("div", { className: "drawer-inner" });
  shell.appendChild(
    el("div", { className: "drawer-pad" }, [
      el("div", { className: "skeleton" }),
      el("div", { className: "skeleton" }),
      el("div", { className: "skeleton" }),
    ])
  );
  openDrawer(shell, {
    onClose: () => {
      revokePreview();
      setState({ selectedId: null });
    },
  });

  try {
    const [inv, audit] = await Promise.all([
      api(`/v1/invoices/${id}`),
      api(`/v1/invoices/${id}/audit`).catch(() => ({ events: [] })),
    ]);
    api("/v1/events", { method: "POST", body: { name: "review_opened", props: {} } }).catch(() => {});
    clear(shell);
    await paintReview(shell, inv, audit.events || []);
  } catch (err) {
    clear(shell);
    shell.appendChild(
      el("div", { className: "drawer-pad empty" }, [
        el("p", { text: err.message || "Failed to load" }),
        el("button", {
          type: "button",
          className: "btn btn-ghost",
          text: "Close",
          onClick: () => closeDrawer(),
        }),
      ])
    );
    toast(err.message, { requestId: err.request_id });
  }
}

async function paintReview(shell, inv, events) {
  const canAct = inv.status === "validated" || inv.status === "needs_review";
  const isFailed = inv.status === "failed";
  const issueCodes = new Set((inv.issues || []).map((i) => i.code));
  const dupIssue = (inv.issues || []).find((i) => i.code === "DUPLICATE");

  const pill = el("span", { className: `pill pill-${inv.status}` });
  pill.append(statusIcon(inv.status), document.createTextNode(` ${statusLabel(inv.status)}`));

  const vendorTitle = truncText(inv.vendor_name || "Unknown vendor", "display truncate");
  const numberLine = truncText(inv.invoice_number || "—", "muted mono truncate");
  const header = el("div", { className: "toolbar drawer-header" }, [
    el("div", { className: "drawer-header-text" }, [
      el("div", { className: "row row-gap row-align row-wrap" }, [vendorTitle, pill]),
      numberLine,
      el("div", {
        className: "muted",
        text: `Uploaded ${relativeTime(inv.created_at) || "—"}`,
        title: inv.created_at || undefined,
      }),
    ]),
    el("button", {
      type: "button",
      className: "btn btn-ghost",
      "aria-label": "Close",
      onClick: () => closeDrawer(),
    }, [icons.close()]),
  ]);

  const previewPane = el("div", { className: "drawer-preview" }, [
    el("div", { className: "skeleton preview-skel" }),
  ]);
  loadPreview(previewPane, inv);

  const detail = el("div", { className: "drawer-detail" });

  if ((inv.issues || []).length) {
    const issuesWrap = el("div", {}, [el("div", { className: "section-title", text: "Issues" })]);
    for (const issue of inv.issues) {
      const fieldKey = ISSUE_FIELD[issue.code];
      const fieldName = FIELD_LABELS[fieldKey] || fieldKey || "Invoice";
      const explain = ISSUE_EXPLAIN[issue.code] || issue.message;
      issuesWrap.appendChild(
        el("button", {
          type: "button",
          className: "issue-card issue-stack",
          onClick: () => highlightField(fieldKey),
        }, [
          el("div", { className: "row row-gap row-align" }, [
            statusIcon(issue.severity === "warning" ? "needs_review" : "failed"),
            el("span", { className: "code", text: issue.code }),
            el("span", { className: "muted issue-field", text: fieldName }),
          ]),
          el("div", { text: explain }),
        ])
      );
    }
    if (dupIssue) {
      issuesWrap.appendChild(duplicateLinkRow(inv, dupIssue));
    }
    detail.appendChild(issuesWrap);
  }

  const gstinField = field("gstin", "GSTIN / VAT", inv.gstin_or_vat, true);
  if (issueCodes.has("GSTIN_INVALID") || issueCodes.has("GSTIN_MISSING")) {
    gstinField.classList.add("field-highlight");
  }

  detail.appendChild(section("Vendor", [
    field("name", "Name", inv.vendor_name),
    field("address", "Address", inv.vendor_address),
    gstinField,
  ]));

  const numberField = field("invoice_number", "Number", inv.invoice_number, true);
  if (issueCodes.has("DUPLICATE")) numberField.classList.add("field-highlight");

  detail.appendChild(section("Invoice", [
    numberField,
    field("invoice_date", "Date", formatDate(inv.invoice_date)),
    field("due_date", "Due", formatDate(inv.due_date)),
    field("currency", "Currency", inv.currency),
  ]));

  const totalField = field("total", "Total", money(inv.total, inv.currency), false, { amount: true });
  if (issueCodes.has("MATH_TOTAL") || issueCodes.has("NEGATIVE_AMOUNT")) {
    totalField.classList.add("field-highlight");
  }
  const amounts = section("Amounts", [
    field("subtotal", "Subtotal", money(inv.subtotal, inv.currency), false, { amount: true }),
    field("tax", "Tax", money(inv.tax_amount, inv.currency), false, { amount: true }),
    totalField,
  ]);
  amounts.appendChild(totalCheck(inv));
  amounts.appendChild(lineItemsCheck(inv));
  detail.appendChild(amounts);

  if ((inv.line_items || []).length) {
    const table = el("table", { className: "data line-items-table" });
    table.appendChild(
      el("thead", {}, [
        el("tr", {}, [
          el("th", { text: "Description" }),
          el("th", { className: "num", text: "Qty" }),
          el("th", { className: "num", text: "Unit" }),
          el("th", { className: "num", text: "Amount" }),
        ]),
      ])
    );
    const tbody = el("tbody");
    for (const li of inv.line_items) {
      tbody.appendChild(
        el("tr", {}, [
          el("td", {}, [truncText(li.description || "—", "truncate")]),
          el("td", { className: "num", text: String(li.quantity ?? "") }),
          el("td", { className: "num", text: money(li.unit_price, inv.currency) }),
          el("td", { className: "num", text: money(li.amount, inv.currency) }),
        ])
      );
    }
    table.appendChild(tbody);
    const scroll = el("div", { className: "table-scroll" }, [table]);
    detail.appendChild(
      el("div", {}, [el("div", { className: "section-title", text: "Line items" }), scroll])
    );
  }

  detail.appendChild(
    el("details", {}, [
      el("summary", { className: "section-title meta-summary", text: "Extraction details" }),
      el("div", { className: "field-grid meta-body" }, [
        field(null, "Provider", inv.llm_provider),
        field(null, "Model", inv.llm_model),
        field(null, "Prompt", inv.prompt_version),
        field(null, "Latency", inv.llm_latency_ms != null ? `${inv.llm_latency_ms} ms` : "—"),
        field(null, "Attempts", String(inv.attempts ?? 0)),
        shaField(inv.sha256),
      ]),
    ])
  );

  const timeline = el("ol", { className: "timeline" });
  for (const ev of events) {
    timeline.appendChild(
      el("li", { title: ev.request_id || "" }, [
        el("div", { text: humanAction(ev.action) }),
        el("div", {
          className: "muted",
          text: `${ev.actor || "system"} · ${relativeTime(ev.created_at)}`,
        }),
      ])
    );
  }
  if (!events.length) {
    timeline.appendChild(el("li", { className: "muted", text: "No events yet" }));
  }
  detail.appendChild(el("div", {}, [el("div", { className: "section-title", text: "Audit trail" }), timeline]));

  const split = el("div", { className: "drawer-split" }, [previewPane, detail]);
  const footer = el("div", { className: "drawer-footer" });
  const actionBtns = [];

  function setSaving(on) {
    for (const b of actionBtns) b.disabled = on;
  }

  if (canAct) {
    const approveBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      text: "Approve",
      onClick: () => doApprove(inv, setSaving),
    });
    const rejectBtn = el("button", {
      type: "button",
      className: "btn btn-danger",
      text: "Reject",
      onClick: () => doReject(inv, setSaving),
    });
    actionBtns.push(approveBtn, rejectBtn);
    footer.append(approveBtn, rejectBtn);
  }
  if (isFailed) {
    const retryBtn = el("button", {
      type: "button",
      className: "btn btn-primary",
      text: "Retry",
      onClick: async () => {
        setSaving(true);
        try {
          await api(`/v1/invoices/${inv.id}/retry`, { method: "POST", body: {} });
          toast("Queued for retry");
          closeDrawer();
          setState({ refreshToken: Date.now() });
        } catch (err) {
          handleActionError(err, inv.id);
          setSaving(false);
        }
      },
    });
    actionBtns.push(retryBtn);
    footer.appendChild(retryBtn);
  }
  const deleteBtn = el("button", {
    type: "button",
    className: "btn btn-ghost",
    text: "Delete",
    onClick: async () => {
      const ok = await confirmDialog({
        title: "Delete invoice",
        message: "The file is purged and can't be undone.",
        confirmLabel: "Delete",
        danger: true,
      });
      if (!ok) return;
      setSaving(true);
      try {
        await api(`/v1/invoices/${inv.id}`, { method: "DELETE" });
        toast("Deleted");
        closeDrawer();
        setState({ refreshToken: Date.now() });
      } catch (err) {
        handleActionError(err, inv.id);
        setSaving(false);
      }
    },
  });
  actionBtns.push(deleteBtn);
  footer.appendChild(deleteBtn);

  shell.append(header, split, footer);
}

function duplicateLinkRow(inv, dupIssue) {
  const num = parseDuplicateNumber(dupIssue.message) || inv.invoice_number || "original";
  const row = el("div", { className: "duplicate-link muted" });
  row.append(
    document.createTextNode(`Duplicate of ${num} · `),
    el("button", {
      type: "button",
      className: "btn-link",
      text: "open",
      onClick: async (e) => {
        e.preventDefault();
        e.stopPropagation();
        const originalId = await resolveDuplicateId(inv, num);
        if (!originalId) {
          toast("Could not find the original invoice");
          return;
        }
        openReview(originalId);
      },
    })
  );
  return row;
}

function parseDuplicateNumber(message) {
  if (!message) return null;
  const m = String(message).match(/invoice\s+([A-Za-z0-9._/-]+)/i);
  return m ? m[1] : null;
}

async function resolveDuplicateId(inv, number) {
  try {
    const data = await api(`/v1/invoices?q=${encodeURIComponent(number)}&limit=20`);
    const match = (data.invoices || []).find(
      (row) =>
        row.id !== inv.id &&
        String(row.invoice_number || "").toLowerCase() === String(number).toLowerCase()
    );
    return match?.id || null;
  } catch {
    return null;
  }
}

async function doApprove(inv, setSaving = () => {}) {
  let note = null;
  if (inv.status === "needs_review") {
    note = await promptDialog({
      title: "Approve with note",
      message: "Needs review invoices require an override note.",
      confirmLabel: "Approve",
    });
    if (!note) return;
  }
  setSaving(true);
  try {
    await api(`/v1/invoices/${inv.id}/approve`, { method: "POST", body: { note } });
    toast("Approved");
    closeDrawer();
    setState({ refreshToken: Date.now() });
  } catch (err) {
    handleActionError(err, inv.id);
    setSaving(false);
  }
}

async function doReject(inv, setSaving = () => {}) {
  const reason = await promptDialog({
    title: "Reject invoice",
    message: "Reason for rejection (required).",
    confirmLabel: "Reject",
    danger: true,
  });
  if (!reason) return;
  setSaving(true);
  try {
    await api(`/v1/invoices/${inv.id}/reject`, { method: "POST", body: { reason } });
    toast("Rejected");
    closeDrawer();
    setState({ refreshToken: Date.now() });
  } catch (err) {
    handleActionError(err, inv.id);
    setSaving(false);
  }
}

function handleActionError(err, id) {
  if (err.status === 409) {
    toast("This invoice was changed by someone else — reloading");
    openReview(id);
    return;
  }
  toast(err.message, { requestId: err.request_id });
}

async function loadPreview(pane, inv) {
  try {
    const res = await api(`/v1/invoices/${inv.id}/file?inline=1`);
    const blob = await res.blob();
    revokePreview();
    objectUrl = URL.createObjectURL(blob);
    clear(pane);
    const mime = inv.mime_type || blob.type || "";
    if (mime.startsWith("image/")) {
      pane.appendChild(el("img", { src: objectUrl, alt: inv.filename || "Invoice" }));
    } else {
      pane.appendChild(el("iframe", { src: objectUrl, title: inv.filename || "Invoice preview" }));
    }
  } catch (err) {
    clear(pane);
    pane.appendChild(
      el("div", {
        className: "empty muted",
        text: err.message || "File unavailable (purged or missing)",
      })
    );
  }
}

function revokePreview() {
  if (objectUrl) {
    URL.revokeObjectURL(objectUrl);
    objectUrl = null;
  }
}

function section(title, fields) {
  return el("div", {}, [
    el("div", { className: "section-title", text: title }),
    el("div", { className: "field-grid" }, fields),
  ]);
}

function field(id, label, value, mono = false, { amount = false } = {}) {
  const text = value == null || value === "" ? "—" : String(value);
  return el("div", { className: "field", dataset: id ? { field: id } : undefined }, [
    el("div", { className: "label", text: label }),
    el("div", {
      className: `value${mono ? " mono" : ""}${amount ? " num" : ""}`,
      text,
      title: text !== "—" && text.length > 40 ? text : undefined,
    }),
  ]);
}

function shaField(sha) {
  if (!sha) return field(null, "SHA-256", "—", true);
  const short = `${sha.slice(0, 12)}…`;
  return el("div", { className: "field" }, [
    el("div", { className: "label", text: "SHA-256" }),
    el("div", { className: "row row-gap row-align" }, [
      el("span", { className: "mono", text: short, title: sha }),
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        "aria-label": "Copy SHA-256",
        onClick: async () => {
          try {
            await navigator.clipboard.writeText(sha);
            toast("SHA copied");
          } catch {
            /* ignore */
          }
        },
      }, [icons.copy()]),
    ]),
  ]);
}

function totalCheck(inv) {
  if (inv.subtotal == null && inv.tax_amount == null && inv.total == null) return el("div");
  const sub = Number(inv.subtotal || 0);
  const tax = Number(inv.tax_amount || 0);
  const total = Number(inv.total || 0);
  const sum = sub + tax;
  const diff = Math.abs(sum - total);
  const ok = diff < 0.05;
  const curr = inv.currency || "INR";
  return el("div", {
    className: `amount-check ${ok ? "ok" : "bad"}`,
    text: ok
      ? `Subtotal + tax = ${money(sum, curr)} ✓ matches total`
      : `Subtotal + tax = ${money(sum, curr)} ✗ differs from total by ${money(diff, curr)}`,
  });
}

function lineItemsCheck(inv) {
  const items = inv.line_items || [];
  if (!items.length) return el("div");
  const sum = items.reduce((acc, li) => acc + Number(li.amount || 0), 0);
  const sub = Number(inv.subtotal || 0);
  const diff = Math.abs(sum - sub);
  const ok = diff < 0.05;
  const curr = inv.currency || "INR";
  return el("div", {
    className: `amount-check ${ok ? "ok" : "bad"}`,
    text: ok
      ? `Line items ${money(sum, curr)} ✓ matches subtotal`
      : `Line items ${money(sum, curr)} ✗ off by ${money(diff, curr)}`,
  });
}

function highlightField(key) {
  if (!key) return;
  const node = getDrawerEl().querySelector(`[data-field="${key}"]`);
  if (!node) return;
  node.classList.add("field-highlight");
  node.scrollIntoView({ behavior: "smooth", block: "center" });
}

function humanAction(action) {
  const map = {
    "invoice.created": "Created",
    "invoice.queued": "Queued",
    "invoice.extracted": "Extracted",
    "invoice.validated": "Validated",
    "invoice.needs_review": "Needs review",
    "invoice.approved": "Approved",
    "invoice.rejected": "Rejected",
    "invoice.failed": "Failed",
    "invoice.deleted": "Deleted",
    "invoice.exported": "Exported",
    "invoice.retried": "Retried",
  };
  return map[action] || action || "Event";
}

export async function approveSelected() {
  const id = getState().selectedId;
  if (!id) return;
  try {
    const inv = await api(`/v1/invoices/${id}`);
    await doApprove(inv);
  } catch (err) {
    toast(err.message, { requestId: err.request_id });
  }
}

export async function rejectSelected() {
  const id = getState().selectedId;
  if (!id) return;
  try {
    const inv = await api(`/v1/invoices/${id}`);
    await doReject(inv);
  } catch (err) {
    toast(err.message, { requestId: err.request_id });
  }
}
