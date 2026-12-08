import { useEffect, useState } from "react";
import { apiRequest, mediaUrl } from "../api/client";
import AIAnalysisNotice from "../components/AIAnalysisNotice";
import AppShell from "../components/AppShell";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import TaskDetailsCard from "../components/TaskDetailsCard";
import { useAuth } from "../context/AuthContext";
import { formatLocalDate, formatLocalDateTime } from "../utils/dateTime";

const SECTION_META = {
  dashboard: {
    title: "System Overview",
    subtitle: "City-wide operational summary across Local Authorities, reports, and accounts.",
    crumb: "Dashboard",
  },
  reports: {
    title: "All Reports",
    subtitle: "Inspect system-wide waste reports, route authorities, assign tasks, and review duplicates.",
    crumb: "All Reports",
  },
  users: {
    title: "Users & Roles",
    subtitle: "Create and manage Administrator, Local Authority, Staff, and Citizen accounts.",
    crumb: "Users & Roles",
  },
  areas_offices: {
    title: "Areas & Offices",
    subtitle: "Configure Local Authority sub-offices and allocate geographic service boundaries.",
    crumb: "Areas & Offices",
  },
  analytics: {
    title: "Analytics & Trends",
    subtitle: "Breakdown of reports by status, priority, waste category, and Local Authority.",
    crumb: "Analytics",
  },
  settings: {
    title: "System Settings & Audit",
    subtitle: "Configure waste-report severity thresholds and review the system audit log.",
    crumb: "System Settings",
  },
};

export default function AdminPage() {
  const { user: currentUser } = useAuth();
  const [activeSection, setActiveSection] = useState("dashboard");
  const [reports, setReports] = useState([]);
  const [selectedTask, setSelectedTask] = useState(null);
  const [adminReviewReason, setAdminReviewReason] = useState("");
  const [duplicates, setDuplicates] = useState([]);
  const [areas, setAreas] = useState([]);
  const [subOffices, setSubOffices] = useState([]);
  const [users, setUsers] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reportFilter, setReportFilter] = useState("");

  const [newOffice, setNewOffice] = useState({ name: "", code: "", contact_email: "", contact_phone: "" });
  const [newUser, setNewUser] = useState({
    name: "",
    email: "",
    password: "",
    role: "collector",
    sub_office_id: "",
    phone: "",
    is_super_admin: false,
  });
  const [newArea, setNewArea] = useState({
    name: "",
    description: "",
    center_lat: "12.9716",
    center_lng: "77.5946",
    radius_meters: "2000",
    sub_office_id: "",
  });
  const [reviewNotes, setReviewNotes] = useState({});
  const [taskCollectorChoice, setTaskCollectorChoice] = useState({});
  const [prioritySettings, setPrioritySettings] = useState(null);

  const loadAll = async () => {
    setLoading(true);
    setError("");
    try {
      const [repRes, dupRes, areaRes, soRes, userRes, logRes, prioRes, analyticsRes] =
        await Promise.all([
          apiRequest("/api/admin/reports"),
          apiRequest("/api/admin/duplicates"),
          apiRequest("/api/admin/areas"),
          apiRequest("/api/admin/sub-offices"),
          apiRequest("/api/admin/users"),
          apiRequest("/api/admin/audit-logs"),
          apiRequest("/api/admin/priority-settings"),
          apiRequest("/api/admin/analytics"),
        ]);
      setReports(repRes.reports || []);
      setDuplicates(dupRes.duplicates || []);
      setAreas(areaRes.areas || []);
      setSubOffices(soRes.sub_offices || []);
      setUsers(userRes.users || []);
      setAuditLogs(logRes.audit_logs || []);
      setPrioritySettings(prioRes.settings || null);
      setAnalytics(analyticsRes || null);
    } catch (err) {
      setError(err.message || "Failed to load admin data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const flashNotice = (msg) => {
    setNotice(msg);
    setError("");
  };

  const handleReportUpdate = async (reportId, payload) => {
    try {
      await apiRequest(`/api/admin/reports/${reportId}`, { method: "PATCH", body: payload });
      flashNotice("Report routing updated.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleAdminAssignCollector = async (reportId) => {
    const collectorId = Number(taskCollectorChoice[reportId]);
    if (!collectorId) {
      setError("Please select a staff collector before assigning.");
      return;
    }
    try {
      await apiRequest(`/api/admin/reports/${reportId}/assign-task`, {
        method: "POST",
        body: { collector_id: collectorId },
      });
      flashNotice("Collection task assigned.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleDuplicateDecision = async (candidateId, decision) => {
    try {
      await apiRequest(`/api/admin/duplicates/${candidateId}/review`, {
        method: "POST",
        body: { decision, note: reviewNotes[candidateId] || "" },
      });
      flashNotice(`Duplicate candidate marked as ${decision.replace("_", " ")}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateSubOffice = async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/admin/sub-offices", { method: "POST", body: newOffice });
      setNewOffice({ name: "", code: "", contact_email: "", contact_phone: "" });
      flashNotice("Local Authority sub-office created.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/admin/users", {
        method: "POST",
        body: {
          ...newUser,
          sub_office_id: newUser.sub_office_id ? Number(newUser.sub_office_id) : null,
        },
      });
      setNewUser({
        name: "",
        email: "",
        password: "",
        role: "collector",
        sub_office_id: "",
        phone: "",
        is_super_admin: false,
      });
      flashNotice("Account created.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleToggleUser = async (user) => {
    try {
      await apiRequest(`/api/admin/users/${user.id}`, {
        method: "PATCH",
        body: { is_active: !user.is_active },
      });
      flashNotice(`Updated account status for ${user.name}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateArea = async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/admin/areas", {
        method: "POST",
        body: {
          name: newArea.name,
          description: newArea.description,
          boundary_type: "circle",
          center_lat: Number(newArea.center_lat),
          center_lng: Number(newArea.center_lng),
          radius_meters: Number(newArea.radius_meters),
          sub_office_id: newArea.sub_office_id ? Number(newArea.sub_office_id) : null,
        },
      });
      setNewArea({
        name: "",
        description: "",
        center_lat: "12.9716",
        center_lng: "77.5946",
        radius_meters: "2000",
        sub_office_id: "",
      });
      flashNotice("Service area created.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleAllocateArea = async (areaId, subOfficeId) => {
    try {
      await apiRequest(`/api/admin/areas/${areaId}`, {
        method: "PATCH",
        body: { sub_office_id: subOfficeId ? Number(subOfficeId) : null },
      });
      flashNotice("Area allocation updated.");
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleSavePrioritySettings = async (e) => {
    e.preventDefault();
    try {
      const res = await apiRequest("/api/admin/priority-settings", {
        method: "PUT",
        body: prioritySettings,
      });
      setPrioritySettings(res.settings);
      flashNotice("Waste-report classification thresholds updated.");
    } catch (err) {
      setError(err.message);
    }
  };

  const handleInspectTask = async (taskId) => {
    try {
      const res = await apiRequest(`/api/admin/tasks/${taskId}`);
      setSelectedTask(res.task);
      setAdminReviewReason("");
    } catch (err) {
      setError(err.message || "Failed to load task details.");
    }
  };

  const handleAdminTaskReview = async (taskId, decision) => {
    const reason = adminReviewReason.trim();
    if (decision === "return" && !reason) {
      setError("A reason or instructions are required when returning a task to staff.");
      return;
    }
    try {
      const res = await apiRequest(`/api/admin/tasks/${taskId}/review`, {
        method: "POST",
        body: { decision, reason },
      });
      setSelectedTask(res.task);
      setAdminReviewReason("");
      flashNotice(`Task #${taskId} ${decision === "approve" ? "approved" : "returned to staff"}.`);
      loadAll();
    } catch (err) {
      setError(err.message);
    }
  };

  const collectors = users.filter((u) => u.role === "collector" && u.is_active);
  const pendingDupCount = duplicates.filter((d) => d.review_status === "pending").length;
  const totals = analytics?.totals || {};
  const resolvedCount =
    totals.completed ??
    reports.filter((r) => r.status === "completed" || r.status === "closed").length;
  const inProgressCount =
    totals.in_progress ??
    reports.filter(
      (r) => !["completed", "closed", "duplicate_confirmed", "rejected"].includes(r.status)
    ).length;

  const filteredReports = reportFilter
    ? reports.filter((r) => r.status === reportFilter)
    : reports;

  const sidebarItems = [
    { key: "dashboard", label: "Dashboard" },
    { key: "reports", label: "All Reports", badge: reports.length },
    { key: "users", label: "Users & Roles", badge: users.length },
    { key: "areas_offices", label: "Areas & Offices", badge: areas.length },
    { key: "analytics", label: "Analytics" },
    { key: "settings", label: "System Settings" },
  ];

  const meta = SECTION_META[activeSection] || SECTION_META.dashboard;

  return (
    <AppShell
      roleLabel="System Administrator"
      pageTitle={meta.title}
      pageSubtitle={meta.subtitle}
      breadcrumbs={["SwachhMitra", "Admin", meta.crumb]}
      sidebarItems={sidebarItems}
      activeKey={activeSection}
      onSelect={setActiveSection}
      headerActions={
        <button type="button" className="btn btn-secondary" onClick={loadAll} disabled={loading}>
          Refresh Data
        </button>
      }
    >
      {notice && (
        <div className="alert-success" role="status">
          {notice}
        </div>
      )}
      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      {loading ? (
        <div className="civic-card">
          <p className="muted">Loading administrative workspace...</p>
        </div>
      ) : (
        <>
          <div className="kpi-grid-5">
            <StatCard label="Total Reports" value={totals.reports ?? reports.length} />
            <StatCard label="Resolved" value={resolvedCount} tone="green" />
            <StatCard label="In Progress" value={inProgressCount} tone="info" />
            <StatCard
              label="Pending Review"
              value={totals.awaiting_review ?? 0}
              hint="Awaiting collection review"
              tone="gold"
            />
            <StatCard label="Total Users" value={totals.total_users ?? users.length} />
          </div>

          {activeSection === "dashboard" && (
            <>
              <section className="civic-card">
                <div className="section-header">
                  <h2>Local Authority Operations Summary</h2>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => setActiveSection("areas_offices")}
                  >
                    Manage Offices &amp; Areas
                  </button>
                </div>
                {(analytics?.by_authority || []).length === 0 ? (
                  <div className="empty-state">No Local Authority offices configured yet.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Local Authority</th>
                          <th>Code</th>
                          <th>Total Reports</th>
                          <th>Active Tasks</th>
                          <th>Pending Review</th>
                          <th>Completed</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(analytics?.by_authority || []).map((row) => (
                          <tr key={row.id}>
                            <td>
                              <strong>{row.name}</strong>
                            </td>
                            <td>
                              <code>{row.code}</code>
                            </td>
                            <td>{row.total_reports}</td>
                            <td>{row.active_tasks}</td>
                            <td>{row.awaiting_review}</td>
                            <td>{row.completed_reports}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <section className="civic-card">
                <div className="section-header">
                  <h2>Recent Reports</h2>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => setActiveSection("reports")}
                  >
                    View All Reports
                  </button>
                </div>
                {reports.length === 0 ? (
                  <div className="empty-state">No reports submitted yet.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Tracking ID</th>
                          <th>Category</th>
                          <th>Area / Authority</th>
                          <th>Priority</th>
                          <th>Submitted</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {reports.slice(0, 8).map((r) => (
                          <tr key={r.id}>
                            <td>
                              <code>{r.public_id}</code>
                            </td>
                            <td>{r.ai_analysis?.category || "Unclassified"}</td>
                            <td>{r.sub_office_name || r.area_name || "Unassigned"}</td>
                            <td>
                              <span
                                className={`badge badge-priority-${(
                                  r.priority || "normal"
                                ).toLowerCase()}`}
                              >
                                {r.priority || "NORMAL"}
                              </span>
                            </td>
                            <td>{formatLocalDate(r.created_at)}</td>
                            <td>
                              <StatusBadge status={r.status} />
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

          {activeSection === "reports" && (
            <>
              <section className="civic-card">
                <div className="section-header">
                  <h2>All Waste Reports ({filteredReports.length})</h2>
                  <select
                    aria-label="Filter reports by status"
                    value={reportFilter}
                    onChange={(e) => setReportFilter(e.target.value)}
                    style={{ width: "auto", minWidth: "180px" }}
                  >
                    <option value="">All statuses</option>
                    <option value="reported">Accepted</option>
                    <option value="pending_verification">Pending Verification</option>
                    <option value="assigned">Assigned</option>
                    <option value="in_progress">In Progress</option>
                    <option value="awaiting_review">Pending Authority Review</option>
                    <option value="returned_to_staff">Returned to Staff</option>
                    <option value="completed">Completed</option>
                    <option value="duplicate_confirmed">Duplicate</option>
                  </select>
                </div>

                {filteredReports.length === 0 ? (
                  <div className="empty-state">No waste reports match this status.</div>
                ) : (
                  <div className="stack-list">
                    {filteredReports.map((report) => {
                      const eligibleCollectors = report.sub_office_id
                        ? collectors.filter((c) => c.sub_office_id === report.sub_office_id)
                        : collectors;
                      const hasActiveTask =
                        report.latest_task &&
                        !["Completed", "Unable to Collect"].includes(report.latest_task.status);
                      const canAssign =
                        !hasActiveTask &&
                        !["completed", "closed", "duplicate_confirmed", "rejected"].includes(
                          report.status
                        );

                      return (
                        <div key={report.id} className="item-card">
                          <div className="item-card-header">
                            <div>
                              <strong>
                                <code>{report.public_id}</code>
                              </strong>{" "}
                              <span
                                className={`badge badge-priority-${(
                                  report.priority || "normal"
                                ).toLowerCase()}`}
                              >
                                {report.priority || "NORMAL"}
                              </span>{" "}
                              <StatusBadge status={report.status} />
                            </div>
                            <span className="small-text muted">
                              {formatLocalDateTime(report.created_at)}
                            </span>
                          </div>
                          <div className="item-card-body">
                            {report.image_url && (
                              <img
                                src={mediaUrl(report.image_url)}
                                alt={report.public_id}
                                className="thumb-small"
                              />
                            )}
                            <div className="item-meta">
                              <p className="small-text">
                                <strong>Location:</strong> {report.latitude.toFixed(5)},{" "}
                                {report.longitude.toFixed(5)}{" "}
                                <span className="muted">({report.location_source || "gps"})</span>{" "}
                                <a
                                  href={`https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=17/${report.latitude}/${report.longitude}`}
                                  target="_blank"
                                  rel="noreferrer"
                                >
                                  Map ↗
                                </a>{" "}
                                | <strong>Area:</strong>{" "}
                                {report.area_name || "Outside configured areas"}
                              </p>
                              <p className="small-text">
                                <strong>Description:</strong> {report.description || "None"}
                              </p>
                              <AIAnalysisNotice ai={report.ai_analysis} report={report} />
                              {report.latest_task && (
                                <p className="small-text">
                                  <strong>Task #{report.latest_task.id}:</strong>{" "}
                                  {report.latest_task.collector_name} ({report.latest_task.status}){" "}
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-small"
                                    onClick={() => handleInspectTask(report.latest_task.id)}
                                  >
                                    Inspect Task
                                  </button>
                                </p>
                              )}
                            </div>
                          </div>

                          <div className="controls-row">
                            <label className="inline-control">
                              Local Authority:
                              <select
                                value={report.sub_office_id || ""}
                                onChange={(e) =>
                                  handleReportUpdate(report.id, {
                                    sub_office_id: e.target.value ? Number(e.target.value) : null,
                                  })
                                }
                              >
                                <option value="">Unassigned</option>
                                {subOffices.map((so) => (
                                  <option key={so.id} value={so.id}>
                                    {so.name}
                                  </option>
                                ))}
                              </select>
                            </label>

                            {canAssign && (
                              <div className="inline-control">
                                <select
                                  aria-label={`Assign collector for ${report.public_id}`}
                                  value={taskCollectorChoice[report.id] || ""}
                                  onChange={(e) =>
                                    setTaskCollectorChoice({
                                      ...taskCollectorChoice,
                                      [report.id]: e.target.value,
                                    })
                                  }
                                >
                                  <option value="">Select staff...</option>
                                  {eligibleCollectors.map((c) => (
                                    <option key={c.id} value={c.id}>
                                      {c.name} ({c.sub_office_name || "No authority"})
                                    </option>
                                  ))}
                                </select>
                                <button
                                  type="button"
                                  className="btn btn-primary btn-small"
                                  onClick={() => handleAdminAssignCollector(report.id)}
                                >
                                  Assign Task
                                </button>
                              </div>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="civic-card">
                <h2>Duplicate Candidate Review ({pendingDupCount} pending)</h2>
                {duplicates.length === 0 ? (
                  <div className="empty-state">No duplicate candidates flagged yet.</div>
                ) : (
                  <div className="stack-list">
                    {duplicates.map((dup) => (
                      <div key={dup.id} className="item-card">
                        <div className="item-card-header">
                          <strong>
                            Match #{dup.id}: {dup.report?.public_id} ↔{" "}
                            {dup.candidate_report?.public_id}
                          </strong>
                          <StatusBadge status={dup.review_status} />
                        </div>
                        <p className="small-text">
                          <strong>Distance:</strong> {dup.distance_meters} m |{" "}
                          <strong>Visual Similarity:</strong>{" "}
                          {dup.image_similarity !== null
                            ? `${Math.round(dup.image_similarity * 100)}%`
                            : "Unavailable"}
                        </p>
                        <div className="dup-pair-grid">
                          <div className="dup-box">
                            <strong>New Report ({dup.report?.public_id})</strong>
                            {dup.report?.image_url && (
                              <img
                                src={mediaUrl(dup.report.image_url)}
                                alt={dup.report.public_id}
                                className="thumb-small"
                              />
                            )}
                            <p className="small-text">{dup.report?.description || "No description"}</p>
                          </div>
                          <div className="dup-box">
                            <strong>Existing Report ({dup.candidate_report?.public_id})</strong>
                            {dup.candidate_report?.image_url && (
                              <img
                                src={mediaUrl(dup.candidate_report.image_url)}
                                alt={dup.candidate_report.public_id}
                                className="thumb-small"
                              />
                            )}
                            <p className="small-text">
                              {dup.candidate_report?.description || "No description"}
                            </p>
                          </div>
                        </div>
                        {dup.review_status === "pending" ? (
                          <div className="controls-row">
                            <input
                              type="text"
                              placeholder="Optional review note"
                              value={reviewNotes[dup.id] || ""}
                              onChange={(e) =>
                                setReviewNotes({ ...reviewNotes, [dup.id]: e.target.value })
                              }
                            />
                            <button
                              type="button"
                              className="btn btn-primary"
                              onClick={() => handleDuplicateDecision(dup.id, "confirmed_duplicate")}
                            >
                              Confirm Duplicate
                            </button>
                            <button
                              type="button"
                              className="btn btn-secondary"
                              onClick={() => handleDuplicateDecision(dup.id, "dismissed")}
                            >
                              Dismiss (Not Duplicate)
                            </button>
                          </div>
                        ) : (
                          <p className="small-text muted">
                            Reviewed by {dup.reviewed_by_name || "Admin"}{" "}
                            {dup.review_note ? `— "${dup.review_note}"` : ""}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </>
          )}

          {activeSection === "users" && (
            <div className="two-col-grid">
              <section className="civic-card">
                <h2>Registered Accounts ({users.length})</h2>
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Name</th>
                        <th>Email</th>
                        <th>Role</th>
                        <th>Authority</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {users.map((u) => (
                        <tr key={u.id}>
                          <td>
                            <strong>{u.name}</strong>
                          </td>
                          <td>{u.email}</td>
                          <td>
                            {u.role}
                            {u.is_super_admin ? " (Super)" : ""}
                          </td>
                          <td>{u.sub_office_name || "—"}</td>
                          <td>
                            <span
                              className={`badge ${
                                u.is_active ? "badge-completed" : "badge-rejected"
                              }`}
                            >
                              {u.is_active ? "Active" : "Inactive"}
                            </span>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-secondary btn-small"
                              onClick={() => handleToggleUser(u)}
                            >
                              {u.is_active ? "Deactivate" : "Activate"}
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>

              <form onSubmit={handleCreateUser} className="civic-card form-stack">
                <h2>Create Account</h2>
                <div className="field">
                  <label htmlFor="u-name">Full Name</label>
                  <input
                    id="u-name"
                    type="text"
                    value={newUser.name}
                    onChange={(e) => setNewUser({ ...newUser, name: e.target.value })}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="u-email">Email</label>
                  <input
                    id="u-email"
                    type="email"
                    value={newUser.email}
                    onChange={(e) => setNewUser({ ...newUser, email: e.target.value })}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="u-pass">Password (min 8 characters)</label>
                  <input
                    id="u-pass"
                    type="password"
                    minLength={8}
                    value={newUser.password}
                    onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="u-role">Role</label>
                  <select
                    id="u-role"
                    value={newUser.role}
                    onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                  >
                    <option value="collector">Staff (Collector)</option>
                    <option value="sub_office">Local Authority Manager</option>
                    {currentUser?.is_super_admin && <option value="admin">Admin</option>}
                  </select>
                </div>
                {(newUser.role === "collector" || newUser.role === "sub_office") && (
                  <div className="field">
                    <label htmlFor="u-so">Local Authority</label>
                    <select
                      id="u-so"
                      value={newUser.sub_office_id}
                      onChange={(e) => setNewUser({ ...newUser, sub_office_id: e.target.value })}
                      required
                    >
                      <option value="">Select Local Authority...</option>
                      {subOffices.map((so) => (
                        <option key={so.id} value={so.id}>
                          {so.name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                <button type="submit" className="btn btn-primary">
                  Create Account
                </button>
              </form>
            </div>
          )}

          {activeSection === "areas_offices" && (
            <div className="page-stack">
              <div className="two-col-grid">
                <section className="civic-card">
                  <h2>Configured Service Areas ({areas.length})</h2>
                  <div className="stack-list">
                    {areas.map((area) => (
                      <div key={area.id} className="item-card">
                        <strong>{area.name}</strong>
                        <p className="small-text muted">
                          Type: {area.boundary_type}{" "}
                          {area.boundary_type === "circle" &&
                            `(${area.center_lat}, ${area.center_lng}, r=${area.radius_meters} m)`}
                        </p>
                        <label className="inline-control">
                          Allocated Local Authority:
                          <select
                            value={area.sub_office_id || ""}
                            onChange={(e) => handleAllocateArea(area.id, e.target.value)}
                          >
                            <option value="">Unallocated</option>
                            {subOffices.map((so) => (
                              <option key={so.id} value={so.id}>
                                {so.name}
                              </option>
                            ))}
                          </select>
                        </label>
                      </div>
                    ))}
                  </div>
                </section>

                <form onSubmit={handleCreateArea} className="civic-card form-stack">
                  <h2>Create Service Area</h2>
                  <div className="field">
                    <label htmlFor="area-name">Area Name</label>
                    <input
                      id="area-name"
                      type="text"
                      value={newArea.name}
                      onChange={(e) => setNewArea({ ...newArea, name: e.target.value })}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="area-desc">Description</label>
                    <input
                      id="area-desc"
                      type="text"
                      value={newArea.description}
                      onChange={(e) => setNewArea({ ...newArea, description: e.target.value })}
                    />
                  </div>
                  <div className="coord-inputs">
                    <div className="field">
                      <label htmlFor="area-lat">Center Latitude</label>
                      <input
                        id="area-lat"
                        type="number"
                        step="any"
                        value={newArea.center_lat}
                        onChange={(e) => setNewArea({ ...newArea, center_lat: e.target.value })}
                        required
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="area-lng">Center Longitude</label>
                      <input
                        id="area-lng"
                        type="number"
                        step="any"
                        value={newArea.center_lng}
                        onChange={(e) => setNewArea({ ...newArea, center_lng: e.target.value })}
                        required
                      />
                    </div>
                  </div>
                  <div className="field">
                    <label htmlFor="area-rad">Radius (meters)</label>
                    <input
                      id="area-rad"
                      type="number"
                      min="50"
                      value={newArea.radius_meters}
                      onChange={(e) => setNewArea({ ...newArea, radius_meters: e.target.value })}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="area-so">Allocate to Local Authority</label>
                    <select
                      id="area-so"
                      value={newArea.sub_office_id}
                      onChange={(e) => setNewArea({ ...newArea, sub_office_id: e.target.value })}
                    >
                      <option value="">Unallocated</option>
                      {subOffices.map((so) => (
                        <option key={so.id} value={so.id}>
                          {so.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <button type="submit" className="btn btn-primary">
                    Create Area
                  </button>
                </form>
              </div>

              <div className="two-col-grid">
                <section className="civic-card">
                  <h2>Local Authority Offices ({subOffices.length})</h2>
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Office Name</th>
                          <th>Code</th>
                          <th>Contact</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {subOffices.map((so) => (
                          <tr key={so.id}>
                            <td>
                              <strong>{so.name}</strong>
                            </td>
                            <td>
                              <code>{so.code}</code>
                            </td>
                            <td>{so.contact_email || so.contact_phone || "—"}</td>
                            <td>
                              <span
                                className={`badge ${
                                  so.is_active ? "badge-completed" : "badge-rejected"
                                }`}
                              >
                                {so.is_active ? "Active" : "Inactive"}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>

                <form onSubmit={handleCreateSubOffice} className="civic-card form-stack">
                  <h2>Add Local Authority Office</h2>
                  <div className="field">
                    <label htmlFor="so-name">Office Name</label>
                    <input
                      id="so-name"
                      type="text"
                      value={newOffice.name}
                      onChange={(e) => setNewOffice({ ...newOffice, name: e.target.value })}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="so-code">Office Code</label>
                    <input
                      id="so-code"
                      type="text"
                      placeholder="e.g. SO-EAST"
                      value={newOffice.code}
                      onChange={(e) => setNewOffice({ ...newOffice, code: e.target.value })}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="so-email">Contact Email</label>
                    <input
                      id="so-email"
                      type="email"
                      value={newOffice.contact_email}
                      onChange={(e) =>
                        setNewOffice({ ...newOffice, contact_email: e.target.value })
                      }
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="so-phone">Contact Phone</label>
                    <input
                      id="so-phone"
                      type="text"
                      value={newOffice.contact_phone}
                      onChange={(e) =>
                        setNewOffice({ ...newOffice, contact_phone: e.target.value })
                      }
                    />
                  </div>
                  <button type="submit" className="btn btn-primary">
                    Create Local Authority
                  </button>
                </form>
              </div>
            </div>
          )}

          {activeSection === "analytics" && analytics && (
            <div className="page-stack">
              <div className="kpi-grid">
                <StatCard
                  label="Authority Approved"
                  value={totals.manual_review_approved || 0}
                  tone="green"
                />
                <StatCard
                  label="Returned to Staff"
                  value={totals.returned_to_staff || 0}
                  tone="gold"
                />
                <StatCard
                  label="Active Critical Alerts"
                  value={totals.critical_active || 0}
                  tone="danger"
                />
                <StatCard
                  label="Confirmed Duplicates"
                  value={totals.duplicates_confirmed || 0}
                />
              </div>

              <div className="equal-two-col">
                <section className="civic-card">
                  <h2>Reports by Status</h2>
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Status</th>
                          <th>Count</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(analytics.by_status || {}).map(([k, v]) => (
                          <tr key={k}>
                            <td>
                              <StatusBadge status={k} />
                            </td>
                            <td>
                              <strong>{v}</strong>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>

                <section className="civic-card">
                  <h2>Reports by Priority &amp; Category</h2>
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Classification</th>
                          <th>Count</th>
                        </tr>
                      </thead>
                      <tbody>
                        {Object.entries(analytics.by_priority || {}).map(([k, v]) => (
                          <tr key={`prio-${k}`}>
                            <td>Priority: {k}</td>
                            <td>
                              <strong>{v}</strong>
                            </td>
                          </tr>
                        ))}
                        {Object.entries(analytics.by_category || {}).map(([k, v]) => (
                          <tr key={`cat-${k}`}>
                            <td>{k}</td>
                            <td>
                              <strong>{v}</strong>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              </div>
            </div>
          )}

          {activeSection === "settings" && (
            <div className="page-stack">
              {prioritySettings && (
                <form onSubmit={handleSavePrioritySettings} className="civic-card form-stack">
                  <h2>Waste-Report Classification &amp; Priority Thresholds</h2>
                  <div className="coord-inputs">
                    <div className="field">
                      <label htmlFor="p-crit">Critical Hazard Confidence Threshold</label>
                      <input
                        id="p-crit"
                        type="number"
                        step="0.01"
                        min="0.05"
                        max="0.99"
                        value={prioritySettings.critical_confidence_threshold}
                        onChange={(e) =>
                          setPrioritySettings({
                            ...prioritySettings,
                            critical_confidence_threshold: Number(e.target.value),
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="p-high">High Hazard Confidence Threshold</label>
                      <input
                        id="p-high"
                        type="number"
                        step="0.01"
                        min="0.05"
                        max="0.99"
                        value={prioritySettings.high_confidence_threshold}
                        onChange={(e) =>
                          setPrioritySettings({
                            ...prioritySettings,
                            high_confidence_threshold: Number(e.target.value),
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="p-min">Minimum Classification Confidence</label>
                      <input
                        id="p-min"
                        type="number"
                        step="0.01"
                        min="0.05"
                        max="0.99"
                        value={prioritySettings.min_confidence_threshold}
                        onChange={(e) =>
                          setPrioritySettings({
                            ...prioritySettings,
                            min_confidence_threshold: Number(e.target.value),
                          })
                        }
                      />
                    </div>
                    <div className="field">
                      <label htmlFor="p-person">Person Primary Area Ratio Threshold</label>
                      <input
                        id="p-person"
                        type="number"
                        step="0.01"
                        min="0.05"
                        max="0.95"
                        value={prioritySettings.person_primary_area_threshold}
                        onChange={(e) =>
                          setPrioritySettings({
                            ...prioritySettings,
                            person_primary_area_threshold: Number(e.target.value),
                          })
                        }
                      />
                    </div>
                  </div>
                  <div>
                    <button type="submit" className="btn btn-primary">
                      Save Thresholds
                    </button>
                  </div>
                </form>
              )}

              <section className="civic-card">
                <h2>System Audit Log</h2>
                {auditLogs.length === 0 ? (
                  <div className="empty-state">No audit logs recorded yet.</div>
                ) : (
                  <div className="stack-list">
                    {auditLogs.map((log) => (
                      <div key={log.id} className="item-card small-text">
                        <strong>{log.action}</strong> on {log.entity_type} ({log.entity_id}) by{" "}
                        <strong>{log.user_name}</strong> —{" "}
                        <span className="muted">{formatLocalDateTime(log.created_at)}</span>
                        {log.details && (
                          <pre className="audit-details">
                            {typeof log.details === "string"
                              ? log.details
                              : JSON.stringify(log.details)}
                          </pre>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          )}

          {selectedTask && (
            <section className="civic-card">
              <div className="section-header">
                <h2>Admin Task Inspection &amp; Review</h2>
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={() => setSelectedTask(null)}
                >
                  Close Details
                </button>
              </div>
              <TaskDetailsCard task={selectedTask}>
                {selectedTask.status === "Awaiting Local Authority Review" && (
                  <div className="controls-row" style={{ marginTop: "0.85rem" }}>
                    <input
                      type="text"
                      aria-label="Admin review reason or instructions"
                      placeholder="Review note (required when returning to staff)"
                      value={adminReviewReason}
                      onChange={(e) => setAdminReviewReason(e.target.value)}
                    />
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => handleAdminTaskReview(selectedTask.id, "approve")}
                    >
                      Approve Completion
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => handleAdminTaskReview(selectedTask.id, "return")}
                    >
                      Return to Staff
                    </button>
                  </div>
                )}
              </TaskDetailsCard>
            </section>
          )}
        </>
      )}
    </AppShell>
  );
}
