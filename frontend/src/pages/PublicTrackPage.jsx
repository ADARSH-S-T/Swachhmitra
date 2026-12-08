import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiRequest } from "../api/client";
import ReportProgressTracker from "../components/ReportProgressTracker";

export default function PublicTrackPage() {
  const { publicId } = useParams();
  const navigate = useNavigate();

  const [queryId, setQueryId] = useState(publicId || "");
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const fetchReport = async (idToFetch) => {
    const cleaned = (idToFetch || "").trim().toUpperCase();
    if (!cleaned) {
      setError("Please enter a Report ID (for example, WR-1A2B3C4D).");
      setReport(null);
      return;
    }

    setLoading(true);
    setError("");
    try {
      const data = await apiRequest(`/api/public/reports/${encodeURIComponent(cleaned)}`);
      setReport(data.report);
    } catch (err) {
      setReport(null);
      setError(err.message || "Could not find report.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (publicId) {
      setQueryId(publicId);
      fetchReport(publicId);
    }
  }, [publicId]);

  const handleSubmit = (event) => {
    event.preventDefault();
    const cleaned = queryId.trim().toUpperCase();
    if (!cleaned) {
      setError("Please enter a Report ID.");
      return;
    }
    navigate(`/track/${encodeURIComponent(cleaned)}`);
  };

  return (
    <div className="page-stack">
      <section className="civic-card track-section-card">
        <div className="track-toolbar">
          <div>
            <h1>Track Report Progress</h1>
            <p className="muted small-text" style={{ margin: "0.2rem 0 0" }}>
              Enter your public Tracking ID to inspect current cleanup stage, assigned authority,
              and verification history.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="track-search-bar">
          <div className="track-search-field">
            <label htmlFor="track-id-input" className="sr-only">
              Report ID
            </label>
            <input
              id="track-id-input"
              type="text"
              placeholder="e.g. WR-1A2B3C4D"
              value={queryId}
              onChange={(e) => setQueryId(e.target.value)}
            />
          </div>
          <div className="track-search-actions">
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Checking..." : "Check Status"}
            </button>
          </div>
        </form>

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        {report && <ReportProgressTracker report={report} />}
      </section>
    </div>
  );
}
