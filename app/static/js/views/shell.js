import { el, clear } from "../ui/dom.js";
import { icons } from "../ui/icons.js";
import { clearApiKey, api } from "../api.js";
import { getState, setState } from "../state.js";
import { renderStats } from "./stats.js";
import { renderTable } from "./table.js?v=3";
import { renderUpload, wireDropTarget } from "./upload.js";
import { renderExport } from "./export.js";
import { openReview } from "./review.js?v=3";
import { toast } from "../ui/toast.js";
import { openLeadDialog } from "./leadForm.js";

let countdownTimer = null;
let uploadCtl = null;

export function renderShell(root, { onSignOut, refresh }) {
  clear(root);
  const me = getState().me || {};

  const top = el("header", { className: "shell-top" }, [
    el("div", { className: "row row-align shell-brand-row" }, [
      el("div", { className: "logo", text: "InvoiceGuard" }),
      el("div", { className: "shell-meta" }, [
        el("span", { text: me.tenant_name || "Workspace" }),
        me.is_demo
          ? el("span", { className: "chip", id: "expiry-chip", text: "Sandbox" })
          : null,
        el("span", {
          className: "mono",
          id: "usage-chip",
          text: `${me.invoice_count ?? 0}/${me.max_invoices ?? "∞"}`,
        }),
      ]),
    ]),
    el("div", { className: "shell-meta" }, [
      me.is_demo
        ? el("button", {
            type: "button",
            className: "btn btn-ghost btn-sm",
            text: "Use this for your firm →",
            onClick: () => openLeadDialog({ sourcePage: "app" }),
          })
        : null,
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        "aria-label": "Toggle theme",
        onClick: toggleTheme,
      }, [getState().theme === "dark" ? icons.sun() : icons.moon()]),
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm",
        text: "Sign out",
        onClick: () => {
          clearApiKey();
          onSignOut();
        },
      }),
    ]),
  ]);

  const main = el("main", { className: "shell-main" });
  const onboardingHost = el("div", { id: "onboarding-host" });
  const uploadHost = el("div", { id: "upload-host" });
  const statsHost = el("div", { id: "stats-host" });

  const invoicesCard = el("div", { className: "table-wrap card", id: "invoices-card" });
  const toolbar = el("div", { className: "table-toolbar" }, [
    el("input", {
      className: "input search",
      type: "search",
      placeholder: "Search vendor or invoice #",
      value: getState().q || "",
      "aria-label": "Search invoices",
      onInput: debounce((e) => setState({ q: e.target.value }), 250),
    }),
    el("select", {
      className: "select sort-select",
      "aria-label": "Sort",
      onChange: (e) => {
        const [sort, order] = e.target.value.split(":");
        setState({ sort, order });
      },
    }, [
      option("created_at:desc", "Newest", true),
      option("invoice_date:desc", "Date ↓", false),
      option("invoice_date:asc", "Date ↑", false),
      option("total:desc", "Amount ↓", false),
      option("total:asc", "Amount ↑", false),
    ]),
  ]);
  const tableBodyHost = el("div", { id: "table-body-host" });
  invoicesCard.append(toolbar, tableBodyHost);

  const exportHost = el("div", { id: "export-host" });

  main.append(onboardingHost, uploadHost, statsHost, invoicesCard, exportHost);
  root.append(top, main);

  uploadCtl = renderUpload(uploadHost, { onDone: () => refresh() });
  wireDropTarget(invoicesCard, (files) => uploadCtl?.handleDrop(files));

  paintOnboarding(onboardingHost, refresh);
  renderStats(statsHost);
  renderTable(tableBodyHost, { onOpen: openReview });
  renderExport(exportHost);
  startCountdown();

  return {
    rerender() {
      paintOnboarding(onboardingHost, refresh);
      renderStats(statsHost);
      renderTable(tableBodyHost, { onOpen: openReview });
      renderExport(exportHost);
      const usage = document.getElementById("usage-chip");
      const meNow = getState().me || {};
      if (usage) usage.textContent = `${meNow.invoice_count ?? 0}/${meNow.max_invoices ?? "∞"}`;
    },
  };
}

function paintOnboarding(host, refresh) {
  clear(host);
  if (!getState().onboarding || !(getState().me && getState().me.is_demo)) return;
  host.appendChild(
    el("div", { className: "card onboarding" }, [
      el("div", {}, [
        el("strong", { text: "Your sandbox expires in 24h." }),
        el("div", {
          className: "muted",
          text: "Load 4 sample invoices to see the checks in action (wrong total, bad GSTIN, duplicate).",
        }),
      ]),
      el("button", {
        type: "button",
        className: "btn btn-primary",
        text: "Load sample invoices",
        onClick: async () => {
          try {
            const data = await api("/v1/demo/samples", { method: "POST", body: {} });
            toast(`Loaded ${data.count || (data.invoices || []).length} samples`);
            setState({ onboarding: false });
            refresh();
          } catch (err) {
            toast(err.message, { requestId: err.request_id });
          }
        },
      }),
    ])
  );
}

function startCountdown() {
  if (countdownTimer) clearInterval(countdownTimer);
  const tick = () => {
    const chip = document.getElementById("expiry-chip");
    const me = getState().me;
    if (!chip || !me?.expires_at) return;
    const ms = new Date(me.expires_at).getTime() - Date.now();
    if (ms <= 0) {
      chip.textContent = "Expired";
      return;
    }
    const h = Math.floor(ms / 3600000);
    const m = Math.floor((ms % 3600000) / 60000);
    chip.textContent = `Sandbox ${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
  };
  tick();
  countdownTimer = setInterval(tick, 30000);
}

function toggleTheme() {
  const next = getState().theme === "dark" ? "light" : "dark";
  setState({ theme: next });
  document.documentElement.setAttribute("data-theme", next);
  try {
    localStorage.setItem("ig_theme", next);
  } catch {
    /* ignore */
  }
}

function option(value, label, selected) {
  const o = el("option", { value, text: label });
  if (selected) o.selected = true;
  return o;
}

function debounce(fn, ms) {
  let t;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), ms);
  };
}
