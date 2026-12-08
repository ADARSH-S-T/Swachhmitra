import { mediaUrl } from "../api/client";
import { formatLocalDateTime } from "../utils/dateTime";
import AIAnalysisNotice from "./AIAnalysisNotice";
import StatusBadge from "./StatusBadge";

const LOCATION_SOURCE_TEXT = {
  gps: "Device GPS",
  manual_map: "Manual (Map Pin)",
  manual_address: "Manual (Address Lookup)",
  manual_coordinates: "Manual (Coordinates)",
};

const WORKFLOW_STAGES = [
  { key: "reported", label: "Reported", detail: "Screened & logged" },
  { key: "assigned", label: "Assigned", detail: "Sent to field staff" },
  { key: "in_progress", label: "In Progress", detail: "Cleanup underway" },
  { key: "awaiting_review", label: "Authority Review", detail: "Photo inspection" },
  { key: "completed", label: "Completed", detail: "Verified resolved" },
];

const STAGE_INDEX_BY_STATUS = {
  reported: 0,
  accepted: 0,
  under_review: 0,
  pending_verification: 0,
  assigned: 1,
  in_progress: 2,
  returned_to_staff: 2,
  unable_to_collect: 2,
  collected: 3,
  awaiting_review: 3,
  completed: 4,
  closed: 4,
};

const EXCEPTION_BANNERS = {
  returned_to_staff: {
    tone: "alert-warning",
    title: "Returned to Field Staff",
    body: "The Local Authority requested an updated cleanup or clearer collection photo before completion.",
  },
  unable_to_collect: {
    tone: "alert-warning",
    title: "Collection Blocked",
    body: "Field staff reported an access or site issue. The Local Authority will review and follow up.",
  },
  rejected: {
    tone: "alert-error",
    title: "Report Rejected",
    body: "This submission did not meet public waste reporting criteria and is excluded from active dispatch.",
  },
  duplicate_confirmed: {
    tone: "alert-error",
    title: "Confirmed Duplicate",
    body: "This report was linked to an already active nearby incident and closed to prevent duplicate dispatch.",
  },
};

export default function ReportProgressTracker({ report }) {
  if (!report) return null;

  const isClosedException =
    report.status === "rejected" || report.status === "duplicate_confirmed";
  const currentIdx = STAGE_INDEX_BY_STATUS[report.status] ?? 0;
  const exceptionInfo = EXCEPTION_BANNERS[report.status] || null;
  const hasCoords =
    typeof report.latitude === "number" &&
    typeof report.longitude === "number" &&
    Number.isFinite(report.latitude) &&
    Number.isFinite(report.longitude);
  const osmUrl = hasCoords
    ? `https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=17/${report.latitude}/${report.longitude}`
    : null;

  return (
    <article className="track-progress-card">
      {/* Header Row */}
      <div className="track-progress-header">
        <div>
          <span className="track-eyebrow">Tracking Progress</span>
          <h3 className="track-id-heading">
            <code>{report.public_id}</code>
          </h3>
          <p className="small-text muted" style={{ margin: "0.2rem 0 0" }}>
            Submitted {formatLocalDateTime(report.created_at)}
            {report.area_name ? ` • ${report.area_name}` : ""}
          </p>
        </div>

        <div className="track-header-badges">
          <span className={`badge badge-priority-${(report.priority || "normal").toLowerCase()}`}>
            Priority: {report.priority || "NORMAL"}
          </span>
          <StatusBadge status={report.status} />
          {osmUrl && (
            <a href={osmUrl} target="_blank" rel="noreferrer" className="btn btn-secondary btn-small">
              View Map ↗
            </a>
          )}
        </div>
      </div>

      {/* Stage Stepper */}
      {!isClosedException && (
        <div className="track-stepper-wrap" aria-label="Report resolution progress">
          <ol className="track-stepper">
            {WORKFLOW_STAGES.map((stage, idx) => {
              const isCompleted =
                report.status === "completed" || report.status === "closed"
                  ? true
                  : idx < currentIdx;
              const isCurrent =
                !(report.status === "completed" || report.status === "closed") &&
                idx === currentIdx;
              const isReturned = isCurrent && report.status === "returned_to_staff";

              const stepClass = isReturned
                ? "is-returned"
                : isCompleted
                  ? "is-done"
                  : isCurrent
                    ? "is-current"
                    : "is-pending";

              const stepStateLabel = isReturned
                ? "Returned"
                : isCompleted
                  ? "Done"
                  : isCurrent
                    ? "Current"
                    : "Pending";

              const stepGlyph = isReturned ? "!" : isCompleted ? "✓" : isCurrent ? "●" : String(idx + 1);

              return (
                <li key={stage.key} className={`track-step ${stepClass}`}>
                  <div className="track-step-node" aria-hidden="true">
                    {stepGlyph}
                  </div>
                  <div className="track-step-body">
                    <div className="track-step-title">{stage.label}</div>
                    <div className="track-step-meta">
                      <span className="track-step-state">{stepStateLabel}</span> • {stage.detail}
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {exceptionInfo && (
        <div className={exceptionInfo.tone} role="status" style={{ marginBottom: 0 }}>
          <strong>{exceptionInfo.title}:</strong> {exceptionInfo.body}
        </div>
      )}

      {/* Aligned Metadata Grid */}
      <dl className="track-meta-grid">
        <div className="track-meta-cell">
          <dt>Service Area</dt>
          <dd>{report.area_name || "Outside configured areas (queued for routing)"}</dd>
        </div>
        <div className="track-meta-cell">
          <dt>Assigned Local Authority</dt>
          <dd>{report.sub_office_name || "Pending allocation"}</dd>
        </div>
        <div className="track-meta-cell">
          <dt>Coordinates &amp; Source</dt>
          <dd>
            {hasCoords ? (
              <>
                <code>
                  {report.latitude.toFixed(6)}, {report.longitude.toFixed(6)}
                </code>{" "}
                <span className="muted">
                  ({LOCATION_SOURCE_TEXT[report.location_source] || report.location_source || "gps"}
                  {report.gps_accuracy_meters != null
                    ? `, ±${Math.round(report.gps_accuracy_meters)} m`
                    : ""}
                  )
                </span>
              </>
            ) : (
              "Unavailable"
            )}
          </dd>
        </div>
        <div className="track-meta-cell">
          <dt>{report.completed_at ? "Completed At" : "Last Known State"}</dt>
          <dd>
            {report.completed_at
              ? formatLocalDateTime(report.completed_at)
              : report.reviewed_at
                ? `Reviewed ${formatLocalDateTime(report.reviewed_at)}`
                : `Submitted ${formatLocalDateTime(report.created_at)}`}
          </dd>
        </div>
        <div className="track-meta-cell track-meta-full">
          <dt>Report Description</dt>
          <dd>{report.description || "No description provided."}</dd>
        </div>
      </dl>

      {/* Photos */}
      {(report.image_url || report.completion_photo_url || report.has_completion_photo) && (
        <div className="dup-pair-grid">
          {report.image_url && (
            <div className="dup-box">
              <strong className="small-text">Submitted Waste Photo</strong>
              <img
                src={mediaUrl(report.image_url)}
                alt={`Submitted waste report ${report.public_id}`}
                className="preview-img"
                style={{ marginTop: "0.4rem" }}
              />
            </div>
          )}
          {report.completion_photo_url ? (
            <div className="dup-box">
              <strong className="small-text">Collection Verification Photo</strong>
              <img
                src={mediaUrl(report.completion_photo_url)}
                alt={`Collection verification for ${report.public_id}`}
                className="preview-img"
                style={{ marginTop: "0.4rem" }}
              />
            </div>
          ) : report.has_completion_photo ? (
            <div className="dup-box">
              <strong className="small-text">Collection Verification Photo</strong>
              <p className="small-text muted" style={{ marginTop: "0.4rem", marginBottom: 0 }}>
                A collection verification photo is on file. Sign in as the report owner or
                authorized authority staff to view it.
              </p>
            </div>
          ) : null}
        </div>
      )}

      {/* Citizen Waste Screening Result */}
      <AIAnalysisNotice ai={report.ai_analysis} report={report} />

      {/* Chronological Timeline */}
      <div className="timeline-box">
        <div className="track-timeline-head">
          <strong>Status History</strong>
          <span className="small-text muted">
            {report.public_timeline?.length || 0} recorded update(s)
          </span>
        </div>

        {report.public_timeline?.length > 0 ? (
          <ul className="track-timeline-list">
            {report.public_timeline.map((item) => (
              <li key={item.id} className="track-timeline-item">
                <span className="track-timeline-dot" aria-hidden="true" />
                <div className="track-timeline-content">
                  <div className="track-timeline-summary">{item.summary}</div>
                  {item.to_status && (
                    <div className="track-timeline-status">
                      <StatusBadge status={item.to_status} />
                    </div>
                  )}
                </div>
                <time className="track-timeline-date">
                  {formatLocalDateTime(item.created_at, "Date unavailable")}
                </time>
              </li>
            ))}
          </ul>
        ) : (
          <p className="small-text muted" style={{ marginTop: "0.5rem", marginBottom: 0 }}>
            Report logged cleanly. Status updates will appear here as your Local Authority processes
            this incident.
          </p>
        )}
      </div>
    </article>
  );
}
