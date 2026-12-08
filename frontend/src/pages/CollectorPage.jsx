import { useEffect, useState } from "react";
import { apiRequest } from "../api/client";
import AppShell from "../components/AppShell";
import HelpSupportSection from "../components/HelpSupportSection";
import StatCard from "../components/StatCard";
import StatusBadge from "../components/StatusBadge";
import TaskDetailsCard from "../components/TaskDetailsCard";
import { formatLocalDate, formatLocalDateTime } from "../utils/dateTime";

const ASSIGNED_OR_ACTIONABLE = ["Assigned", "In Progress", "Returned to Staff"];

const SECTION_META = {
  assigned: {
    title: "My Assigned Tasks",
    subtitle: "View assigned collection tasks, open task details, and upload completion photos.",
    crumb: "My Assigned Tasks",
  },
  in_progress: {
    title: "In Progress Tasks",
    subtitle: "Field tasks currently in progress or returned for follow-up action.",
    crumb: "In Progress",
  },
  completed: {
    title: "Completed Tasks",
    subtitle: "Tasks approved and completed by your Local Authority.",
    crumb: "Completed Tasks",
  },
  history: {
    title: "Task History",
    subtitle: "Complete record of all tasks assigned to your account.",
    crumb: "Task History",
  },
  help: {
    title: "Help & Support",
    subtitle: "Field collection workflow, photo submission, and Local Authority escalation guide.",
    crumb: "Help & Support",
  },
};

export default function CollectorPage() {
  const [tasks, setTasks] = useState([]);
  const [activeSection, setActiveSection] = useState("assigned"); // assigned | in_progress | completed | history | help
  const [selectedTaskId, setSelectedTaskId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [completionNote, setCompletionNote] = useState("");
  const [photoFile, setPhotoFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");

  const loadTasks = async (preferredTaskId = null) => {
    setLoading(true);
    setError("");
    try {
      const data = await apiRequest("/api/collector/tasks");
      const list = data.tasks || [];
      setTasks(list);
      setSelectedTaskId((prev) => {
        const target = preferredTaskId ?? prev;
        if (target && list.some((t) => t.id === target)) return target;
        const firstActive = list.find((t) => ASSIGNED_OR_ACTIONABLE.includes(t.status));
        return firstActive?.id || list[0]?.id || null;
      });
    } catch (err) {
      setError(err.message || "Failed to load assigned tasks.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadTasks();
  }, []);

  useEffect(() => {
    if (!photoFile) {
      setPreviewUrl("");
      return;
    }
    const url = URL.createObjectURL(photoFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [photoFile]);

  const assignedList = tasks.filter((t) => ASSIGNED_OR_ACTIONABLE.includes(t.status));
  const inProgressList = tasks.filter(
    (t) => t.status === "In Progress" || t.status === "Returned to Staff"
  );
  const completedList = tasks.filter((t) => t.status === "Completed");
  const pendingReviewCount = tasks.filter(
    (t) => t.status === "Awaiting Local Authority Review"
  ).length;

  const visibleTasks =
    activeSection === "assigned"
      ? assignedList
      : activeSection === "in_progress"
        ? inProgressList
        : activeSection === "completed"
          ? completedList
          : tasks;

  const selectedTask =
    tasks.find((t) => t.id === selectedTaskId) || visibleTasks[0] || null;

  const handleOpenTask = (task) => {
    setSelectedTaskId(task.id);
    setCompletionNote("");
    setPhotoFile(null);
    setError("");
    setNotice("");
  };

  const handleStartTask = async (task) => {
    setError("");
    setNotice("");
    setSubmitting(true);
    try {
      await apiRequest(`/api/collector/tasks/${task.id}/status`, {
        method: "PATCH",
        body: { status: "In Progress" },
      });
      setNotice(`Task #${task.id} (${task.report_public_id}) marked In Progress.`);
      await loadTasks(task.id);
    } catch (err) {
      setError(err.message || "Could not start task.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitCollected = async (event) => {
    event.preventDefault();
    if (!selectedTask) return;

    setError("");
    setNotice("");

    if (!photoFile) {
      setError("A collection photo is required before submitting for review.");
      return;
    }

    const formData = new FormData();
    formData.append("photo", photoFile);
    formData.append("client_captured_at", new Date().toISOString());
    if (completionNote.trim()) {
      formData.append("completion_note", completionNote.trim());
    }

    setSubmitting(true);
    try {
      const res = await apiRequest(`/api/collector/tasks/${selectedTask.id}/collect`, {
        method: "POST",
        body: formData,
      });
      const updated = res.task;
      setNotice(
        `Collection photo uploaded for Task #${updated.id} (${updated.report_public_id}). Status is now Pending Authority Review.`
      );
      setPhotoFile(null);
      setCompletionNote("");
      await loadTasks(updated.id);
    } catch (err) {
      setError(err.message || "Failed to submit collection photo.");
    } finally {
      setSubmitting(false);
    }
  };

  const sidebarItems = [
    {
      key: "assigned",
      label: "My Assigned Tasks",
      badge: assignedList.length,
      badgeTone: "tone-green",
    },
    {
      key: "in_progress",
      label: "In Progress",
      badge: inProgressList.length,
      badgeTone: "tone-gold",
    },
    { key: "completed", label: "Completed Tasks", badge: completedList.length },
    { key: "history", label: "Task History", badge: tasks.length },
    { key: "help", label: "Help & Support" },
  ];

  const meta = SECTION_META[activeSection] || SECTION_META.assigned;

  return (
    <AppShell
      roleLabel="Field Staff Workspace"
      pageTitle={meta.title}
      pageSubtitle={meta.subtitle}
      breadcrumbs={["SwachhMitra", "Staff", meta.crumb]}
      sidebarItems={sidebarItems}
      activeKey={activeSection}
      onSelect={(key) => {
        setActiveSection(key);
        setError("");
        setNotice("");
      }}
      headerActions={
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => loadTasks(selectedTaskId)}
          disabled={loading}
        >
          Refresh Tasks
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

      {activeSection === "help" ? (
        <HelpSupportSection role="collector" />
      ) : (
        <>
          <div className="kpi-grid">
            <StatCard
              label="Assigned"
              value={tasks.filter((t) => t.status === "Assigned").length}
              hint="Ready to begin"
            />
            <StatCard
              label="In Progress"
              value={inProgressList.length}
              hint="Active or returned tasks"
              tone="gold"
            />
            <StatCard
              label="Completed"
              value={completedList.length}
              hint="Approved by Local Authority"
              tone="green"
            />
            <StatCard
              label="Pending Authority Review"
              value={pendingReviewCount}
              hint="Submitted photos awaiting review"
              tone="info"
            />
          </div>

          <section className="civic-card">
            <div className="section-header">
              <h2>
                {meta.title} ({visibleTasks.length})
              </h2>
            </div>

            {loading ? (
              <p className="muted">Loading your assigned tasks...</p>
            ) : visibleTasks.length === 0 ? (
              <div className="empty-state">No tasks in this category right now.</div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Task ID</th>
                      <th>Report / Tracking ID</th>
                      <th>Location</th>
                      <th>Priority</th>
                      <th>Due Date</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {visibleTasks.map((task) => (
                      <tr
                        key={task.id}
                        className={selectedTask?.id === task.id ? "selected-row" : ""}
                      >
                        <td>
                          <code>#{task.id}</code>
                        </td>
                        <td>
                          <code>{task.report_public_id || task.report?.public_id}</code>
                        </td>
                        <td>
                          {task.report?.area_name ||
                            (task.report
                              ? `${task.report.latitude.toFixed(4)}, ${task.report.longitude.toFixed(4)}`
                              : "Unavailable")}
                        </td>
                        <td>
                          <span
                            className={`badge badge-priority-${(
                              task.report?.priority || "normal"
                            ).toLowerCase()}`}
                          >
                            {task.report?.priority || "NORMAL"}
                          </span>
                        </td>
                        <td>{task.due_at ? formatLocalDate(task.due_at) : "Not set"}</td>
                        <td>
                          <StatusBadge status={task.status} />
                        </td>
                        <td>
                          <button
                            type="button"
                            className={`btn btn-small ${
                              selectedTask?.id === task.id ? "btn-primary" : "btn-secondary"
                            }`}
                            onClick={() => handleOpenTask(task)}
                          >
                            Open Task
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          {selectedTask && (
            <section className="civic-card">
              <div className="section-header">
                <h2>
                  Selected Task Workspace — #{selectedTask.id} (
                  {selectedTask.report_public_id || selectedTask.report?.public_id})
                </h2>
                <span className="small-text muted">
                  Assigned {formatLocalDateTime(selectedTask.assigned_at)}
                </span>
              </div>

              <TaskDetailsCard task={selectedTask}>
                {selectedTask.can_submit_collection && (
                  <form
                    onSubmit={handleSubmitCollected}
                    className="card-sub form-stack"
                    style={{ marginTop: "0.9rem" }}
                  >
                    <div className="section-header" style={{ marginBottom: 0 }}>
                      <h3 style={{ margin: 0 }}>Collection &amp; Photo Submission</h3>
                      {(selectedTask.status === "Assigned" ||
                        selectedTask.status === "Returned to Staff") && (
                        <button
                          type="button"
                          className="btn btn-secondary btn-small"
                          disabled={submitting}
                          onClick={() => handleStartTask(selectedTask)}
                        >
                          Mark In Progress
                        </button>
                      )}
                    </div>

                    <div className="coord-inputs">
                      <div className="field">
                        <label htmlFor="auto-task-id">Task ID</label>
                        <input
                          id="auto-task-id"
                          type="text"
                          value={`#${selectedTask.id}`}
                          readOnly
                        />
                      </div>
                      <div className="field">
                        <label htmlFor="auto-report-id">Report / Tracking ID</label>
                        <input
                          id="auto-report-id"
                          type="text"
                          value={selectedTask.report_public_id || selectedTask.report?.public_id || ""}
                          readOnly
                        />
                      </div>
                    </div>

                    <div className="field">
                      <label htmlFor="clean-bin-photo">
                        Collection Completion Photo (Required — JPG, PNG, WEBP)
                      </label>
                      <input
                        id="clean-bin-photo"
                        type="file"
                        accept="image/jpeg,image/png,image/webp"
                        capture="environment"
                        onChange={(e) => setPhotoFile(e.target.files?.[0] || null)}
                        required
                      />
                    </div>

                    {previewUrl && (
                      <div className="preview-box">
                        <img
                          src={previewUrl}
                          alt="Selected collection photo preview"
                          className="preview-img"
                        />
                      </div>
                    )}

                    <div className="field">
                      <label htmlFor="collection-note">Collection Note (Optional)</label>
                      <input
                        id="collection-note"
                        type="text"
                        placeholder="e.g. Waste cleared and surrounding area swept"
                        value={completionNote}
                        onChange={(e) => setCompletionNote(e.target.value)}
                      />
                    </div>

                    <div>
                      <button
                        type="submit"
                        className="btn btn-primary"
                        disabled={submitting || !photoFile}
                      >
                        {submitting
                          ? "Uploading Photo for Authority Review..."
                          : "Submit Collection Photo for Review"}
                      </button>
                    </div>
                  </form>
                )}
              </TaskDetailsCard>
            </section>
          )}
        </>
      )}
    </AppShell>
  );
}
