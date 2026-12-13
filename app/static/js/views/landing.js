import { el, clear } from "../ui/dom.js";
import { icons } from "../ui/icons.js";
import { api, setApiKey } from "../api.js";
import { toast } from "../ui/toast.js";
import { renderLeadCard } from "./leadForm.js";
import { getState, setState } from "../state.js";

const REPO = "https://github.com/aryanntripathii/invoiceguard";
const ARCH = `${REPO}/blob/main/ARCHITECTURE.md`;
const GITHUB_USER = "https://github.com/aryanntripathii";
const X_URL = "https://x.com/aryanntripathii";
const LINKEDIN_URL = "https://www.linkedin.com/in/aryanntripathii";

const CATCHES = [
  {
    title: "Wrong totals",
    before: "Total ₹99,999",
    after: "Subtotal + tax = ₹15,576",
    note: "MATH_TOTAL blocks pay until you override with a note.",
  },
  {
    title: "GST / GSTIN errors",
    before: "GSTIN 29AAAAA0000A1Z5",
    after: "Checksum fails",
    note: "Checksum + format checked in code — not by the LLM.",
  },
  {
    title: "Duplicates",
    before: "Same vendor · number · amount",
    after: "Linked to the original",
    note: "Exact byte match is free; near-dupes surface as DUPLICATE.",
  },
  {
    title: "Date problems",
    before: "Invoice date in the future",
    after: "DATE_FUTURE",
    note: "Future and too-old dates land in needs review.",
  },
  {
    title: "Missing fields",
    before: "No GSTIN on the page",
    after: "GSTIN_MISSING",
    note: "Required fields empty → review, not silent pass.",
  },
  {
    title: "Line-item math",
    before: "Qty × price ≠ amount",
    after: "MATH_LINE_ITEM",
    note: "Each line checked; roll-up vs subtotal too.",
  },
];

export function renderLanding(root, { onSignedIn }) {
  clear(root);

  const startSandbox = async () => {
    try {
      const data = await api("/v1/demo/sessions", { method: "POST" });
      setApiKey(data.api_key);
      toast("Sandbox ready — expires in 24 hours");
      onSignedIn({ onboarding: true });
    } catch (err) {
      toast(err.message, { requestId: err.request_id });
    }
  };

  const keyBox = el("div", { className: "key-reveal", id: "have-key" }, [
    el("input", {
      className: "input",
      type: "password",
      id: "api-key-input",
      placeholder: "ig_live_… or ig_demo_…",
      autocomplete: "off",
      "aria-label": "API key",
    }),
    el("button", {
      type: "button",
      className: "btn btn-ghost",
      text: "Use key",
      onClick: async () => {
        const value = root.querySelector("#api-key-input").value.trim();
        if (!value) return;
        setApiKey(value);
        try {
          await api("/v1/me");
          onSignedIn({ onboarding: false });
        } catch (err) {
          setApiKey("");
          toast(err.message, { requestId: err.request_id });
        }
      },
    }),
  ]);

  const nav = el("nav", { className: "landing-nav", "aria-label": "Primary" }, [
    el("a", { className: "landing-wordmark", href: "#top", text: "InvoiceGuard" }),
    el("div", { className: "landing-nav-links" }, [
      el("a", { href: "#how", text: "How it works" }),
      el("a", { href: "#security", text: "Security" }),
      el("a", { href: REPO, target: "_blank", rel: "noopener noreferrer", text: "GitHub" }),
      el("button", {
        type: "button",
        className: "btn btn-ghost btn-sm theme-toggle",
        "aria-label": "Toggle theme",
        onClick: toggleTheme,
      }, [getState().theme === "dark" ? icons.sun() : icons.moon()]),
      el("button", {
        type: "button",
        className: "btn btn-primary btn-sm",
        text: "Try sandbox",
        onClick: startSandbox,
      }),
    ]),
  ]);

  const heroCopy = el("div", { className: "landing-copy" }, [
    el("h1", { className: "headline", text: "Supplier invoices, checked before they're paid." }),
    el("p", {
      className: "sub",
      text: "LLM extracts the fields. Deterministic code validates math, GSTIN, dates and duplicates — you approve before anything hits the books.",
    }),
    el("div", { className: "landing-cta" }, [
      el("button", {
        type: "button",
        className: "btn btn-primary",
        text: "Try the sandbox (no signup)",
        onClick: startSandbox,
      }),
      el("a", {
        className: "btn btn-ghost",
        href: "#lead",
        text: "Talk to me",
      }),
    ]),
    el("p", { className: "have-key muted" }, [
      el("a", {
        href: "#have-key",
        text: "Have a key?",
        onClick: (e) => {
          e.preventDefault();
          keyBox.classList.toggle("show");
          if (keyBox.classList.contains("show")) {
            root.querySelector("#api-key-input")?.focus();
          }
        },
      }),
    ]),
    keyBox,
  ]);

  const visual = el("div", { className: "landing-visual" }, [
    el("div", { className: "landing-frame" }, [
      el("img", {
        src: "/static/img/review.png",
        alt: "InvoiceGuard review drawer showing a needs-review invoice with validation issues",
        width: "920",
        height: "640",
        decoding: "async",
      }),
    ]),
  ]);

  const hero = el("header", { className: "landing-hero", id: "top" }, [
    el("div", { className: "landing-grid" }, [heroCopy, visual]),
  ]);

  const proof = el("section", { className: "proof-strip", "aria-label": "Proof" }, [
    proofItem("79 tests"),
    proofItem("15/15 eval statuses"),
    proofItem("3/3 planted errors caught"),
    proofItem("tenant-isolated"),
    proofItem("audit trail"),
  ]);

  const how = el("section", { className: "landing-section", id: "how" }, [
    el("h2", { text: "How it works" }),
    el("p", {
      className: "section-lead muted",
      text: "Three steps. The model never decides whether an invoice is payable.",
    }),
    el("div", { className: "steps" }, [
      step(icons.extract(), "Extract", "PDF or image → structured fields"),
      step(icons.shield(), "Validate in code", "Math, GSTIN, dates, duplicates"),
      step(icons.user(), "You approve", "Override with a note, or reject"),
    ]),
  ]);

  const catches = el("section", { className: "landing-section", id: "catches" }, [
    el("h2", { text: "What it catches" }),
    el("p", {
      className: "section-lead muted",
      text: "Planted failures in the eval set — the same rules run on every upload.",
    }),
    el(
      "div",
      { className: "catch-grid" },
      CATCHES.map((c) =>
        el("article", { className: "catch-card" }, [
          el("h3", { text: c.title }),
          el("div", { className: "catch-example mono" }, [
            el("span", { className: "catch-before", text: c.before }),
            el("span", { className: "catch-arrow", "aria-hidden": "true", text: "→" }),
            el("span", { className: "catch-after", text: c.after }),
          ]),
          el("p", { className: "muted", text: c.note }),
        ])
      )
    ),
  ]);

  const security = el("section", { className: "landing-section", id: "security" }, [
    el("h2", { text: "Security & architecture" }),
    el("p", {
      className: "section-lead muted",
      text: "Built so a bug in the model can't invent an approval.",
    }),
    el("ul", { className: "security-list" }, [
      li("LLM extracts, code decides — status machine is pure Python"),
      li("Decimal / NUMERIC for money — no float totals"),
      li("Tenant API keys + Postgres RLS — cross-tenant is 404"),
      li("Append-only audit log on every transition"),
      li("Retention purge with deleted_at kept for the trail"),
    ]),
    el("p", { className: "arch-link" }, [
      el("a", {
        href: ARCH,
        target: "_blank",
        rel: "noopener noreferrer",
        text: "Read ARCHITECTURE.md on GitHub →",
      }),
    ]),
  ]);

  const leadHost = el("div", { className: "landing-lead" });
  const leadSection = el("section", { className: "landing-section", id: "lead" }, [
    leadHost,
  ]);

  const versionEl = el("span", { className: "footer-version", text: "v2.0.0" });
  const footer = el("footer", { className: "landing-footer" }, [
    el("div", { className: "footer-row" }, [
      el("span", { text: "Built by Aryan Kumar" }),
      el("span", { className: "footer-sep", "aria-hidden": "true", text: "·" }),
      el("a", { href: GITHUB_USER, target: "_blank", rel: "noopener noreferrer", text: "GitHub" }),
      el("a", { href: X_URL, target: "_blank", rel: "noopener noreferrer", text: "X" }),
      el("a", { href: LINKEDIN_URL, target: "_blank", rel: "noopener noreferrer", text: "LinkedIn" }),
      el("span", { className: "footer-sep", "aria-hidden": "true", text: "·" }),
      versionEl,
    ]),
    el("p", {
      className: "footer-privacy muted",
      text: "Sandbox data is ephemeral. Lead emails are used only to follow up about InvoiceGuard — ask anytime to delete.",
    }),
  ]);

  const page = el("div", { className: "landing" }, [
    nav,
    hero,
    proof,
    how,
    catches,
    security,
    leadSection,
    footer,
  ]);

  root.appendChild(page);
  renderLeadCard(leadHost, { sourcePage: "landing" });

  api("/health")
    .then((data) => {
      if (data?.version) versionEl.textContent = `v${data.version}`;
    })
    .catch(() => {});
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
  const btn = document.querySelector(".landing-nav .theme-toggle");
  if (btn) {
    clear(btn);
    btn.appendChild(next === "dark" ? icons.sun() : icons.moon());
  }
}

function proofItem(text) {
  return el("span", { className: "proof-item", text });
}

function step(icon, title, body) {
  const wrap = el("div", { className: "step" });
  wrap.append(icon, el("strong", { text: title }), el("span", { className: "muted", text: body }));
  return wrap;
}

function li(text) {
  return el("li", { text });
}
