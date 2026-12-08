export default function AIAnalysisNotice({ ai, report }) {
  if (!ai || ai.status === "unavailable") {
    return (
      <div className="ai-box ai-unavailable">
        <strong>AI Analysis:</strong> AI model unavailable. Report analysis cannot be completed.
        {ai?.error ? <div className="small-text">{ai.error}</div> : null}
      </div>
    );
  }

  if (ai.status === "pending") {
    return (
      <div className="ai-box ai-unavailable">
        <strong>AI Analysis:</strong> Pending processing.
      </div>
    );
  }

  if (ai.status === "failed") {
    return (
      <div className="ai-box ai-failed">
        <strong>AI Analysis:</strong> Failed ({ai.error || "analysis error"}).
      </div>
    );
  }

  const hasConfidence =
    !ai.is_placeholder && ai.confidence !== null && ai.confidence !== undefined;
  const isRejected = report?.eligibility_status === "rejected";
  const isPendingVerify =
    report?.eligibility_status === "pending_verification" ||
    report?.verification_status === "urgent_verification_required" ||
    report?.verification_status === "pending_human_verification";

  const boxClass = ai.is_placeholder
    ? "ai-placeholder"
    : isRejected
      ? "ai-failed"
      : isPendingVerify
        ? "ai-placeholder"
        : "ai-real";

  return (
    <div className={`ai-box ${boxClass}`}>
      <div className="ai-header-row">
        <strong>AI Analysis</strong>
        <span className="badge">
          {ai.is_placeholder
            ? "Demo Placeholder (Not Real AI)"
            : ai.model_version
              ? `${ai.model_name} (${ai.model_version})`
              : ai.model_name || "Environmental Vision Pipeline"}
        </span>
      </div>

      {ai.category && (
        <div className="small-text">
          <strong>Category:</strong> {ai.category}
        </div>
      )}
      {ai.fill_level && (
        <div className="small-text">
          <strong>Bin Condition:</strong> {ai.fill_level}
        </div>
      )}
      {hasConfidence && (
        <div className="small-text">
          <strong>Confidence:</strong> {Math.round(ai.confidence * 100)}%
        </div>
      )}
      {ai.severity && (
        <div className="small-text">
          <strong>Severity / Priority:</strong> {ai.severity} ({report?.priority || "NORMAL"})
        </div>
      )}
      {ai.hazard_classification && (
        <div className="small-text">
          <strong>Hazard Assessment:</strong> {ai.hazard_classification}
        </div>
      )}
      {ai.living_being_status && (
        <div className="small-text">
          <strong>Living-Being Check:</strong> {ai.living_being_status}
        </div>
      )}
      {report?.location_validation_status && (
        <div className="small-text">
          <strong>Location Validation:</strong> {report.location_validation_status.replace(/_/g, " ")}
        </div>
      )}
      {(ai.explanation || ai.summary) && (
        <div className="small-text">{ai.explanation || ai.summary}</div>
      )}
    </div>
  );
}
