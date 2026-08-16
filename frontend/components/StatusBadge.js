import { STATUS_LABELS } from "@/lib/format";

export function StatusBadge({ status }) {
  return (
    <span className={`status-badge status-${status || "unknown"}`}>
      <span className="status-dot" aria-hidden="true" />
      {STATUS_LABELS[status] || status || "Không rõ"}
    </span>
  );
}
