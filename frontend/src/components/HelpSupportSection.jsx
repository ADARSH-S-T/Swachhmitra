export default function HelpSupportSection({ role = "citizen" }) {
  if (role === "collector") {
    return (
      <div className="page-stack">
        <section className="civic-card">
          <h2>Field Staff Collection Guidelines</h2>
          <div className="feature-grid">
            <article className="feature-card">
              <h3>1. Starting an Assigned Task</h3>
              <p className="small-text muted">
                Open your task from <strong>My Assigned Tasks</strong>, verify the GPS pin and
                navigation link, and select <strong>Mark In Progress</strong> when arriving on site.
              </p>
            </article>
            <article className="feature-card">
              <h3>2. Collection Photo Submission</h3>
              <p className="small-text muted">
                After clearing the bin or waste pile, capture a clear, well-lit photo showing the
                cleaned spot and submit it for <strong>Local Authority Review</strong>.
              </p>
            </article>
            <article className="feature-card">
              <h3>3. Returned Tasks</h3>
              <p className="small-text muted">
                If your Local Authority returns a task with instructions, review the reason banner,
                resolve the remaining issue, and upload an updated collection photo.
              </p>
            </article>
          </div>
        </section>

        <section className="civic-card">
          <h2>Authority Support</h2>
          <p className="small-text muted" style={{ marginBottom: 0 }}>
            For reassignment, inaccessible bins, or safety hazards, contact your assigned Local
            Authority supervisor directly and note the Task ID and Report Tracking ID.
          </p>
        </section>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <section className="civic-card">
        <h2>Citizen Reporting Guidelines</h2>
        <div className="feature-grid">
          <article className="feature-card">
            <h3>Public Areas Only</h3>
            <p className="small-text muted">
              SwachhMitra accepts reports for public streets, footpaths, parks, markets, and public
              dustbins. Private indoor household waste is not eligible.
            </p>
          </article>
          <article className="feature-card">
            <h3>Location &amp; GPS Fallback</h3>
            <p className="small-text muted">
              Allow device GPS for fast area routing. If GPS is unavailable or denied, click{" "}
              <strong>Select Manually on Map</strong> to place a pin or search an address.
            </p>
          </article>
          <article className="feature-card">
            <h3>Tracking ID &amp; Resolution</h3>
            <p className="small-text muted">
              Every accepted report receives a unique Tracking ID (<code>WR-...</code>). Local
              Authorities review submitted collection photos before marking a report{" "}
              <strong>Completed</strong>.
            </p>
          </article>
        </div>
      </section>

      <section className="civic-card">
        <h2>Contribution &amp; Duplicate Policy</h2>
        <p className="small-text muted" style={{ marginBottom: 0 }}>
          Duplicate or rejected submissions are excluded from your successful contribution counts.
          Reports involving suspected chemical spills, biomedical waste, or carcasses are prioritized
          for urgent authority verification.
        </p>
      </section>
    </div>
  );
}
