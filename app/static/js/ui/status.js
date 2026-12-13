/** Human labels for invoice statuses — never show raw snake_case in the UI. */
export const STATUS_LABELS = {
  needs_review: "Needs review",
  validated: "Validated",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Failed",
  queued: "Processing",
  extracting: "Processing",
};

export function statusLabel(status) {
  if (!status) return "—";
  return STATUS_LABELS[status] || String(status).replaceAll("_", " ");
}
