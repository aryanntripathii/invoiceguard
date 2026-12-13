/** Create an element; text goes through textContent only. */
export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue;
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key === "html") throw new Error("Use textContent / escapeHtml — html attr forbidden");
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === "dataset") Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const child of [].concat(children)) {
    if (child == null || child === false) continue;
    if (typeof child === "string" || typeof child === "number") {
      node.appendChild(document.createTextNode(String(child)));
    } else {
      node.appendChild(child);
    }
  }
  return node;
}

export function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

export function escapeHtml(str) {
  return String(str)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function money(value, currency = "INR") {
  if (value === null || value === undefined || value === "") return "—";
  // Prefer string decimals from the API to avoid float artifacts.
  const raw = typeof value === "number" ? value.toFixed(2) : String(value).trim();
  const n = Number(raw);
  if (Number.isNaN(n)) return String(value);
  const code = (currency || "INR").toUpperCase();
  const locale = code === "INR" ? "en-IN" : "en-US";
  try {
    return new Intl.NumberFormat(locale, {
      style: "currency",
      currency: code,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(n);
  } catch {
    const grouped =
      code === "INR"
        ? n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
        : n.toFixed(2);
    return `${code} ${grouped}`;
  }
}

/** Invoice dates as DD MMM YYYY (e.g. 10 Oct 2024). */
export function formatDate(value) {
  if (value == null || value === "") return "—";
  const s = String(value).trim();
  // Date-only YYYY-MM-DD — parse as UTC noon to avoid TZ day shifts.
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  let d;
  if (m) {
    d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12));
  } else {
    d = new Date(s);
  }
  if (Number.isNaN(d.getTime())) return s;
  const day = String(d.getUTCDate()).padStart(2, "0");
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const mon = months[d.getUTCMonth()];
  const year = d.getUTCFullYear();
  return `${day} ${mon} ${year}`;
}

export function relativeTime(iso) {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return String(iso);
  const sec = Math.round((Date.now() - then) / 1000);
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

/** Truncating text node with full value in title tooltip. */
export function truncText(text, className = "truncate") {
  const value = text == null || text === "" ? "—" : String(text);
  return el("span", { className, text: value, title: value === "—" ? undefined : value });
}
