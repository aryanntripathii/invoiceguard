/** Inline SVG strings — injected only as trusted static markup via DOMParser, never with API data. */

function svg(path, viewBox = "0 0 24 24") {
  const ns = "http://www.w3.org/2000/svg";
  const root = document.createElementNS(ns, "svg");
  root.setAttribute("viewBox", viewBox);
  root.setAttribute("aria-hidden", "true");
  root.setAttribute("width", "16");
  root.setAttribute("height", "16");
  root.setAttribute("fill", "none");
  root.setAttribute("stroke", "currentColor");
  root.setAttribute("stroke-width", "2");
  root.setAttribute("stroke-linecap", "round");
  root.setAttribute("stroke-linejoin", "round");
  const parser = new DOMParser();
  const doc = parser.parseFromString(`<svg xmlns="${ns}">${path}</svg>`, "image/svg+xml");
  [...doc.documentElement.childNodes].forEach((n) => root.appendChild(document.importNode(n, true)));
  return root;
}

export const icons = {
  check: () => svg('<path d="M20 6 9 17l-5-5"/>'),
  alert: () => svg('<path d="M12 9v4"/><path d="M12 17h.01"/><path d="m10.3 3.9-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.7-3.1l-8-14a2 2 0 0 0-3.4 0Z"/>'),
  x: () => svg('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>'),
  clock: () => svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  extract: () => svg('<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 15h6"/>'),
  shield: () => svg('<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/>'),
  user: () => svg('<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>'),
  moon: () => svg('<path d="M21 14.5A8.5 8.5 0 1 1 9.5 3 7 7 0 0 0 21 14.5z"/>'),
  sun: () => svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  upload: () => svg('<path d="M12 16V5"/><path d="m8 9 4-4 4 4"/><path d="M20 16v3a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-3"/>'),
  download: () => svg('<path d="M12 3v12"/><path d="m8 11 4 4 4-4"/><path d="M4 19h16"/>'),
  close: () => svg('<path d="M18 6 6 18"/><path d="m6 6 12 12"/>'),
  copy: () => svg('<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>'),
};

export function statusIcon(status) {
  if (status === "approved" || status === "validated") return icons.check();
  if (status === "needs_review") return icons.alert();
  if (status === "failed" || status === "rejected") return icons.x();
  return icons.clock();
}
