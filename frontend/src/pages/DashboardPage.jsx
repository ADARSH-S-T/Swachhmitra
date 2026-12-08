import { useEffect, useState } from "react";
import { apiRequest, mediaUrl } from "../api/client";
import AIAnalysisNotice from "../components/AIAnalysisNotice";
import ReportFilters from "../components/ReportFilters";
import ReportsMap from "../components/ReportsMap";
import StatusBadge from "../components/StatusBadge";
import { formatLocalDate, formatLocalDateTime, getTzOffsetMinutes } from "../utils/dateTime";

const INITIAL_FILTERS = {
  search: "",
  status: "",
  area_id: "",
  sub_office_id: "",
  date_from: "",
  date_to: "",
};

export default function DashboardPage() {
  const [filters, setFilters] = useState(INITIAL_FILTERS);
  const [options, setOptions] = useState({ statuses: [], areas: [], sub_offices: [] });
  const [reports, setReports] = useState([]);
  const [selectedReport, setSelectedReport] = useState(null);
  const [viewMode, setViewMode] = useState("split");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiRequest("/api/public/filters")
      .then((data) => setOptions(data))
      .catch(() => {
        // Non-fatal: filters still work with defaults
      });
  }, []);

  useEffect(() => {
    const params = new URLSearchParams();
    Object.entries(filters).forEach(([key, val]) => {
      if (val) params.set(key, val);
    });
    if (filters.date_from || filters.date_to) {
      params.set("tz_offset_minutes", String(getTzOffsetMinutes()));
    }

    setLoading(true);
    setError("");
    apiRequest(`/api/public/reports?${params.toString()}`)
      .then((data) => {
        const list = data.reports || [];
        setReports(list);
        setSelectedReport((prev) => {
          if (!prev) return list[0] || null;
          return list.find((item) => item.id === prev.id) || list[0] || null;
        });
      })
      .catch((err) => {
        setError(err.message || "Failed to load reports.");
      })
      .finally(() => setLoading(false));
  }, [filters]);

  return (
    <div className="page-stack">
      <section className="card">
        <div className="section-header">
          <div>
            <h1>Public Reports Map &amp; Dashboard</h1>
            <p className="muted small-text">
              View active community waste reports, filter by status or area, and inspect details.
              Private submitter information is never exposed.
            </p>
          </div>
          <div className="view-toggle" role="group" aria-label="Dashboard layout">
            <button
              type="button"
              className={`btn ${viewMode === "split" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setViewMode("split")}
            >
              Map + List
            </button>
            <button
              type="button"
              className={`btn ${viewMode === "map" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setViewMode("map")}
            >
              Map Only
            </button>
            <button
              type="button"
              className={`btn ${viewMode === "list" ? "btn-primary" : "btn-secondary"}`}
              onClick={() => setViewMode("list")}
            >
              List Only
            </button>
          </div>
        </div>

        <ReportFilters
          filters={filters}
          options={options}
          onChange={setFilters}
          onReset={() => setFilters(INITIAL_FILTERS)}
        />

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        {loading ? (
          <p className="muted">Loading reports...</p>
        ) : reports.length === 0 ? (
          <div className="empty-state">
            <p>No waste reports match your current filters.</p>
          </div>
        ) : (
          <div className={`dashboard-grid view-${viewMode}`}>
            {viewMode !== "list" && (
              <div className="dashboard-map-pane">
                <ReportsMap
                  reports={reports}
                  selectedReport={selectedReport}
                  onSelect={setSelectedReport}
                />
              </div>
            )}

            {viewMode !== "map" && (
              <div className="dashboard-list-pane">
                <p className="muted small-text">
                  Showing {reports.length} report{reports.length === 1 ? "" : "s"}
                </p>
                <div className="report-list">
                  {reports.map((report) => (
                    <button
                      type="button"
                      key={report.id}
                      className={`report-list-item ${
                        selectedReport?.id === report.id ? "selected" : ""
                      }`}
                      onClick={() => setSelectedReport(report)}
                    >
                      <div className="report-list-top">
                        <strong>{report.public_id}</strong>
                        <StatusBadge status={report.status} />
                      </div>
                      <div className="small-text muted">
                        {report.area_name || "Unassigned Area"} •{" "}
                        {formatLocalDate(report.created_at)}
                      </div>
                      {report.description && (
                        <div className="small-text line-clamp">{report.description}</div>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {selectedReport && (
          <div className="report-detail-card">
            <div className="detail-header">
              <h2>Selected Report: {selectedReport.public_id}</h2>
              <div>
                <span className={`badge badge-priority-${(selectedReport.priority || "normal").toLowerCase()}`}>
                  {selectedReport.priority || "NORMAL"}
                </span>{" "}
                <StatusBadge status={selectedReport.status} />
              </div>
            </div>
            <div className="detail-grid">
              {selectedReport.image_url && (
                <div className="detail-media">
                  <img
                    src={mediaUrl(selectedReport.image_url)}
                    alt={`Report ${selectedReport.public_id}`}
                    className="report-photo"
                  />
                </div>
              )}
              <div className="detail-meta">
                <p>
                  <strong>Submitted:</strong>{" "}
                  {formatLocalDateTime(selectedReport.created_at)}
                </p>
                {selectedReport.completed_at && (
                  <p>
                    <strong>Completed:</strong>{" "}
                    {formatLocalDateTime(selectedReport.completed_at)}
                  </p>
                )}
                <p>
                  <strong>Coordinates:</strong> {selectedReport.latitude.toFixed(6)},{" "}
                  {selectedReport.longitude.toFixed(6)}{" "}
                  <span className="muted">({selectedReport.location_source || "gps"})</span>
                </p>
                <p>
                  <strong>Area:</strong> {selectedReport.area_name || "Unassigned"}
                </p>
                <p>
                  <strong>Sub-Office:</strong> {selectedReport.sub_office_name || "Unassigned"}
                </p>
                <p>
                  <strong>Review State:</strong> {selectedReport.review_state}
                </p>
                <p>
                  <strong>Description:</strong>{" "}
                  {selectedReport.description || "No description provided."}
                </p>
                <AIAnalysisNotice ai={selectedReport.ai_analysis} report={selectedReport} />
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
