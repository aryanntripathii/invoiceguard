import { clear } from "./ui/dom.js";
import { getApiKey, api, clearApiKey } from "./api.js";
import { getState, setState, subscribe } from "./state.js";
import { renderLanding } from "./views/landing.js?v=3";
import { renderShell } from "./views/shell.js?v=3";
import { openReview, approveSelected, rejectSelected } from "./views/review.js?v=3";
import { bindKeyboard } from "./ui/keyboard.js?v=3";
import { toast } from "./ui/toast.js";
import { closeDrawer } from "./ui/drawer.js";

const root = document.getElementById("app");
const offline = document.getElementById("offline-banner");

let shellCtl = null;
let pollTimer = null;
let appReady = false;
let lastQuery = "";

initTheme();
window.addEventListener("ig:unauthorized", () => {
  toast("Session expired — sign in again");
  showLanding();
});
window.addEventListener("online", () => offline?.classList.remove("show"));
window.addEventListener("offline", () => offline?.classList.add("show"));

bindKeyboard({
  onMove: (dir) => moveSelection(dir),
  onOpen: () => {
    const id = getState().selectedId || getState().invoices[0]?.id;
    if (id) openReview(id);
  },
  onApprove: () => approveSelected(),
  onReject: () => rejectSelected(),
});

subscribe((s) => {
  if (shellCtl) shellCtl.rerender();
  schedulePoll();
  if (!appReady || !s.me) return;
  const key = `${s.filter}|${s.q}|${s.sort}|${s.order}|${s.refreshToken || 0}`;
  if (key === lastQuery) return;
  lastQuery = key;
  loadData();
});

bootstrap();

async function bootstrap() {
  if (!getApiKey()) {
    showLanding();
    return;
  }
  try {
    await enterApp({ onboarding: false });
  } catch {
    clearApiKey();
    showLanding();
  }
}

function showLanding() {
  appReady = false;
  lastQuery = "";
  stopPoll();
  closeDrawer();
  clear(root);
  shellCtl = null;
  setState({ me: null, invoices: [], selectedId: null, onboarding: false });
  renderLanding(root, {
    onSignedIn: ({ onboarding }) => enterApp({ onboarding }),
  });
}

async function enterApp({ onboarding }) {
  appReady = false;
  setState({ loading: true, onboarding: !!onboarding });
  const me = await api("/v1/me");
  setState({ me });
  clear(root);
  shellCtl = renderShell(root, {
    onSignOut: showLanding,
    refresh: () => {
      lastQuery = "";
      loadData();
    },
  });
  lastQuery = `${getState().filter}|${getState().q}|${getState().sort}|${getState().order}|${getState().refreshToken || 0}`;
  appReady = true;
  await loadData();
}

async function loadData() {
  setState({ loading: true });
  try {
    const { filter, q, sort, order } = getState();
    const params = new URLSearchParams();
    if (filter && filter !== "failed") params.set("status", filter);
    if (q) params.set("q", q);
    params.set("sort", sort || "created_at");
    params.set("order", order || "desc");
    params.set("limit", "100");

    const [list, stats] = await Promise.all([
      api(`/v1/invoices?${params}`),
      api("/v1/invoices/stats"),
    ]);

    let invoices = list.invoices || [];
    let count = list.count || 0;
    if (filter === "failed") {
      invoices = invoices.filter((i) => i.status === "failed" || i.status === "rejected");
      count = invoices.length;
    }

    const me = getState().me;
    if (me) {
      setState({ me: { ...me, invoice_count: stats.total ?? me.invoice_count } });
    }

    setState({
      invoices,
      count,
      stats,
      loading: false,
      error: null,
    });
  } catch (err) {
    setState({
      loading: false,
      error: err.message || "Failed to load invoices",
    });
    if (err.status === 401) return;
    toast(err.message || "Failed to load", { requestId: err.request_id });
  }
}

function schedulePoll() {
  stopPoll();
  const pending = getState().invoices.some((i) => i.status === "queued" || i.status === "extracting");
  if (!pending) return;
  pollTimer = setInterval(() => loadData(), 2000);
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function moveSelection(dir) {
  const { invoices, selectedId } = getState();
  if (!invoices.length) return;
  let idx = invoices.findIndex((i) => i.id === selectedId);
  if (idx < 0) idx = dir > 0 ? -1 : 0;
  idx = Math.max(0, Math.min(invoices.length - 1, idx + dir));
  setState({ selectedId: invoices[idx].id });
  const row = document.querySelector(`tr[data-id="${invoices[idx].id}"]`);
  row?.scrollIntoView({ block: "nearest" });
}

function initTheme() {
  let theme = "light";
  try {
    theme = localStorage.getItem("ig_theme") || "";
  } catch {
    theme = "";
  }
  if (!theme) {
    theme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  setState({ theme });
  document.documentElement.setAttribute("data-theme", theme);
}
