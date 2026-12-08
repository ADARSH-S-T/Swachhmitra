const STATUS_META = {
  reported: { label: "Accepted", icon: "•" },
  accepted: { label: "Accepted", icon: "•" },
  under_review: { label: "Under Review", icon: "◔" },
  pending_verification: { label: "Pending Verification", icon: "◔" },
  assigned: { label: "Assigned", icon: "→" },
  in_progress: { label: "In Progress", icon: "◔" },
  collected: { label: "Collected", icon: "✓" },
  awaiting_review: { label: "Pending Authority Review", icon: "◔" },
  returned_to_staff: { label: "Returned to Staff", icon: "↺" },
  completed: { label: "Completed", icon: "✓" },
  unable_to_collect: { label: "Unable to Collect", icon: "!" },
  duplicate_confirmed: { label: "Duplicate", icon: "×" },
  rejected: { label: "Rejected", icon: "×" },
  closed: { label: "Completed", icon: "✓" },
  Assigned: { label: "Assigned", icon: "→" },
  "In Progress": { label: "In Progress", icon: "◔" },
  Collected: { label: "Collected", icon: "✓" },
  "Awaiting Local Authority Review": { label: "Pending Authority Review", icon: "◔" },
  "Returned to Staff": { label: "Returned to Staff", icon: "↺" },
  Completed: { label: "Completed", icon: "✓" },
  "Unable to Collect": { label: "Unable to Collect", icon: "!" },
  pending: { label: "Pending", icon: "◔" },
  confirmed_duplicate: { label: "Confirmed Duplicate", icon: "×" },
  dismissed: { label: "Dismissed", icon: "✓" },
};

export default function StatusBadge({ status }) {
  const normalized = (status || "unknown").toLowerCase().replace(/\s+/g, "_");
  const entry = STATUS_META[status];
  const label = entry?.label || status || "Unknown";
  const icon = entry?.icon || "•";
  return (
    <span className={`badge badge-${normalized}`}>
      <span className="badge-icon" aria-hidden="true">
        {icon}
      </span>
      <span>{label}</span>
    </span>
  );
}
