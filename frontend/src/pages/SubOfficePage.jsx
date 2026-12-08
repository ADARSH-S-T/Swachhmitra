import { useEffect, useState } from "react";
import { apiRequest, mediaUrl } from "../api/client";
import AIAnalysisNotice from "../components/AIAnalysisNotice";
import AppShell from "../components/AppShell";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import TaskDetailsCard from "../components/TaskDetailsCard";
import { formatLocalDate, formatLocalDateTime } from "../utils/dateTime";

const SECTION_META = {
  dashboard: {
    title: "Local Authority Dashboard",
    subtitle: "Operational summary, pending collection reviews, and staff workload for your authority.",
    crumb: "Dashboard",
  },
  reports: {
    title: "Area Reports",
    subtitle: "Filter and inspect all waste reports routed to your allocated service areas.",
    crumb: "Reports",
  },
  assignment: {
    title: "Task Assignment",
    subtitle: "Assign unassigned reports and reassign active tasks among your field staff.",
    crumb: "Task Assignment",
  },
  review: {
    title: "Collection Review",
    subtitle: "Manually verify field collection photos before approving completion or returning to staff.",
    crumb: "Collection Review",
  },
  completed: {
    title: "Completed Tasks",
    subtitle: "Verified cleanups approved by your Local Authority.",
    crumb: "Completed Tasks",
  },
  staff: {
    title: "Staff Management",
    subtitle: "Create and manage field staff accounts under your Local Authority.",
    crumb: "Staff Management",
  },
  areas: {
    title: "Area Management",
    subtitle: "Service areas allocated to your Local Authority office.",
    crumb: "Area Management",
  },
};

export default function SubOfficePage() {
  const [activeSection, setActiveSection] = useState("dashboard");
  const [overview, setOverview] = useState(null);
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [filters, setFilters] = useState({
    status: "",
    area_id: "",
    priority: "",
    staff_id: "",
  });

  const [assignState, setAssignState] = useState({});
  const [reassignState, setReassignState] = useState({});
  const [reviewReasons, setReviewReasons] = useState({});
  const [newStaff, setNewStaff] = useState({ name: "", email: "", password: "", phone: "" });

  const loadOverview = async () => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest("/api/suboffice/overview");
      setOverview(data);
    } catch (err) {
      setError(err.message || "Failed to load Local Authority operations.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  const flashNotice = (msg) => {
    setNotice(msg);
    setError("");
  };

  const handleAssign = async (reportId) => {
    const selection = assignState[reportId] || {};
    if (!selection.collector_id) {
      setError("Please select a staff member before assigning.");
      return;
    }
    try {
      await apiRequest("/api/suboffice/tasks", {
        method: "POST",
        body: {
          report_id: reportId,
          collector_id: Number(selection.collector_id),
          assignment_notes: selection.notes || "",
        },
      });
      flashNotice("Collection task assigned to field staff.");
      loadOverview();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleReassign = async (taskId) => {
    const collectorId = Number(reassignState[taskId]);
    if (!collectorId) {
      setError("Please choose a staff member for reassignment.");
      return;
    }
    try {
      await apiRequest(`/api/suboffice/tasks/${taskId}/reassign`, {
        method: "PATCH",
        body: { collector_id: collectorId },
      });
      flashNotice(`Task #${taskId} reassigned.`);
      loadOverview();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleManualReview = async (taskId, decision) => {
    const reason = (reviewReasons[taskId] || "").trim();
    if (decision === "return" && !reason) {
      setError("A reason or instructions are required when returning a task to staff.");
      return;
    }
    try {
      await apiRequest(`/api/suboffice/tasks/${taskId}/review`, {
        method: "POST",
        body: { decision, reason },
      });
      flashNotice(
        decision === "approve"
          ? `Task #${taskId} approved and marked Completed.`
          : `Task #${taskId} returned to staff with instructions.`
      );
      setReviewReasons((prev) => ({ ...prev, [taskId]: "" }));
      loadOverview();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleCreateStaff = async (e) => {
    e.preventDefault();
    try {
      await apiRequest("/api/suboffice/staff", {
        method: "POST",
        body: newStaff,
      });
      setNewStaff({ name: "", email: "", password: "", phone: "" });
      flashNotice("Staff account created under your Local Authority.");
      loadOverview();
    } catch (err) {
      setError(err.message);
    }
  };

  const handleToggleStaff = async (staffMember) => {
    try {
      await apiRequest(`/api/suboffice/staff/${staffMember.id}`, {
        method: "PATCH",
        body: { is_active: !staffMember.is_active },
      });
      flashNotice(`Updated account status for ${staffMember.name}.`);
      loadOverview();
    } catch (err) {
      setError(err.message);
    }
  };

  const collectors = overview?.collectors || [];
  const staffList = overview?.staff || collectors;
  const reports = overview?.reports || [];
  const tasks = overview?.tasks || [];
  const areas = overview?.areas || [];
  const awaitingReviewTasks = overview?.awaiting_review_tasks || [];
  const completedTasks = overview?.completed_tasks || [];
  const selectedTask = tasks.find((t) => t.id === selectedTaskId) || null;

  const highPriorityCount = reports.filter(
    (r) =>
      (r.priority === "CRITICAL" || r.priority === "HIGH") &&
      !["completed", "closed", "duplicate_confirmed", "rejected"].includes(r.status)
  ).length;
  const assignedActiveCount = tasks.filter((t) =>
    ["Assigned", "In Progress", "Returned to Staff"].includes(t.status)
  ).length;

  const filteredReports = reports.filter((rep) => {
    if (filters.status && rep.status !== filters.status) return false;
    if (filters.area_id && String(rep.area_id || "") !== filters.area_id) return false;
    if (filters.priority && (rep.priority || "NORMAL") !== filters.priority) return false;
    if (filters.staff_id && String(rep.latest_task?.collector_id || "") !== filters.staff_id) {
      return false;
    }
    return true;
  });

  const filteredTasks = tasks.filter((t) => {
    if (filters.status && t.status !== filters.status) return false;
    if (filters.area_id && String(t.report?.area_id || "") !== filters.area_id) return false;
    if (filters.priority && (t.report?.priority || "NORMAL") !== filters.priority) return false;
    if (filters.staff_id && String(t.collector_id || "") !== filters.staff_id) return false;
    return true;
  });

  const unassignedReports = filteredReports.filter((rep) => {
    const hasActiveTask =
      rep.latest_task && !["Completed", "Unable to Collect"].includes(rep.latest_task.status);
    return (
      !hasActiveTask &&
      !["completed", "closed", "duplicate_confirmed", "rejected"].includes(rep.status)
    );
  });

  const renderFilterBar = (isTaskStatuses = false) => (
    <div className="filters-bar" role="region" aria-label="Authority filters">
      <div className="field">
        <label htmlFor="so-filter-status">Status</label>
        <select
          id="so-filter-status"
          value={filters.status}
          onChange={(e) => setFilters({ ...filters, status: e.target.value })}
        >
          <option value="">All statuses</option>
          {isTaskStatuses ? (
            <>
              <option value="Assigned">Assigned</option>
              <option value="In Progress">In Progress</option>
              <option value="Awaiting Local Authority Review">Pending Authority Review</option>
              <option value="Returned to Staff">Returned to Staff</option>
              <option value="Completed">Completed</option>
            </>
          ) : (
            <>
              <option value="reported">Accepted</option>
              <option value="pending_verification">Pending Verification</option>
              <option value="assigned">Assigned</option>
              <option value="in_progress">In Progress</option>
              <option value="awaiting_review">Pending Authority Review</option>
              <option value="returned_to_staff">Returned to Staff</option>
              <option value="completed">Completed</option>
            </>
          )}
        </select>
      </div>

      <div className="field">
        <label htmlFor="so-filter-area">Area</label>
        <select
          id="so-filter-area"
          value={filters.area_id}
          onChange={(e) => setFilters({ ...filters, area_id: e.target.value })}
        >
          <option value="">All allocated areas</option>
          {areas.map((a) => (
            <option key={a.id} value={String(a.id)}>
              {a.name}
            </option>
          ))}
        </select>
      </div>

      <div className="field">
        <label htmlFor="so-filter-priority">Priority</label>
        <select
          id="so-filter-priority"
          value={filters.priority}
          onChange={(e) => setFilters({ ...filters, priority: e.target.value })}
        >
          <option value="">All priorities</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="NORMAL">NORMAL</option>
        </select>
      </div>

      <div className="field">
        <label htmlFor="so-filter-staff">Staff</label>
        <select
          id="so-filter-staff"
          value={filters.staff_id}
          onChange={(e) => setFilters({ ...filters, staff_id: e.target.value })}
        >
          <option value="">All staff</option>
          {staffList.map((s) => (
            <option key={s.id} value={String(s.id)}>
              {s.name}
            </option>
          ))}
        </select>
      </div>

      <div className="filter-actions">
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => setFilters({ status: "", area_id: "", priority: "", staff_id: "" })}
        >
          Reset
        </button>
      </div>
    </div>
  );

  const renderManualReviewCard = (task) => {
    const latestSubmission =
      task.photo_attempts && task.photo_attempts.length > 0
        ? task.photo_attempts[task.photo_attempts.length - 1]
        : null;
    const submittedPhotoUrl = latestSubmission?.photo_url || task.completion_photo_url;

    return (
      <div key={task.id} className="item-card">
        <div className="item-card-header">
          <div>
            <strong>
              Task #{task.id} — <code>{task.report_public_id || task.report?.public_id}</code>
            </strong>{" "}
            {task.report?.priority && (
              <span
                className={`badge badge-priority-${task.report.priority.toLowerCase()}`}
              >
                {task.report.priority}
              </span>
            )}{" "}
            <StatusBadge status={task.status} />
          </div>
          <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
            <span className="small-text muted">
              Staff: <strong>{task.collector_name || "Unknown"}</strong>
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              onClick={() => setSelectedTaskId(task.id)}
            >
              Full Details
            </button>
          </div>
        </div>

        <p className="small-text muted" style={{ marginTop: 0 }}>
          <strong>Area:</strong> {task.report?.area_name || "Unavailable"} |{" "}
          <strong>Collection Submitted:</strong>{" "}
          {formatLocalDateTime(task.collected_at || latestSubmission?.created_at)}
          {task.completion_note ? ` | Staff Note: "${task.completion_note}"` : ""}
        </p>

        <div className="dup-pair-grid">
          <div className="dup-box">
            <strong className="small-text">Original Waste Report Photo</strong>
            {task.report?.image_url ? (
              <img
                src={mediaUrl(task.report.image_url)}
                alt="Reported waste"
                className="preview-img"
                style={{ marginTop: "0.35rem" }}
              />
            ) : (
              <p className="small-text muted">No report photo available.</p>
            )}
            <p className="small-text muted" style={{ marginTop: "0.35rem", marginBottom: 0 }}>
              {task.report?.description || "No description provided."}
            </p>
          </div>

          <div className="dup-box">
            <strong className="small-text">
              Submitted Collection Photo (Submission #{task.total_attempts || 1})
            </strong>
            {submittedPhotoUrl ? (
              <img
                src={mediaUrl(submittedPhotoUrl)}
                alt={`Collection photo for Task ${task.id}`}
                className="preview-img"
                style={{ marginTop: "0.35rem" }}
              />
            ) : (
              <p className="small-text muted">No collection photo attached.</p>
            )}
            <p className="small-text muted" style={{ marginTop: "0.35rem", marginBottom: 0 }}>
              Uploaded by {latestSubmission?.uploaded_by_name || task.collector_name} at{" "}
              {formatLocalDateTime(latestSubmission?.created_at || task.collected_at)}
            </p>
          </div>
        </div>

        <div className="controls-row">
          <input
            type="text"
            aria-label={`Review reason or instructions for task ${task.id}`}
            placeholder="Review note (required when returning to staff)"
            value={reviewReasons[task.id] || ""}
            onChange={(e) => setReviewReasons({ ...reviewReasons, [task.id]: e.target.value })}
          />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => handleManualReview(task.id, "approve")}
          >
            Approve Completion
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => handleManualReview(task.id, "return")}
          >
            Return to Staff
          </button>
        </div>
      </div>
    );
  };

  const sidebarItems = [
    { key: "dashboard", label: "Dashboard" },
    { key: "reports", label: "Reports", badge: reports.length },
    { key: "assignment", label: "Task Assignment", badge: unassignedReports.length },
    {
      key: "review",
      label: "Collection Review",
      badge: awaitingReviewTasks.length,
      badgeTone: "tone-gold",
    },
    {
      key: "completed",
      label: "Completed Tasks",
      badge: completedTasks.length,
      badgeTone: "tone-green",
    },
    { key: "staff", label: "Staff Management", badge: staffList.length },
    { key: "areas", label: "Area Management", badge: areas.length },
  ];

  const meta = SECTION_META[activeSection] || SECTION_META.dashboard;

  return (
    <AppShell
      roleLabel={overview?.sub_office?.name || "Local Authority Console"}
      pageTitle={meta.title}
      pageSubtitle={
        overview?.sub_office
          ? `${overview.sub_office.name} (${overview.sub_office.code}) — ${meta.subtitle}`
          : meta.subtitle
      }
      breadcrumbs={["SwachhMitra", "Local Authority", meta.crumb]}
      sidebarItems={sidebarItems}
      activeKey={activeSection}
      onSelect={(key) => {
        setActiveSection(key);
        setFilters({ status: "", area_id: "", priority: "", staff_id: "" });
      }}
      headerActions={
        <div style={{ display: "flex", gap: "0.5rem" }}>
          {awaitingReviewTasks.length > 0 && activeSection !== "review" && (
            <button
              type="button"
              className="btn btn-accent"
              onClick={() => setActiveSection("review")}
            >
              Collection Review ({awaitingReviewTasks.length})
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary"
            onClick={loadOverview}
            disabled={loading}
          >
            Refresh
          </button>
        </div>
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
          <p className="muted">Loading Local Authority operations...</p>
        </div>
      ) : (
        <>
          <div className="kpi-grid-5">
            <StatCard label="Total Reports" value={reports.length} hint="In your allocated areas" />
            <StatCard
              label="High Priority"
              value={highPriorityCount}
              hint="Active Critical / High alerts"
              tone="danger"
            />
            <StatCard
              label="Assigned Tasks"
              value={assignedActiveCount}
              hint="Currently with field staff"
              tone="info"
            />
            <StatCard
              label="Pending Collection Review"
              value={awaitingReviewTasks.length}
              hint="Manual review required"
              tone="gold"
            />
            <StatCard
              label="Completed"
              value={completedTasks.length}
              hint="Approved cleanups"
              tone="green"
            />
          </div>

          {activeSection === "dashboard" && (
            <>
              <section className="civic-card">
                <div className="section-header">
                  <h2>Pending Collection Review ({awaitingReviewTasks.length})</h2>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => setActiveSection("review")}
                  >
                    Open Collection Review
                  </button>
                </div>
                {awaitingReviewTasks.length === 0 ? (
                  <div className="empty-state">
                    No collection photos awaiting review right now.
                  </div>
                ) : (
                  <div className="stack-list">{awaitingReviewTasks.map(renderManualReviewCard)}</div>
                )}
              </section>

              <section className="civic-card">
                <div className="section-header">
                  <h2>Staff Workload Overview</h2>
                  <button
                    type="button"
                    className="btn btn-secondary btn-small"
                    onClick={() => setActiveSection("staff")}
                  >
                    Manage Staff
                  </button>
                </div>
                {collectors.length === 0 ? (
                  <div className="empty-state">No active staff members under your authority.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Staff Name</th>
                          <th>Email</th>
                          <th>Assigned</th>
                          <th>In Progress</th>
                          <th>Pending Review</th>
                          <th>Returned</th>
                          <th>Completed</th>
                        </tr>
                      </thead>
                      <tbody>
                        {collectors.map((col) => (
                          <tr key={col.id}>
                            <td>
                              <strong>{col.name}</strong>
                            </td>
                            <td>{col.email}</td>
                            <td>{col.workload.assigned}</td>
                            <td>{col.workload.in_progress}</td>
                            <td>{col.workload.awaiting_review}</td>
                            <td>{col.workload.returned_to_staff}</td>
                            <td>{col.workload.completed}</td>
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
            <section className="civic-card">
              <div className="section-header">
                <h2>Area Reports ({filteredReports.length})</h2>
              </div>
              {renderFilterBar(false)}
              {filteredReports.length === 0 ? (
                <div className="empty-state">No reports match your current filters.</div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Tracking ID</th>
                        <th>Category</th>
                        <th>Area</th>
                        <th>Priority</th>
                        <th>Assigned Staff</th>
                        <th>Submitted</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredReports.map((rep) => (
                        <tr key={rep.id}>
                          <td>
                            <code>{rep.public_id}</code>
                          </td>
                          <td>{rep.ai_analysis?.category || "Pending"}</td>
                          <td>{rep.area_name || "Unallocated"}</td>
                          <td>
                            <span
                              className={`badge badge-priority-${(
                                rep.priority || "normal"
                              ).toLowerCase()}`}
                            >
                              {rep.priority || "NORMAL"}
                            </span>
                          </td>
                          <td>{rep.latest_task?.collector_name || "Unassigned"}</td>
                          <td>{formatLocalDate(rep.created_at)}</td>
                          <td>
                            <StatusBadge status={rep.status} />
                          </td>
                          <td>
                            {rep.latest_task ? (
                              <button
                                type="button"
                                className="btn btn-secondary btn-small"
                                onClick={() => setSelectedTaskId(rep.latest_task.id)}
                              >
                                View Task
                              </button>
                            ) : (
                              <button
                                type="button"
                                className="btn btn-primary btn-small"
                                onClick={() => setActiveSection("assignment")}
                              >
                                Assign
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {activeSection === "assignment" && (
            <>
              <section className="civic-card">
                <div className="section-header">
                  <h2>Unassigned Reports Ready for Dispatch ({unassignedReports.length})</h2>
                </div>
                {renderFilterBar(false)}
                {unassignedReports.length === 0 ? (
                  <div className="empty-state">All eligible reports have been assigned.</div>
                ) : (
                  <div className="stack-list">
                    {unassignedReports.map((report) => (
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
                            {report.area_name || "No area"} • {formatLocalDateTime(report.created_at)}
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
                              <strong>Coordinates:</strong> {report.latitude.toFixed(5)},{" "}
                              {report.longitude.toFixed(5)}{" "}
                              <a
                                href={`https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=17/${report.latitude}/${report.longitude}`}
                                target="_blank"
                                rel="noreferrer"
                              >
                                Map ↗
                              </a>
                            </p>
                            <p className="small-text">{report.description || "No description"}</p>
                            <AIAnalysisNotice ai={report.ai_analysis} report={report} />
                          </div>
                        </div>
                        <div className="controls-row">
                          <select
                            aria-label={`Select staff for ${report.public_id}`}
                            value={assignState[report.id]?.collector_id || ""}
                            onChange={(e) =>
                              setAssignState({
                                ...assignState,
                                [report.id]: {
                                  ...(assignState[report.id] || {}),
                                  collector_id: e.target.value,
                                },
                              })
                            }
                          >
                            <option value="">Select staff member...</option>
                            {collectors.map((c) => (
                              <option key={c.id} value={c.id}>
                                {c.name}
                              </option>
                            ))}
                          </select>
                          <input
                            type="text"
                            placeholder="Assignment notes (optional)"
                            value={assignState[report.id]?.notes || ""}
                            onChange={(e) =>
                              setAssignState({
                                ...assignState,
                                [report.id]: {
                                  ...(assignState[report.id] || {}),
                                  notes: e.target.value,
                                },
                              })
                            }
                          />
                          <button
                            type="button"
                            className="btn btn-primary"
                            onClick={() => handleAssign(report.id)}
                          >
                            Assign Task
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="civic-card">
                <h2>Assigned Tasks ({filteredTasks.length})</h2>
                {filteredTasks.length === 0 ? (
                  <div className="empty-state">No tasks match the current filter.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Task ID</th>
                          <th>Tracking ID</th>
                          <th>Area</th>
                          <th>Priority</th>
                          <th>Assigned Staff</th>
                          <th>Status</th>
                          <th>Reassign / View</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredTasks.map((task) => {
                          const canReassign = ![
                            "Collected",
                            "Awaiting Local Authority Review",
                            "Completed",
                          ].includes(task.status);
                          return (
                            <tr key={task.id}>
                              <td>
                                <code>#{task.id}</code>
                              </td>
                              <td>
                                <code>{task.report_public_id || task.report?.public_id}</code>
                              </td>
                              <td>{task.report?.area_name || "Unavailable"}</td>
                              <td>
                                <span
                                  className={`badge badge-priority-${(
                                    task.report?.priority || "normal"
                                  ).toLowerCase()}`}
                                >
                                  {task.report?.priority || "NORMAL"}
                                </span>
                              </td>
                              <td>{task.collector_name}</td>
                              <td>
                                <StatusBadge status={task.status} />
                              </td>
                              <td>
                                <div style={{ display: "flex", gap: "0.4rem", alignItems: "center" }}>
                                  {canReassign && (
                                    <>
                                      <select
                                        aria-label={`Reassign task ${task.id}`}
                                        value={reassignState[task.id] || ""}
                                        onChange={(e) =>
                                          setReassignState({
                                            ...reassignState,
                                            [task.id]: e.target.value,
                                          })
                                        }
                                        style={{ minWidth: "130px" }}
                                      >
                                        <option value="">Reassign...</option>
                                        {collectors
                                          .filter((c) => c.id !== task.collector_id)
                                          .map((c) => (
                                            <option key={c.id} value={c.id}>
                                              {c.name}
                                            </option>
                                          ))}
                                      </select>
                                      <button
                                        type="button"
                                        className="btn btn-secondary btn-small"
                                        onClick={() => handleReassign(task.id)}
                                      >
                                        Save
                                      </button>
                                    </>
                                  )}
                                  <button
                                    type="button"
                                    className="btn btn-secondary btn-small"
                                    onClick={() => setSelectedTaskId(task.id)}
                                  >
                                    View
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          )}

          {activeSection === "review" && (
            <section className="civic-card">
              <div className="section-header">
                <div>
                  <h2>Collection Photo Verification Queue ({awaitingReviewTasks.length})</h2>
                  <p className="muted small-text" style={{ margin: 0 }}>
                    Inspect submitted field photos alongside original report evidence. Approve
                    completion or return to staff with a required reason.
                  </p>
                </div>
              </div>
              {awaitingReviewTasks.length === 0 ? (
                <div className="empty-state">
                  All submitted collection photos have been reviewed.
                </div>
              ) : (
                <div className="stack-list">{awaitingReviewTasks.map(renderManualReviewCard)}</div>
              )}
            </section>
          )}

          {activeSection === "completed" && (
            <section className="civic-card">
              <h2>Completed Tasks ({completedTasks.length})</h2>
              {completedTasks.length === 0 ? (
                <div className="empty-state">No completed tasks yet.</div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Task ID</th>
                        <th>Tracking ID</th>
                        <th>Area</th>
                        <th>Staff</th>
                        <th>Approved By</th>
                        <th>Completed At</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {completedTasks.map((task) => (
                        <tr key={task.id}>
                          <td>
                            <code>#{task.id}</code>
                          </td>
                          <td>
                            <code>{task.report_public_id || task.report?.public_id}</code>
                          </td>
                          <td>{task.report?.area_name || "Unavailable"}</td>
                          <td>{task.collector_name}</td>
                          <td>{task.reviewed_by_name || "Local Authority"}</td>
                          <td>{formatLocalDateTime(task.completed_at)}</td>
                          <td>
                            <button
                              type="button"
                              className="btn btn-secondary btn-small"
                              onClick={() => setSelectedTaskId(task.id)}
                            >
                              View Details
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {activeSection === "staff" && (
            <div className="two-col-grid">
              <section className="civic-card">
                <h2>Field Staff Under {overview?.sub_office?.name}</h2>
                {staffList.length === 0 ? (
                  <div className="empty-state">No staff accounts created yet.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Name</th>
                          <th>Email</th>
                          <th>Phone</th>
                          <th>Status</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {staffList.map((member) => (
                          <tr key={member.id}>
                            <td>
                              <strong>{member.name}</strong>
                            </td>
                            <td>{member.email}</td>
                            <td>{member.phone || "—"}</td>
                            <td>
                              <span
                                className={`badge ${
                                  member.is_active ? "badge-completed" : "badge-rejected"
                                }`}
                              >
                                {member.is_active ? "Active" : "Inactive"}
                              </span>
                            </td>
                            <td>
                              <button
                                type="button"
                                className="btn btn-secondary btn-small"
                                onClick={() => handleToggleStaff(member)}
                              >
                                {member.is_active ? "Deactivate" : "Activate"}
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>

              <form onSubmit={handleCreateStaff} className="civic-card form-stack">
                <h2>Create Staff Account</h2>
                <p className="small-text muted" style={{ marginTop: 0 }}>
                  Accounts created here are scoped strictly to{" "}
                  <strong>{overview?.sub_office?.name}</strong>.
                </p>
                <div className="field">
                  <label htmlFor="staff-name">Full Name</label>
                  <input
                    id="staff-name"
                    type="text"
                    value={newStaff.name}
                    onChange={(e) => setNewStaff({ ...newStaff, name: e.target.value })}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="staff-email">Email</label>
                  <input
                    id="staff-email"
                    type="email"
                    value={newStaff.email}
                    onChange={(e) => setNewStaff({ ...newStaff, email: e.target.value })}
                    required
                  />
                </div>
                <div className="field">
                  <label htmlFor="staff-phone">Phone (Optional)</label>
                  <input
                    id="staff-phone"
                    type="text"
                    value={newStaff.phone}
                    onChange={(e) => setNewStaff({ ...newStaff, phone: e.target.value })}
                  />
                </div>
                <div className="field">
                  <label htmlFor="staff-pass">Password (min 8 characters)</label>
                  <input
                    id="staff-pass"
                    type="password"
                    minLength={8}
                    value={newStaff.password}
                    onChange={(e) => setNewStaff({ ...newStaff, password: e.target.value })}
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary">
                  Create Staff Account
                </button>
              </form>
            </div>
          )}

          {activeSection === "areas" && (
            <section className="civic-card">
              <h2>Allocated Service Areas ({areas.length})</h2>
              {areas.length === 0 ? (
                <div className="empty-state">
                  No geographic areas are currently allocated to your Local Authority.
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Area Name</th>
                        <th>Boundary Type</th>
                        <th>Center / Coverage</th>
                        <th>Reports in Area</th>
                      </tr>
                    </thead>
                    <tbody>
                      {areas.map((area) => (
                        <tr key={area.id}>
                          <td>
                            <strong>{area.name}</strong>
                            {area.description && (
                              <div className="small-text muted">{area.description}</div>
                            )}
                          </td>
                          <td>{area.boundary_type}</td>
                          <td>
                            {area.boundary_type === "circle"
                              ? `${area.center_lat?.toFixed(4)}, ${area.center_lng?.toFixed(4)} (r=${area.radius_meters} m)`
                              : "GeoJSON Polygon"}
                          </td>
                          <td>{reports.filter((r) => r.area_id === area.id).length}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {selectedTask && (
            <section className="civic-card">
              <div className="section-header">
                <h2>Task Inspection &amp; Collection Review</h2>
                <button
                  type="button"
                  className="btn btn-secondary btn-small"
                  onClick={() => setSelectedTaskId(null)}
                >
                  Close Details
                </button>
              </div>
              <TaskDetailsCard task={selectedTask}>
                {selectedTask.status === "Awaiting Local Authority Review" && (
                  <div className="controls-row" style={{ marginTop: "0.85rem" }}>
                    <input
                      type="text"
                      aria-label={`Review reason or instructions for task ${selectedTask.id}`}
                      placeholder="Review note (required when returning to staff)"
                      value={reviewReasons[selectedTask.id] || ""}
                      onChange={(e) =>
                        setReviewReasons({ ...reviewReasons, [selectedTask.id]: e.target.value })
                      }
                    />
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={() => handleManualReview(selectedTask.id, "approve")}
                    >
                      Approve Completion
                    </button>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => handleManualReview(selectedTask.id, "return")}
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
