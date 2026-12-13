import { el, clear } from "../ui/dom.js";
import { icons } from "../ui/icons.js";
import { api, ApiError } from "../api.js";
import { toast } from "../ui/toast.js";
import { setState } from "../state.js";
import { statusLabel } from "../ui/status.js";

export function renderUpload(host, { onDone }) {
  clear(host);
  const input = el("input", {
    type: "file",
    id: "file-input",
    className: "sr-only",
    accept: ".pdf,image/png,image/jpeg,image/webp",
    multiple: "true",
  });
  const queueHost = el("div", { className: "upload-queue", "aria-live": "polite" });

  const bar = el("div", { className: "upload-bar" }, [
    el("div", { className: "upload-bar-copy" }, [
      el("strong", { text: "Upload" }),
      el("span", { className: "muted", text: "PDF, PNG, JPEG, WEBP · magic-byte checked · SHA-256 deduped" }),
    ]),
    el("button", {
      type: "button",
      className: "btn btn-primary btn-sm",
      onClick: () => input.click(),
    }, [icons.upload(), el("span", { text: "Choose files" })]),
    input,
  ]);

  const wrap = el("div", { className: "upload-wrap" }, [bar, queueHost]);

  input.addEventListener("change", () => {
    uploadFiles([...input.files], queueHost, onDone);
    input.value = "";
  });

  host.appendChild(wrap);
  return {
    handleDrop: (files) => uploadFiles([...files], queueHost, onDone),
  };
}

async function uploadFiles(files, queueHost, onDone) {
  if (!files.length) return;
  const queue = files.map((f) => ({ name: f.name, status: "uploading", detail: "" }));
  setState({ uploadQueue: queue });
  renderQueue(queueHost, queue);

  const form = new FormData();
  files.forEach((f) => form.append("files", f));
  try {
    const data = await api("/v1/invoices", { method: "POST", body: form });
    const results = data.invoices || [];
    results.forEach((inv, i) => {
      if (!queue[i]) return;
      if (inv.deduplicated) {
        queue[i].status = "deduped";
        queue[i].detail = "already processed → opened existing";
        queue[i].id = inv.id;
      } else {
        queue[i].status = inv.status;
        queue[i].detail = statusLabel(inv.status);
        queue[i].id = inv.id;
      }
    });
    setState({ uploadQueue: queue });
    renderQueue(queueHost, queue);
    const dedup = results.filter((i) => i.deduplicated).length;
    toast(`Accepted ${results.length}${dedup ? ` · ${dedup} deduplicated` : ""}`);
    onDone?.(results);
  } catch (err) {
    queue.forEach((q) => {
      q.status = "error";
      q.detail = err instanceof ApiError ? `${err.code}: ${err.message}` : String(err);
    });
    setState({ uploadQueue: queue });
    renderQueue(queueHost, queue);
    toast(err.message || "Upload failed", { requestId: err.request_id });
  }
}

function renderQueue(host, queue) {
  clear(host);
  for (const item of queue) {
    host.appendChild(
      el("div", { className: "row" }, [
        el("span", { text: item.name }),
        el("span", {
          className: "mono muted",
          text: `${item.status === "deduped" || item.status === "uploading" || item.status === "error" ? item.status : statusLabel(item.status)}${item.detail ? ` · ${item.detail}` : ""}`,
        }),
      ])
    );
  }
}

export function wireDropTarget(target, handler) {
  ["dragenter", "dragover"].forEach((evt) => {
    target.addEventListener(evt, (e) => {
      e.preventDefault();
      target.classList.add("drop-overlay");
    });
  });
  ["dragleave", "drop"].forEach((evt) => {
    target.addEventListener(evt, (e) => {
      e.preventDefault();
      target.classList.remove("drop-overlay");
    });
  });
  target.addEventListener("drop", (e) => handler(e.dataTransfer.files));
}
