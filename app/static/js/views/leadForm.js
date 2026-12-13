import { el, clear } from "../ui/dom.js";
import { api } from "../api.js";
import { toast } from "../ui/toast.js";
import { openDialog, closeDialog } from "../ui/dialog.js";

const CONSENT_LABEL =
  "Contact me about InvoiceGuard. You can ask me to delete your data anytime.";

/**
 * Build the lead capture form fields (shared by landing card + dialog).
 * @returns {{ node: HTMLElement, submit: () => Promise<boolean> }}
 */
export function buildLeadForm({ sourcePage = "landing", onSuccess } = {}) {
  const email = el("input", {
    className: "input",
    type: "email",
    required: "true",
    autocomplete: "email",
    placeholder: "you@firm.com",
    "aria-label": "Work email",
  });
  const company = el("input", {
    className: "input",
    type: "text",
    autocomplete: "organization",
    placeholder: "Firm or company",
    "aria-label": "Company",
  });
  const role = el("select", { className: "select", "aria-label": "Role" }, [
    el("option", { value: "", text: "Your role" }),
    el("option", { value: "ca_accountant", text: "CA / accountant" }),
    el("option", { value: "finance_team", text: "Finance team" }),
    el("option", { value: "founder", text: "Founder" }),
    el("option", { value: "other", text: "Other" }),
  ]);
  const useCase = el("textarea", {
    className: "input",
    rows: "3",
    placeholder: "What do you need? (optional)",
    "aria-label": "What do you need",
  });
  const consent = el("input", {
    type: "checkbox",
    id: `lead-consent-${sourcePage}`,
  });
  const honeypot = el("input", {
    className: "hp-website",
    type: "text",
    name: "website",
    tabindex: "-1",
    autocomplete: "off",
    "aria-hidden": "true",
  });

  const status = el("div", { className: "lead-status muted", "aria-live": "polite" });

  const node = el("div", { className: "lead-form" }, [
    el("div", { className: "field-grid" }, [
      el("label", { className: "muted", text: "Work email" }),
      email,
      el("label", { className: "muted", text: "Company" }),
      company,
      el("label", { className: "muted", text: "Role" }),
      role,
      el("label", { className: "muted", text: "What do you need" }),
      useCase,
      el("label", { className: "consent-row" }, [
        consent,
        el("span", { text: CONSENT_LABEL }),
      ]),
      honeypot,
    ]),
    status,
  ]);

  async function submit() {
    status.textContent = "";
    if (!consent.checked) {
      status.textContent = "Please tick the consent box to continue.";
      return false;
    }
    try {
      await api("/v1/leads", {
        method: "POST",
        body: {
          email: email.value.trim(),
          company: company.value.trim() || null,
          role: role.value || null,
          use_case: useCase.value.trim() || null,
          source_product: "invoiceguard",
          source_page: sourcePage,
          consent: true,
          website: honeypot.value,
        },
      });
      clear(node);
      node.appendChild(
        el("p", {
          className: "lead-success",
          text: "Thanks, I'll reach out within 24h.",
        })
      );
      onSuccess?.();
      return true;
    } catch (err) {
      status.textContent = err.message || "Could not submit — try again.";
      toast(err.message, { requestId: err.request_id });
      return false;
    }
  }

  return { node, submit, email };
}

export function renderLeadCard(host, { sourcePage = "landing" } = {}) {
  clear(host);
  const form = buildLeadForm({ sourcePage });
  host.appendChild(
    el("div", { className: "card lead-card" }, [
      el("strong", { text: "Want this for your business?" }),
      el("p", {
        className: "muted",
        text: "Leave your work email and I'll follow up about rolling InvoiceGuard out for your firm.",
      }),
      form.node,
      el("button", {
        type: "button",
        className: "btn btn-primary",
        text: "Request a chat",
        onClick: () => form.submit(),
      }),
    ])
  );
}

export function openLeadDialog({ sourcePage = "app" } = {}) {
  const form = buildLeadForm({
    sourcePage,
    onSuccess: () => {
      setTimeout(() => closeDialog(), 1600);
    },
  });
  openDialog({
    title: "Use InvoiceGuard for your firm",
    body: form.node,
    actions: [
      el("button", {
        type: "button",
        className: "btn btn-ghost",
        text: "Cancel",
        onClick: () => closeDialog(),
      }),
      el("button", {
        type: "button",
        className: "btn btn-primary",
        text: "Request a chat",
        onClick: () => form.submit(),
      }),
    ],
  });
  setTimeout(() => form.email.focus(), 30);
}
