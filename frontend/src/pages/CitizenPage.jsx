import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiRequest, mediaUrl } from "../api/client";
import AIAnalysisNotice from "../components/AIAnalysisNotice";
import AppShell from "../components/AppShell";
import AutoGpsLocation from "../components/AutoGpsLocation";
import HelpSupportSection from "../components/HelpSupportSection";
import PhotoCaptureField from "../components/PhotoCaptureField";
import ReportProgressTracker from "../components/ReportProgressTracker";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { formatLocalDate, formatLocalDateTime, getTzOffsetMinutes } from "../utils/dateTime";

const SECTION_META = {
  home: {
    title: "Citizen Dashboard",
    subtitle: "Overview of your waste reports, status updates, and community contributions.",
    crumb: "Home",
  },
  contribute: {
    title: "Report Waste",
    subtitle: "Capture a public waste photo and attach GPS or manual map coordinates.",
    crumb: "Report Waste",
  },
  track: {
    title: "Track Progress",
    subtitle: "Look up any Tracking ID or select a report below to view step-by-step cleanup status.",
    crumb: "Track Reports",
  },
  contributions: {
    title: "My Contributions",
    subtitle: "Verified civic impact summary separating accepted, verified, and resolved reports.",
    crumb: "My Contributions",
  },
  help: {
    title: "Help & Support",
    subtitle: "Guidelines for public waste reporting, GPS fallback, and status tracking.",
    crumb: "Help & Support",
  },
};

export default function CitizenPage({ section = "home" }) {
  const { user } = useAuth();
  const { publicId } = useParams();
  const navigate = useNavigate();

  const [contribData, setContribData] = useState(null);
  const [reports, setReports] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [trackQuery, setTrackQuery] = useState(publicId || "");
  const [loading, setLoading] = useState(section !== "contribute" && section !== "help");
  const [error, setError] = useState("");

  // Contribute form state
  const [photoFile, setPhotoFile] = useState(null);
  const [position, setPosition] = useState(null);
  const [gpsStatus, setGpsStatus] = useState("acquiring");
  const [description, setDescription] = useState("");
  const [confirmDifferentIssue, setConfirmDifferentIssue] = useState(false);
  const [validating, setValidating] = useState(false);
  const [validation, setValidation] = useState(null);
  const [validationError, setValidationError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submittedReport, setSubmittedReport] = useState(null);

  const loadCitizenData = useCallback(async () => {
    if (section === "contribute" || section === "help") {
      setLoading(false);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const [contribRes, repRes] = await Promise.all([
        apiRequest(`/api/citizen/contributions?tz_offset_minutes=${getTzOffsetMinutes()}`),
        apiRequest("/api/citizen/reports"),
      ]);
      setContribData(contribRes);
      const list = repRes.reports || [];
      setReports(list);
      if (publicId) {
        try {
          const single = await apiRequest(
            `/api/citizen/reports/${encodeURIComponent(publicId.trim().toUpperCase())}`
          );
          setSelectedReport(single.report);
        } catch (err) {
          setSelectedReport(null);
          setError(err.message || "Could not load tracked report.");
        }
      } else {
        setSelectedReport((prev) =>
          prev ? list.find((r) => r.id === prev.id) || list[0] || null : list[0] || null
        );
      }
    } catch (err) {
      setError(err.message || "Failed to load your reports.");
    } finally {
      setLoading(false);
    }
  }, [section, publicId]);

  useEffect(() => {
    loadCitizenData();
  }, [loadCitizenData]);

  useEffect(() => {
    if (publicId) setTrackQuery(publicId);
  }, [publicId]);

  const appendLocationFields = (formData, coords) => {
    formData.append("latitude", String(coords.lat));
    formData.append("longitude", String(coords.lng));
    formData.append("location_source", coords.location_source || "gps");
    if (coords.gps_accuracy_meters !== null && coords.gps_accuracy_meters !== undefined) {
      formData.append("gps_accuracy_meters", String(coords.gps_accuracy_meters));
    }
    if (coords.manual_address) {
      formData.append("manual_address", coords.manual_address);
    }
    if (coords.client_captured_at) {
      formData.append("client_captured_at", coords.client_captured_at);
    }
  };

  const runPreSubmissionValidation = useCallback(async (file, coords) => {
    if (!file || !coords) {
      setValidation(null);
      return;
    }
    const formData = new FormData();
    formData.append("photo", file);
    appendLocationFields(formData, coords);

    setValidating(true);
    setValidationError("");
    setError("");
    try {
      const data = await apiRequest("/api/public/reports/validate", {
        method: "POST",
        body: formData,
      });
      setValidation(data);
    } catch (err) {
      setValidation(null);
      setValidationError(err.message || "Validation failed.");
    } finally {
      setValidating(false);
    }
  }, []);

  useEffect(() => {
    if (section !== "contribute") return;
    setConfirmDifferentIssue(false);
    if (photoFile && position) {
      runPreSubmissionValidation(photoFile, position);
    } else {
      setValidation(null);
    }
  }, [section, photoFile, position, runPreSubmissionValidation]);

  const handleGpsStatusChange = useCallback((nextStatus) => {
    setGpsStatus(nextStatus);
  }, []);

  const dupInfo = validation?.duplicate;
  const dupRequiresConfirmation = Boolean(
    dupInfo?.is_duplicate && dupInfo?.allow_override && !confirmDifferentIssue
  );
  const dupHardBlocked = Boolean(dupInfo?.is_duplicate && !dupInfo?.allow_override);
  const isRejected = validation?.eligibility_status === "rejected";
  const aiUnavailable =
    validation?.ai_analysis?.status === "unavailable" ||
    validation?.ai_analysis?.status === "failed";

  const hasValidLocation = Boolean(
    position &&
      typeof position.lat === "number" &&
      typeof position.lng === "number" &&
      (gpsStatus === "acquired" || gpsStatus === "manual")
  );

  const canSubmit =
    Boolean(photoFile) &&
    hasValidLocation &&
    !validating &&
    Boolean(validation) &&
    !isRejected &&
    !aiUnavailable &&
    !dupHardBlocked &&
    !dupRequiresConfirmation;

  const handleSubmitReport = async (event) => {
    event.preventDefault();
    setError("");
    if (!canSubmit) {
      setError("Complete photo capture, location selection (GPS or manual), and validation before submitting.");
      return;
    }

    const formData = new FormData();
    formData.append("photo", photoFile);
    appendLocationFields(formData, position);
    if (description.trim()) {
      formData.append("description", description.trim());
    }
    if (confirmDifferentIssue) {
      formData.append("confirm_different_issue", "true");
    }

    setSubmitting(true);
    try {
      const data = await apiRequest("/api/citizen/reports", {
        method: "POST",
        body: formData,
      });
      setSubmittedReport(data.report);
      setPhotoFile(null);
      setDescription("");
      setValidation(null);
      setConfirmDifferentIssue(false);
    } catch (err) {
      setError(err.message || "Failed to submit report.");
      if (err.data?.validation) {
        setValidation(err.data.validation);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleTrackSearch = (e) => {
    e.preventDefault();
    const cleaned = trackQuery.trim().toUpperCase();
    if (!cleaned) {
      navigate("/citizen/track");
      return;
    }
    navigate(`/citizen/track/${encodeURIComponent(cleaned)}`);
  };

  const summary = contribData?.summary || {
    accepted_reports: 0,
    verified_reports: 0,
    completed_reports: 0,
    excluded_reports: 0,
    in_progress_reports: 0,
  };
  const currentMonth = contribData?.current_month || {
    month: "",
    goal: 5,
    accepted: 0,
    verified: 0,
    completed: 0,
    encouragement: "Submit your first verified public waste report this month!",
  };
  const goalPct = Math.min(100, Math.round((currentMonth.accepted / (currentMonth.goal || 5)) * 100));

  const sidebarItems = [
    { key: "home", label: "Home", to: "/citizen" },
    { key: "contribute", label: "Report Waste", to: "/citizen/contribute" },
    { key: "track", label: "Track Reports", to: "/citizen/track", badge: reports.length },
    { key: "contributions", label: "My Contributions", to: "/citizen/contributions" },
    { key: "help", label: "Help & Support", to: "/citizen/help" },
  ];

  const meta = SECTION_META[section] || SECTION_META.home;

  return (
    <AppShell
      roleLabel="Citizen Portal"
      pageTitle={section === "home" ? `Welcome, ${user?.name || "Citizen"}` : meta.title}
      pageSubtitle={meta.subtitle}
      breadcrumbs={["SwachhMitra", "Citizen", meta.crumb]}
      sidebarItems={sidebarItems}
      activeKey={section}
      headerActions={
        <Link to="/citizen/contribute" className="btn btn-primary">
          Report Waste
        </Link>
      }
    >
      {section === "home" && (
        <>
          <div className="kpi-grid">
            <StatCard
              label="Total Reports"
              value={reports.length}
              hint="All reports submitted by your account"
            />
            <StatCard
              label="In Progress"
              value={summary.in_progress_reports}
              hint="Accepted and awaiting cleanup"
              tone="gold"
            />
            <StatCard
              label="Resolved"
              value={summary.completed_reports}
              hint="Verified and completed by authority"
              tone="green"
            />
            <StatCard
              label="Rejected"
              value={summary.excluded_reports}
              hint="Rejected or duplicate reports"
              tone="danger"
            />
          </div>

          <section className="civic-card">
            <div className="section-header">
              <div>
                <h2>Contribution Summary</h2>
                <p className="muted small-text" style={{ margin: 0 }}>
                  {currentMonth.encouragement} Rejected and duplicate reports are excluded from
                  successful contribution counts.
                </p>
              </div>
              <span className="badge">
                {currentMonth.accepted} / {currentMonth.goal} monthly goal ({currentMonth.month})
              </span>
            </div>

            <div
              className="progress-track"
              aria-label="Monthly contribution goal progress"
              style={{ marginBottom: "1rem" }}
            >
              <div className="progress-fill" style={{ width: `${goalPct}%` }} />
            </div>

            <div className="equal-two-col">
              <div className="card-sub">
                <div className="small-text muted">Submitted / Accepted Reports</div>
                <div className="kpi-value" style={{ fontSize: "1.45rem" }}>
                  {summary.accepted_reports}
                </div>
                <div className="small-text muted">
                  Valid non-duplicate reports accepted into the queue
                </div>
              </div>
              <div className="card-sub">
                <div className="small-text muted">Verified / Resolved Reports</div>
                <div className="kpi-value" style={{ fontSize: "1.45rem" }}>
                  {summary.verified_reports} verified / {summary.completed_reports} resolved
                </div>
                <div className="small-text muted">
                  Confirmed incidents and completed cleanups
                </div>
              </div>
            </div>
          </section>

          <section className="civic-card">
            <div className="section-header">
              <h2>Recent Reports</h2>
              <Link to="/citizen/track" className="btn btn-secondary btn-small">
                View All Reports
              </Link>
            </div>
            {loading ? (
              <p className="muted">Loading your recent reports...</p>
            ) : reports.length === 0 ? (
              <div className="empty-state">
                You have not submitted any reports yet.{" "}
                <Link to="/citizen/contribute">Submit your first waste report</Link>.
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Tracking ID</th>
                      <th>Category</th>
                      <th>Location</th>
                      <th>Submitted Date</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {reports.slice(0, 8).map((rep) => (
                      <tr key={rep.id}>
                        <td>
                          <code>{rep.public_id}</code>
                        </td>
                        <td>{rep.ai_analysis?.category || "Pending classification"}</td>
                        <td>
                          {rep.area_name ||
                            `${rep.latitude.toFixed(4)}, ${rep.longitude.toFixed(4)}`}
                        </td>
                        <td>{formatLocalDate(rep.created_at)}</td>
                        <td>
                          <StatusBadge status={rep.status} />
                        </td>
                        <td>
                          <Link
                            to={`/citizen/track/${rep.public_id}`}
                            className="btn btn-secondary btn-small"
                          >
                            View
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      {section === "contribute" && (
        <section className="civic-card">
          <h2>Submit Public Waste Report</h2>
          <p className="muted small-text">
            Capture or upload a clear photo of the public waste issue. Your report receives a
            unique Tracking ID and is routed to the responsible Local Authority.
          </p>

          {submittedReport && (
            <div className="alert-success" role="status">
              <h3>Report Accepted</h3>
              <p>
                <strong>Tracking ID:</strong> <code>{submittedReport.public_id}</code>
              </p>
              <p>
                <strong>Status:</strong> <StatusBadge status={submittedReport.status} />{" "}
                <strong>Priority:</strong>{" "}
                <span
                  className={`badge badge-priority-${(
                    submittedReport.priority || "normal"
                  ).toLowerCase()}`}
                >
                  {submittedReport.priority}
                </span>
              </p>
              <p>
                <strong>Service Area:</strong>{" "}
                {submittedReport.area_name || "Outside currently configured areas (queued for Admin routing)"}
              </p>
              <Link to={`/citizen/track/${submittedReport.public_id}`} className="btn btn-primary btn-small">
                Track This Report
              </Link>
            </div>
          )}

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmitReport} className="form-stack" noValidate>
            <PhotoCaptureField
              selectedFile={photoFile}
              onConfirmPhoto={(file) => {
                setError("");
                setSubmittedReport(null);
                setPhotoFile(file);
              }}
              onClearPhoto={() => {
                setPhotoFile(null);
                setValidation(null);
              }}
            />

            <AutoGpsLocation
              position={position}
              onChange={setPosition}
              onStatusChange={handleGpsStatusChange}
            />

            {validating && (
              <div className="alert-info" role="status">
                Running waste image screening, public-area validation, and duplicate check...
              </div>
            )}
            {validationError && (
              <div className="alert-error" role="alert">
                {validationError}
              </div>
            )}

            {validation && !validating && (
              <div
                className={`validation-panel ${
                  isRejected || aiUnavailable || dupHardBlocked
                    ? "validation-rejected"
                    : validation.eligibility_status === "pending_verification" ||
                        dupRequiresConfirmation
                      ? "validation-warning"
                      : "validation-eligible"
                }`}
              >
                <div className="detail-header">
                  <h3>Pre-Submission Validation</h3>
                  <span className="badge">
                    {validation.eligibility_status === "eligible"
                      ? "Accepted / Ready"
                      : validation.eligibility_status === "pending_verification"
                        ? "Pending Verification"
                        : "Rejected"}
                  </span>
                </div>
                <div className="validation-grid">
                  <div>
                    <strong>Category:</strong> {validation.ai_analysis?.category || "Unavailable"}
                  </div>
                  <div>
                    <strong>Confidence:</strong>{" "}
                    {validation.ai_analysis?.confidence != null
                      ? `${Math.round(validation.ai_analysis.confidence * 100)}%`
                      : "N/A"}
                  </div>
                  <div>
                    <strong>Service Area:</strong>{" "}
                    {validation.service_area?.message || "Checking service area..."}
                  </div>
                  <div>
                    <strong>Duplicate Check:</strong>{" "}
                    {dupInfo?.message || "No active duplicate detected"}
                  </div>
                </div>
                {validation.explanation && (
                  <p className="small-text" style={{ marginTop: "0.5rem", marginBottom: 0 }}>
                    <strong>Decision:</strong> {validation.explanation}
                  </p>
                )}
                {dupInfo?.existing_report && (
                  <div className="duplicate-callout">
                    <p className="small-text" style={{ margin: 0 }}>
                      <strong>Existing Report:</strong>{" "}
                      <code>{dupInfo.existing_report.public_id}</code> (
                      <StatusBadge status={dupInfo.existing_report.status} />)
                    </p>
                    {dupInfo.is_duplicate && dupInfo.allow_override && (
                      <label className="confirm-checkbox">
                        <input
                          type="checkbox"
                          checked={confirmDifferentIssue}
                          onChange={(e) => setConfirmDifferentIssue(e.target.checked)}
                        />
                        <span>
                          I confirm this is a different incident from{" "}
                          {dupInfo.existing_report.public_id}.
                        </span>
                      </label>
                    )}
                  </div>
                )}
              </div>
            )}

            <div className="field">
              <label htmlFor="citizen-desc">3. Description (Optional)</label>
              <textarea
                id="citizen-desc"
                rows="3"
                maxLength={2000}
                placeholder="Add landmark details or access notes..."
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>

            <div>
              <button type="submit" className="btn btn-primary" disabled={!canSubmit || submitting}>
                {submitting ? "Submitting Report..." : "Submit Report"}
              </button>
            </div>
          </form>
        </section>
      )}

      {section === "track" && (
        <section className="civic-card track-section-card">
          <div className="track-toolbar">
            <div>
              <h2>Track Progress</h2>
              <p className="muted small-text" style={{ margin: "0.2rem 0 0" }}>
                Search by Tracking ID or choose any report to view live cleanup stages and status
                history.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              onClick={loadCitizenData}
              disabled={loading}
            >
              {loading ? "Refreshing..." : "Refresh Reports"}
            </button>
          </div>

          <form onSubmit={handleTrackSearch} className="track-search-bar">
            <div className="track-search-field">
              <label htmlFor="citizen-track-input" className="sr-only">
                Tracking ID
              </label>
              <input
                id="citizen-track-input"
                type="text"
                placeholder="Enter Tracking ID (e.g. WR-1A2B3C4D)"
                value={trackQuery}
                onChange={(e) => setTrackQuery(e.target.value)}
              />
            </div>
            <div className="track-search-actions">
              <button type="submit" className="btn btn-primary">
                Track Report
              </button>
              {trackQuery && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setTrackQuery("");
                    navigate("/citizen/track");
                  }}
                >
                  Clear
                </button>
              )}
            </div>
          </form>

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          {loading ? (
            <div className="empty-state">Loading your submitted reports...</div>
          ) : reports.length === 0 && !selectedReport ? (
            <div className="empty-state">
              No reports submitted under your account yet.{" "}
              <Link to="/citizen/contribute">Submit your first waste report</Link>.
            </div>
          ) : (
            <div className="track-workspace-grid">
              <div className="track-list-panel">
                <div className="track-list-heading">
                  <strong>Your Reports ({reports.length})</strong>
                </div>
                <div className="report-list track-report-list">
                  {reports.map((rep) => {
                    const isSelected = selectedReport?.id === rep.id;
                    return (
                      <button
                        key={rep.id}
                        type="button"
                        className={`report-list-item ${isSelected ? "selected" : ""}`}
                        aria-current={isSelected ? "true" : undefined}
                        onClick={() => navigate(`/citizen/track/${rep.public_id}`)}
                      >
                        <div className="report-list-top">
                          <code>{rep.public_id}</code>
                          <StatusBadge status={rep.status} />
                        </div>
                        <div className="small-text muted track-item-meta">
                          <span>{rep.area_name || "Pending area"}</span>
                          <span>{formatLocalDate(rep.created_at)}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="track-detail-panel">
                {selectedReport ? (
                  <ReportProgressTracker report={selectedReport} />
                ) : (
                  <div className="empty-state">
                    Select a report from the list or enter a Tracking ID above to view its
                    progress.
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      )}

      {section === "contributions" && (
        <section className="civic-card">
          <div className="section-header">
            <div>
              <h2>Verified Contribution Summary</h2>
              <p className="muted small-text" style={{ margin: 0 }}>
                Rejected and duplicate reports are excluded from your accepted and resolved totals.
              </p>
            </div>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              onClick={loadCitizenData}
              disabled={loading}
            >
              Refresh
            </button>
          </div>

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <div className="kpi-grid" style={{ marginBottom: "1.25rem" }}>
            <StatCard label="Accepted Reports" value={summary.accepted_reports} tone="default" />
            <StatCard label="Verified Reports" value={summary.verified_reports} tone="info" />
            <StatCard label="Resolved / Completed" value={summary.completed_reports} tone="green" />
            <StatCard
              label="Rejected / Duplicate"
              value={summary.excluded_reports}
              hint="Not counted as contributions"
              tone="danger"
            />
          </div>

          <h3>Monthly Breakdown</h3>
          {contribData?.monthly_history?.length ? (
            <div className="table-wrap" style={{ marginBottom: "1.25rem" }}>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Month</th>
                    <th>Accepted</th>
                    <th>Verified</th>
                    <th>Resolved</th>
                    <th>Excluded</th>
                  </tr>
                </thead>
                <tbody>
                  {contribData.monthly_history.map((row) => (
                    <tr key={row.month}>
                      <td>{row.month}</td>
                      <td>{row.accepted}</td>
                      <td>{row.verified}</td>
                      <td>{row.completed}</td>
                      <td>{row.excluded}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="empty-state" style={{ marginBottom: "1.25rem" }}>
              No monthly contribution history yet.
            </div>
          )}

          <h3>Report Contribution History</h3>
          {reports.length === 0 ? (
            <div className="empty-state">No reports submitted yet.</div>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Tracking ID</th>
                    <th>Area</th>
                    <th>Submitted</th>
                    <th>Status</th>
                    <th>Contribution Count</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {reports.map((rep) => {
                    const isExcluded =
                      rep.status === "duplicate_confirmed" ||
                      rep.status === "rejected" ||
                      rep.eligibility_status === "rejected";
                    return (
                      <tr key={rep.id}>
                        <td>
                          <code>{rep.public_id}</code>
                        </td>
                        <td>{rep.area_name || "Pending area"}</td>
                        <td>{formatLocalDateTime(rep.created_at)}</td>
                        <td>
                          <StatusBadge status={rep.status} />
                        </td>
                        <td>
                          {isExcluded ? (
                            <span className="badge badge-rejected">Excluded</span>
                          ) : (
                            <span className="badge badge-completed">Counted</span>
                          )}
                        </td>
                        <td>
                          <Link
                            to={`/citizen/track/${rep.public_id}`}
                            className="btn btn-secondary btn-small"
                          >
                            View
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {section === "help" && <HelpSupportSection role="citizen" />}
    </AppShell>
  );
}
