import { el, clear } from "../ui/dom.js";
import { api, ApiError } from "../api.js";
import { toast } from "../ui/toast.js";
import { openDialog, closeDialog } from "../ui/dialog.js";

const CONSENT_LABEL =
  "Contact me about InvoiceGuard. You can ask me to delete your data anytime.";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/**
 * Build a real <form> for lead capture (landing card + dialog).
 * @returns {{ node: HTMLFormElement, email: HTMLInputElement }}
 */
export function buildLeadForm({ sourcePage = "landing", onSuccess, submitLabel = "Request a chat" } = {}) {
  const email = el("input", {
    className: "input",
    type: "email",
    name: "email",
    required: "true",
    autocomplete: "email",
    placeholder: "you@firm.com",
    "aria-label": "Work email",
  });
  const company = el("input", {
    className: "input",
    type: "text",
    name: "company",
    autocomplete: "organization",
    placeholder: "Firm or company",
    "aria-label": "Company",
  });
  const role = el("select", { className: "select", name: "role", "aria-label": "Role" }, [
    el("option", { value: "", text: "Your role" }),
    el("option", { value: "ca_accountant", text: "CA / accountant" }),
    el("option", { value: "finance_team", text: "Finance team" }),
    el("option", { value: "founder", text: "Founder" }),
    el("option", { value: "other", text: "Other" }),
  ]);
  const useCase = el("textarea", {
    className: "input",
    name: "use_case",
    rows: "3",
    placeholder: "What do you need? (optional)",
    "aria-label": "What do you need",
  });
  const consent = el("input", {
    type: "checkbox",
    name: "consent",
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

  const emailErr = el("div", {
    className: "field-error",
    id: `lead-email-err-${sourcePage}`,
    role: "alert",
  });
  const consentErr = el("div", {
    className: "field-error",
    id: `lead-consent-err-${sourcePage}`,
    role: "alert",
  });
  const formErr = el("div", { className: "lead-status muted", "aria-live": "polite" });

  email.setAttribute("aria-describedby", emailErr.id);
  consent.setAttribute("aria-describedby", consentErr.id);

  const submitBtn = el("button", {
    type: "submit",
    className: "btn btn-primary",
    text: submitLabel,
  });

  const fields = el("div", { className: "field-grid" }, [
    el("label", { className: "muted", text: "Work email" }),
    email,
    emailErr,
    el("label", { className: "muted", text: "Company" }),
    company,
    el("label", { className: "muted", text: "Role" }),
    role,
    el("label", { className: "muted", text: "What do you need" }),
    useCase,
    el("label", { className: "consent-row" }, [consent, el("span", { text: CONSENT_LABEL })]),
    consentErr,
    honeypot,
  ]);

  const form = el(
    "form",
    { className: "lead-form", novalidate: "true" },
    [fields, formErr, submitBtn]
  );

  let sending = false;

  function clearErrors() {
    emailErr.textContent = "";
    consentErr.textContent = "";
    formErr.textContent = "";
    email.classList.remove("input-invalid");
    consent.closest(".consent-row")?.classList.remove("invalid");
  }

  function validateLocal() {
    clearErrors();
    let ok = true;
    const value = email.value.trim();
    if (!value || !EMAIL_RE.test(value)) {
      emailErr.textContent = "Enter a valid work email.";
      email.classList.add("input-invalid");
      ok = false;
    }
    if (!consent.checked) {
      consentErr.textContent = "Please tick the consent box to continue.";
      consent.closest(".consent-row")?.classList.add("invalid");
      ok = false;
    }
    return ok;
  }

  function setSending(on) {
    sending = on;
    submitBtn.disabled = on;
    submitBtn.textContent = on ? "Sending…" : submitLabel;
  }

  function errorMessage(err) {
    if (err?.status === 429) return "Too many attempts, try again later";
    if (err?.status === 422) return err.message || "Please check the form and try again.";
    if (err?.code === "NETWORK" || (err?.status && err.status >= 500)) {
      const base =
        err.code === "NETWORK"
          ? "Network failure — you may be offline"
          : err.message || "Something went wrong on our side";
      return err.request_id ? `${base} (ref ${err.request_id})` : base;
    }
    if (err instanceof ApiError || err?.message) {
      return err.message || "Could not submit — try again.";
    }
    return "Could not submit — try again.";
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (sending) return;
    if (!validateLocal()) return;

    setSending(true);
    formErr.textContent = "";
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
      clear(form);
      form.appendChild(
        el("p", {
          className: "lead-success",
          text: "Thanks, I'll reach out within 24h.",
        })
      );
      onSuccess?.();
    } catch (err) {
      const msg = errorMessage(err);
      formErr.textContent = msg;
      if (err.status === 422 && /email/i.test(err.message || "")) {
        emailErr.textContent = err.message;
        email.classList.add("input-invalid");
      }
      toast(msg, { requestId: err.request_id });
    } finally {
      if (form.querySelector("button[type=submit]")) setSending(false);
    }
  });

  return { node: form, email, form };
}

export function renderLeadCard(host, { sourcePage = "landing" } = {}) {
  clear(host);
  const { node } = buildLeadForm({ sourcePage });
  host.appendChild(
    el("div", { className: "card lead-card" }, [
      el("strong", { text: "Want this for your business?" }),
      el("p", {
        className: "muted",
        text: "Leave your work email and I'll follow up about rolling InvoiceGuard out for your firm.",
      }),
      node,
    ])
  );
}

export function openLeadDialog({ sourcePage = "app" } = {}) {
  const { node, email } = buildLeadForm({
    sourcePage,
    onSuccess: () => {
      setTimeout(() => closeDialog(), 1600);
    },
  });
  openDialog({
    title: "Use InvoiceGuard for your firm",
    body: node,
    actions: [
      el("button", {
        type: "button",
        className: "btn btn-ghost",
        text: "Cancel",
        onClick: () => closeDialog(),
      }),
    ],
  });
  setTimeout(() => email.focus(), 30);
}
