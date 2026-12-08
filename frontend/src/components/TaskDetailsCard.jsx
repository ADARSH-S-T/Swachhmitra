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

export default function TaskDetailsCard({ task, titlePrefix = "Task", children }) {
  if (!task) return null;

  const report = task.report || null;
  const hasCoords =
    report &&
    typeof report.latitude === "number" &&
    typeof report.longitude === "number" &&
    Number.isFinite(report.latitude) &&
    Number.isFinite(report.longitude);

  const osmUrl = hasCoords
    ? `https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=17/${report.latitude}/${report.longitude}`
    : null;
  const googleNavUrl = hasCoords
    ? `https://www.google.com/maps/dir/?api=1&destination=${report.latitude},${report.longitude}`
    : null;

  const hasHumanReview = Boolean(task.review_decision || task.reviewed_at || task.reviewed_by_name);

  return (
    <div className="report-detail-card" style={{ marginTop: 0 }}>
      <div className="detail-header">
        <div>
          <h2 style={{ margin: 0 }}>
            {titlePrefix} #{task.id} —{" "}
            <code>{task.report_public_id || report?.public_id || "Unavailable"}</code>
          </h2>
          <div className="small-text muted">
            <strong>Assigned:</strong> {formatLocalDateTime(task.assigned_at)}
          </div>
          {task.started_at && (
            <div className="small-text muted">
              <strong>Started:</strong> {formatLocalDateTime(task.started_at)}
            </div>
          )}
          {task.collected_at && (
            <div className="small-text muted">
              <strong>Collection Submitted:</strong> {formatLocalDateTime(task.collected_at)}
            </div>
          )}
          {task.completed_at && (
            <div className="small-text muted">
              <strong>Completed:</strong> {formatLocalDateTime(task.completed_at)}
            </div>
          )}
        </div>
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap", alignItems: "center" }}>
          {report?.priority && (
            <span className={`badge badge-priority-${report.priority.toLowerCase()}`}>
              {report.priority}
            </span>
          )}
          <StatusBadge status={task.status} />
        </div>
      </div>

      <div className="item-card-body">
        {report?.image_url && (
          <img
            src={mediaUrl(report.image_url)}
            alt={task.report_public_id || `Task ${task.id}`}
            className="thumb-small"
          />
        )}
        <div className="item-meta">
          <p className="small-text">
            <strong>Tracking ID:</strong>{" "}
            <code>{task.report_public_id || report?.public_id || "Unavailable"}</code> |{" "}
            <strong>Task ID:</strong> <code>#{task.id}</code>
          </p>
          <p className="small-text">
            <strong>Service Area:</strong> {report?.area_name || "Unavailable"} |{" "}
            <strong>Local Authority:</strong> {task.sub_office_name || "Unavailable"}
            {task.sub_office_code ? ` (${task.sub_office_code})` : ""}
          </p>
          {task.collector_name && (
            <p className="small-text">
              <strong>Assigned Staff:</strong> {task.collector_name}
            </p>
          )}
          <p className="small-text">
            <strong>Coordinates:</strong>{" "}
            {hasCoords
              ? `${report.latitude.toFixed(6)}, ${report.longitude.toFixed(6)}`
              : "Unavailable"}
            {report?.location_source
              ? ` (${LOCATION_SOURCE_TEXT[report.location_source] || report.location_source})`
              : ""}
            {report?.gps_accuracy_meters != null
              ? ` • ±${Math.round(report.gps_accuracy_meters)} m`
              : ""}
          </p>
          {report?.manual_address && (
            <p className="small-text">
              <strong>Address:</strong> {report.manual_address}
            </p>
          )}
          <p className="small-text">
            <strong>Report Notes:</strong> {report?.description || "None provided."}
          </p>
          {task.assignment_notes && (
            <p className="small-text">
              <strong>Dispatcher Notes:</strong> {task.assignment_notes}
            </p>
          )}
        </div>
      </div>

      {hasCoords && (
        <div className="nav-links-row" style={{ marginBottom: "0.75rem" }}>
          <a href={osmUrl} target="_blank" rel="noreferrer" className="btn btn-secondary btn-small">
            Open in OpenStreetMap
          </a>
          <a
            href={googleNavUrl}
            target="_blank"
            rel="noreferrer"
            className="btn btn-secondary btn-small"
          >
            Navigate (Google Maps)
          </a>
        </div>
      )}

      {/* Citizen Waste-Report Screening Summary */}
      <AIAnalysisNotice ai={report?.ai_analysis} report={report} />

      {/* Local Authority Manual Collection Review Status */}
      {task.status === "Awaiting Local Authority Review" && (
        <div className="alert-info" role="status" style={{ marginTop: "0.75rem" }}>
          <strong>Pending Local Authority Collection Review:</strong> Collection photo evidence has
          been submitted by field staff and awaits manual inspection by the Local Authority.
        </div>
      )}

      {task.status === "Returned to Staff" && (
        <div className="alert-warning" role="alert" style={{ marginTop: "0.75rem" }}>
          <strong>Returned by Local Authority:</strong>{" "}
          {task.review_reason || "Further field action required."}
          {task.reviewed_by_name && (
            <div className="small-text" style={{ marginTop: "0.2rem" }}>
              Reviewed by {task.reviewed_by_name} • {formatLocalDateTime(task.reviewed_at)}
            </div>
          )}
        </div>
      )}

      {hasHumanReview && task.status !== "Returned to Staff" && (
        <div className="card-sub" style={{ marginTop: "0.75rem" }}>
          <strong>Local Authority Collection Review Decision</strong>
          <div className="small-text" style={{ marginTop: "0.25rem" }}>
            <strong>Decision:</strong>{" "}
            {task.review_decision ? task.review_decision.toUpperCase() : "Reviewed"} |{" "}
            <strong>Reviewer:</strong> {task.reviewed_by_name || "Local Authority"} |{" "}
            <strong>Reviewed At:</strong> {formatLocalDateTime(task.reviewed_at)}
          </div>
          {task.review_reason && (
            <div className="small-text" style={{ marginTop: "0.2rem" }}>
              <strong>Review Note:</strong> {task.review_reason}
            </div>
          )}
        </div>
      )}

      {/* Role-specific action controls */}
      {children}

      {/* Submitted Collection Photo History */}
      {task.photo_attempts?.length > 0 && (
        <div style={{ marginTop: "0.9rem" }}>
          <strong>Submitted Collection Photo History ({task.photo_attempts.length})</strong>
          <div className="stack-list" style={{ marginTop: "0.45rem" }}>
            {task.photo_attempts.map((att) => (
              <div key={att.id} className="item-card small-text">
                <div className="item-card-header">
                  <strong>
                    Submission #{att.attempt_number} (Cycle {att.cycle_number})
                  </strong>
                  <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
                    <span className="muted">{formatLocalDateTime(att.created_at)}</span>
                    <StatusBadge status={att.resulting_task_status || "Awaiting Local Authority Review"} />
                  </div>
                </div>
                <div className="item-card-body">
                  {att.photo_url && (
                    <img
                      src={mediaUrl(att.photo_url)}
                      alt={`Collection submission ${att.attempt_number}`}
                      className="thumb-small"
                    />
                  )}
                  <div className="item-meta">
                    <p>
                      <strong>Submitted By:</strong> {att.uploaded_by_name || task.collector_name || "Field Staff"}
                    </p>
                    <p>
                      <strong>Uploaded At:</strong> {formatLocalDateTime(att.created_at)}
                    </p>
                    {att.notes && (
                      <p className="muted">
                        <strong>Staff Note:</strong> {att.notes}
                      </p>
                    )}
                    {att.client_captured_at && (
                      <p className="muted">
                        <strong>Device Capture Time:</strong>{" "}
                        {formatLocalDateTime(att.client_captured_at)}
                      </p>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Event Audit Timeline */}
      {task.status_history?.length > 0 && (
        <div className="timeline-box">
          <strong>Task Activity History</strong>
          <ul className="timeline-list">
            {task.status_history.map((ev) => (
              <li key={ev.id} className="timeline-item">
                <div className="timeline-row">
                  <span className="small-text">
                    <strong>{ev.summary}</strong>{" "}
                    <span className="muted">
                      ({ev.actor_name || "System"}
                      {ev.actor_role ? ` • ${ev.actor_role.replace("_", " ")}` : ""})
                    </span>
                  </span>
                  <span className="small-text muted">{formatLocalDateTime(ev.created_at)}</span>
                </div>
                {ev.internal_note && (
                  <div className="small-text muted" style={{ marginTop: "0.15rem" }}>
                    Note: {ev.internal_note}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
