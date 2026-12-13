import { el, clear } from "../ui/dom.js";
import { icons } from "../ui/icons.js";
import { api, setApiKey } from "../api.js";
import { toast } from "../ui/toast.js";
import { renderLeadCard } from "./leadForm.js";

export function renderLanding(root, { onSignedIn }) {
  clear(root);
  const keyBox = el("div", { className: "key-reveal" }, [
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

  const copy = el("div", { className: "landing-copy" }, [
    el("h1", { className: "headline", text: "Supplier invoices, checked before they're paid." }),
    el("p", {
      className: "sub",
      text: "Gemini extracts the fields. Deterministic code validates math, GSTIN checksums, dates and duplicates. You approve — then export CSV to your books.",
    }),
    el("div", { className: "steps" }, [
      step(icons.extract(), "Extract", "PDF or image → structured fields"),
      step(icons.shield(), "Validate in code", "Math, GSTIN, dates, duplicates"),
      step(icons.user(), "You approve", "Override with a note, or reject"),
    ]),
    el("div", { className: "trust" }, [
      chip("Tenant-isolated"),
      chip("Full audit trail"),
      chip("Duplicate & GSTIN checks"),
      chip("Eval: 15/15 statuses"),
    ]),
    el("div", { className: "landing-cta" }, [
      el("button", {
        type: "button",
        className: "btn btn-primary",
        text: "Try sandbox",
        onClick: async () => {
          try {
            const data = await api("/v1/demo/sessions", { method: "POST" });
            setApiKey(data.api_key);
            toast("Sandbox ready — expires in 24 hours");
            onSignedIn({ onboarding: true });
          } catch (err) {
            toast(err.message, { requestId: err.request_id });
          }
        },
      }),
      el("button", {
        type: "button",
        className: "btn btn-ghost",
        text: "I have an API key",
        onClick: () => keyBox.classList.toggle("show"),
      }),
    ]),
    keyBox,
  ]);

  const visual = el("div", { className: "landing-visual", "aria-hidden": "true" }, [
    el("div", { className: "landing-frame" }, [
      el("img", {
        src: "/static/img/review.png",
        alt: "",
        width: "920",
        height: "640",
        loading: "lazy",
      }),
    ]),
  ]);

  const leadHost = el("div", { className: "landing-lead" });
  const node = el("section", { className: "landing" }, [
    el("div", { className: "landing-wordmark", text: "InvoiceGuard" }),
    el("div", { className: "landing-grid" }, [copy, visual]),
    leadHost,
    el("footer", {}, [
      el("span", { text: "Built for accounting firms · " }),
      el("a", { href: "https://github.com/", text: "GitHub" }),
    ]),
  ]);

  root.appendChild(node);
  renderLeadCard(leadHost, { sourcePage: "landing" });
}

function step(icon, title, body) {
  const wrap = el("div", { className: "step" });
  wrap.append(icon, el("strong", { text: title }), el("span", { className: "muted", text: body }));
  return wrap;
}

function chip(text) {
  return el("span", { className: "chip", text });
}
