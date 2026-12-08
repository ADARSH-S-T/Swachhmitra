import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../api/client";
import AutoGpsLocation from "../components/AutoGpsLocation";
import PhotoCaptureField from "../components/PhotoCaptureField";
import StatusBadge from "../components/StatusBadge";
import { formatLocalDateTime } from "../utils/dateTime";

export default function PublicReportPage() {
  const [photoFile, setPhotoFile] = useState(null);
  const [position, setPosition] = useState(null);
  const [gpsStatus, setGpsStatus] = useState("acquiring");
  const [description, setDescription] = useState("");
  const [confirmDifferentIssue, setConfirmDifferentIssue] = useState(false);

  const [validating, setValidating] = useState(false);
  const [validation, setValidation] = useState(null);
  const [validationError, setValidationError] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [submittedReport, setSubmittedReport] = useState(null);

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
    setConfirmDifferentIssue(false);
    if (photoFile && position) {
      runPreSubmissionValidation(photoFile, position);
    } else {
      setValidation(null);
    }
  }, [photoFile, position, runPreSubmissionValidation]);

  const handleGpsStatusChange = useCallback((nextStatus) => {
    setGpsStatus(nextStatus);
  }, []);

  const dupInfo = validation?.duplicate;
  const dupRequiresConfirmation = Boolean(
    dupInfo?.is_duplicate && dupInfo?.allow_override && !confirmDifferentIssue
  );
  const dupHardBlocked = Boolean(dupInfo?.is_duplicate && !dupInfo?.allow_override);
  const isRejected = validation?.eligibility_status === "rejected";
  const aiUnavailable = validation?.ai_analysis?.status === "unavailable" || validation?.ai_analysis?.status === "failed";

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

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!canSubmit) {
      setError("Complete photo capture, location selection (GPS or manual), and pre-submission validation first.");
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
      const data = await apiRequest("/api/public/reports", {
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

  return (
    <div className="page-stack">
      <section className="civic-card">
        <h1>Report Public Waste — SwachhMitra</h1>
        <p className="muted small-text">
          Capture or upload a waste photo. Location (GPS or manual map pin) and image screening
          verify eligibility, priority, public placement, and duplicate status before submission.
        </p>

        {submittedReport && (
          <div className="alert-success" role="status">
            <h3>Report Submitted Successfully</h3>
            <p>
              <strong>Report ID:</strong> <code>{submittedReport.public_id}</code>
            </p>
            <p>
              <strong>Status:</strong> <StatusBadge status={submittedReport.status} />{" "}
              <strong>Priority:</strong>{" "}
              <span className={`badge badge-priority-${(submittedReport.priority || "normal").toLowerCase()}`}>
                {submittedReport.priority}
              </span>
            </p>
            <p>
              <strong>Category:</strong> {submittedReport.ai_analysis?.category || "Pending"} |{" "}
              <strong>Verification:</strong> {submittedReport.verification_status?.replace(/_/g, " ")}
            </p>
            <p>
              <strong>Matched Area:</strong>{" "}
              {submittedReport.area_name || "Outside defined areas (pending admin routing)"} |{" "}
              <strong>Location Source:</strong> {submittedReport.location_source || "gps"}
            </p>
            <p className="small-text">
              <strong>Submitted At:</strong> {formatLocalDateTime(submittedReport.created_at)} | Save your Report ID to track progress on the{" "}
              <Link to={`/track/${submittedReport.public_id}`}>Track Report page</Link>.
            </p>
          </div>
        )}

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="form-stack" noValidate>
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

          {/* Step 3: Live Pre-Submission Validation Result */}
          {validating && (
            <div className="alert-info" role="status">
              Running AI image analysis, living-being check, location check, and 20m duplicate
              screening...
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
              role="region"
              aria-label="Pre-submission AI validation results"
            >
              <div className="detail-header">
                <h3>Pre-Submission Validation Result</h3>
                <span className="badge">
                  {validation.eligibility_status === "eligible"
                    ? "Eligible for Submission"
                    : validation.eligibility_status === "pending_verification"
                      ? "Pending Human Verification"
                      : "Rejected"}
                </span>
              </div>

              <div className="validation-grid">
                <div>
                  <strong>AI Analysis:</strong>{" "}
                  {validation.ai_analysis?.status === "completed"
                    ? validation.ai_analysis.headline || "Completed"
                    : validation.ai_analysis?.error ||
                      "AI model unavailable. Report analysis cannot be completed."}
                </div>
                <div>
                  <strong>Detected Category:</strong>{" "}
                  {validation.ai_analysis?.category || "Unavailable"}
                </div>
                <div>
                  <strong>AI Confidence:</strong>{" "}
                  {validation.ai_analysis?.confidence !== null &&
                  validation.ai_analysis?.confidence !== undefined
                    ? `${Math.round(validation.ai_analysis.confidence * 100)}%`
                    : "N/A"}
                </div>
                <div>
                  <strong>Estimated Severity &amp; Priority:</strong>{" "}
                  {validation.ai_analysis?.severity || "N/A"} ({validation.priority || "NORMAL"})
                </div>
                <div>
                  <strong>Hazard Classification:</strong>{" "}
                  {validation.ai_analysis?.hazard_classification || "None"}
                </div>
                <div>
                  <strong>Living-Being Check:</strong>{" "}
                  {validation.ai_analysis?.living_being_status || "Clear"}
                </div>
                <div>
                  <strong>Public/Private Location:</strong>{" "}
                  {(validation.location_validation_status || "unknown").replace(/_/g, " ")}
                </div>
                <div>
                  <strong>Duplicate Check:</strong> {dupInfo?.message || "No duplicate found"}
                </div>
              </div>

              {validation.explanation && (
                <p className="small-text" style={{ marginTop: "0.6rem", marginBottom: 0 }}>
                  <strong>Decision Explanation:</strong> {validation.explanation}
                </p>
              )}

              {dupInfo?.existing_report && (
                <div className="duplicate-callout">
                  <p className="small-text" style={{ margin: 0 }}>
                    <strong>Matched Existing Report:</strong>{" "}
                    <code>{dupInfo.existing_report.public_id}</code> (Status:{" "}
                    <StatusBadge status={dupInfo.existing_report.status} />){" "}
                    <Link to={`/track/${dupInfo.existing_report.public_id}`}>
                      View Existing Report
                    </Link>
                  </p>
                  {dupInfo.is_duplicate && dupInfo.allow_override && (
                    <label className="confirm-checkbox">
                      <input
                        type="checkbox"
                        checked={confirmDifferentIssue}
                        onChange={(e) => setConfirmDifferentIssue(e.target.checked)}
                      />
                      <span>
                        I confirm this is a different environmental issue from{" "}
                        {dupInfo.existing_report.public_id}.
                      </span>
                    </label>
                  )}
                </div>
              )}

              {(isRejected || aiUnavailable) && (
                <div style={{ marginTop: "0.65rem" }}>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => runPreSubmissionValidation(photoFile, position)}
                  >
                    Retry AI Validation
                  </button>
                </div>
              )}
            </div>
          )}

          <div className="field">
            <label htmlFor="report-description">3. Description (Optional)</label>
            <textarea
              id="report-description"
              rows="3"
              maxLength={2000}
              placeholder="Describe overflowing bin, blocked access, or landmark details..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
            />
          </div>

          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={!canSubmit || submitting}>
              {submitting ? "Submitting Report..." : "Submit Waste Report"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
