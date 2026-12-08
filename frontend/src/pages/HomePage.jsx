import { useCallback, useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { apiRequest } from "../api/client";
import BrandLogo from "../components/BrandLogo";
import { useAuth } from "../context/AuthContext";

const HOW_IT_WORKS = [
  {
    step: "01",
    title: "Capture & Pin Location",
    detail:
      "Photograph the public waste issue and attach exact coordinates using device GPS or an interactive map pin.",
  },
  {
    step: "02",
    title: "Image Screening & Duplicate Check",
    detail:
      "Uploaded photos undergo waste categorization, privacy filtering, severity prioritization, and a 20-meter duplicate check.",
  },
  {
    step: "03",
    title: "Local Authority Dispatch",
    detail:
      "Accepted incidents receive a unique Tracking ID and are routed directly to the responsible area office and field collector.",
  },
  {
    step: "04",
    title: "Collection & Authority Review",
    detail:
      "Staff upload a clean-site photo marked Pending Authority Review until a Local Authority manually approves Completion.",
  },
];

const WASTE_SERVICES = [
  {
    badge: "Priority 3–4 • Medium / Normal",
    title: "General Waste & Overflowing Bins",
    detail:
      "Overflowing municipal bins, mixed street garbage piles, plastic, paper/cardboard, food waste, construction debris, and illegal roadside dumping.",
  },
  {
    badge: "Priority 2 • High Urgency",
    title: "Biological Hazards",
    detail:
      "Biomedical waste and suspected animal carcasses flagged for expedited Local Authority verification. Living humans and animals are excluded.",
  },
  {
    badge: "Priority 1–2 • Critical / High",
    title: "Hazardous Materials & Visible Fumes",
    detail:
      "Chemical containers, oil spills, batteries/e-waste, industrial waste, and visible smoke or vapor routed immediately for priority response.",
  },
];

export default function HomePage() {
  const { user } = useAuth();
  const location = useLocation();
  const [portalStats, setPortalStats] = useState({
    loading: true,
    error: false,
    totalReports: 0,
    inProgressReports: 0,
    resolvedReports: 0,
    serviceAreasCount: 0,
    localAuthoritiesCount: 0,
    areas: [],
    subOffices: [],
  });

  useEffect(() => {
    if (location.hash) {
      const targetId = location.hash.replace("#", "");
      const el = document.getElementById(targetId);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }
  }, [location.hash]);

  const loadPortalSnapshot = useCallback(async () => {
    const [statsOutcome, filtersOutcome] = await Promise.allSettled([
      apiRequest("/api/public/stats"),
      apiRequest("/api/public/filters"),
    ]);

    const statsOk = statsOutcome.status === "fulfilled";
    const filtersOk = filtersOutcome.status === "fulfilled";

    if (!statsOk) {
      setPortalStats((prev) => ({
        ...prev,
        loading: false,
        error: true,
        areas: filtersOk ? filtersOutcome.value?.areas || [] : prev.areas,
        subOffices: filtersOk ? filtersOutcome.value?.sub_offices || [] : prev.subOffices,
      }));
      return;
    }

    const stats = statsOutcome.value || {};
    const filters = filtersOk ? filtersOutcome.value || {} : {};
    setPortalStats({
      loading: false,
      error: false,
      totalReports: Number(stats.total_reports ?? 0),
      inProgressReports: Number(stats.in_progress_reports ?? 0),
      resolvedReports: Number(stats.resolved_reports ?? 0),
      serviceAreasCount: Number(stats.service_areas ?? (filters.areas?.length || 0)),
      localAuthoritiesCount: Number(stats.local_authorities ?? (filters.sub_offices?.length || 0)),
      areas: filters.areas || [],
      subOffices: filters.sub_offices || [],
    });
  }, []);

  useEffect(() => {
    loadPortalSnapshot();

    const handleRefreshIfVisible = () => {
      if (document.visibilityState === "visible") {
        loadPortalSnapshot();
      }
    };

    window.addEventListener("focus", loadPortalSnapshot);
    document.addEventListener("visibilitychange", handleRefreshIfVisible);
    return () => {
      window.removeEventListener("focus", loadPortalSnapshot);
      document.removeEventListener("visibilitychange", handleRefreshIfVisible);
    };
  }, [loadPortalSnapshot]);

  const reportTarget = user?.role === "citizen" ? "/citizen/contribute" : "/report";
  const trackTarget = user?.role === "citizen" ? "/citizen/track" : "/track";

  const scrollToAbout = () => {
    const el = document.getElementById("about");
    if (el) el.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  return (
    <div className="landing-page">
      {/* --- Photographic Hero Section --- */}
      <section className="hero-shell">
        <div className="hero-banner">
          <img
            src="/images/hero-civic-cleanup.jpg"
            alt="Gloved hands placing a tied waste bag into a municipal curbside waste bin beside a clean tree-lined city street"
            className="hero-bg-image"
          />
          <div className="hero-overlay" aria-hidden="true" />

          <div className="hero-inner">
            <div className="hero-content-grid">
              <div className="hero-left">
                <span className="hero-pill-badge">
                  SwachhMitra • Urban Cleanliness &amp; Waste Management Portal
                </span>
                <h1 className="hero-headline">Together for a Cleaner, Healthier City</h1>
              </div>

              <div className="hero-right">
                <p className="hero-lead">
                  Report public waste issues with photo and GPS coordinates in seconds, follow
                  assigned cleanup work, and verify every resolution through transparent Local
                  Authority review.
                </p>
                <div className="hero-cta-row">
                  <Link to={reportTarget} className="btn hero-btn-primary">
                    <span>Report Waste</span>
                    <span className="cta-arrow" aria-hidden="true">↗</span>
                  </Link>
                  <Link to={trackTarget} className="btn hero-btn-secondary">
                    <span>Track a Report</span>
                    <span className="cta-arrow" aria-hidden="true">↗</span>
                  </Link>
                </div>
                {!user && (
                  <p className="hero-auth-hint">
                    Signed-in citizens earn verified cleanup records in{" "}
                    <Link to="/login?next=/citizen/contribute">Citizen Portal</Link> or{" "}
                    <Link to="/register?next=/citizen">Register</Link>.
                  </p>
                )}
              </div>
            </div>

            <div className="hero-bottom-bar">
              <button type="button" className="hero-scroll-btn" onClick={scrollToAbout}>
                <span className="hero-scroll-label">Scroll</span>
                <span className="hero-scroll-circle" aria-hidden="true">↓</span>
              </button>

              <div className="hero-live-pill" aria-live="polite">
                {portalStats.loading ? (
                  <span className="small-text">Loading portal totals...</span>
                ) : portalStats.error ? (
                  <div className="hero-live-metrics">
                    <span className="small-text">Data unavailable</span>
                    <button
                      type="button"
                      className="btn btn-topbar-outline btn-small"
                      onClick={loadPortalSnapshot}
                    >
                      Retry
                    </button>
                  </div>
                ) : (
                  <div className="hero-live-metrics">
                    <div className="hero-live-item">
                      <strong>{portalStats.totalReports}</strong>
                      <span>Public Reports</span>
                    </div>
                    <div className="hero-live-divider" aria-hidden="true" />
                    <div className="hero-live-item">
                      <strong>{portalStats.resolvedReports}</strong>
                      <span>Completed Cleanups</span>
                    </div>
                    <div className="hero-live-divider" aria-hidden="true" />
                    <div className="hero-live-item">
                      <strong>{portalStats.serviceAreasCount}</strong>
                      <span>Service Areas</span>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      <div className="landing-container">
        {/* --- About SwachhMitra --- */}
        <section id="about" className="landing-section">
          <div className="landing-section-head">
            <div>
              <span className="section-eyebrow">About SwachhMitra</span>
              <h2>Structured Civic Reporting Built for Accountability</h2>
            </div>
            <Link to="/dashboard" className="btn btn-secondary">
              Open Public Map &amp; Reports
            </Link>
          </div>

          <div className="about-grid">
            <div className="civic-card">
              <h3>Transparent End-to-End Resolution</h3>
              <p className="muted">
                SwachhMitra connects citizens, field sanitation staff, Local Authority offices, and
                system administrators in one shared portal. Every accepted public report receives a
                unique <code>WR-</code> Tracking ID, geographic area routing, and a complete
                timestamped audit history.
              </p>
              <p className="muted" style={{ marginBottom: 0 }}>
                After collection, field staff submit a clean-site photograph routed directly to{" "}
                <strong>Pending Authority Review</strong>—completion is approved only after manual
                verification by the Local Authority.
              </p>
            </div>

            <div className="kpi-grid kpi-grid-2x2">
              <article className="kpi-card">
                <span className="kpi-label">Total Reports</span>
                <div className={`kpi-value ${portalStats.error ? "kpi-value-unavailable" : ""}`}>
                  {portalStats.loading
                    ? "Loading..."
                    : portalStats.error
                      ? "Data unavailable"
                      : portalStats.totalReports}
                </div>
                <span className="kpi-hint">Accepted and active reports submitted</span>
              </article>
              <article className="kpi-card kpi-tone-info">
                <span className="kpi-label">In Progress</span>
                <div className={`kpi-value ${portalStats.error ? "kpi-value-unavailable" : ""}`}>
                  {portalStats.loading
                    ? "Loading..."
                    : portalStats.error
                      ? "Data unavailable"
                      : portalStats.inProgressReports}
                </div>
                <span className="kpi-hint">Dispatched and pending authority review</span>
              </article>
              <article className="kpi-card kpi-tone-green">
                <span className="kpi-label">Resolved Reports</span>
                <div className={`kpi-value ${portalStats.error ? "kpi-value-unavailable" : ""}`}>
                  {portalStats.loading
                    ? "Loading..."
                    : portalStats.error
                      ? "Data unavailable"
                      : portalStats.resolvedReports}
                </div>
                <span className="kpi-hint">Approved after Local Authority photo inspection</span>
              </article>
              <article className="kpi-card kpi-tone-gold">
                <span className="kpi-label">Active Service Areas</span>
                <div className={`kpi-value ${portalStats.error ? "kpi-value-unavailable" : ""}`}>
                  {portalStats.loading
                    ? "Loading..."
                    : portalStats.error
                      ? "Data unavailable"
                      : portalStats.serviceAreasCount}
                </div>
                <span className="kpi-hint">
                  {portalStats.error
                    ? "Unable to reach portal statistics service"
                    : `Across ${portalStats.localAuthoritiesCount} Local Authority office(s)`}
                </span>
              </article>
            </div>
          </div>
        </section>

        {/* --- How It Works --- */}
        <section id="how-it-works" className="landing-section">
          <div className="landing-section-head">
            <div>
              <span className="section-eyebrow">How It Works</span>
              <h2>Four Clear Steps from Report to Verified Cleanup</h2>
            </div>
          </div>

          <div className="landing-steps-grid">
            {HOW_IT_WORKS.map((item) => (
              <article key={item.step} className="civic-card landing-step-card">
                <span className="step-number-pill">Step {item.step}</span>
                <h3>{item.title}</h3>
                <p className="small-text muted" style={{ marginBottom: 0 }}>
                  {item.detail}
                </p>
              </article>
            ))}
          </div>
        </section>

        {/* --- Waste Services --- */}
        <section id="services" className="landing-section">
          <div className="landing-section-head">
            <div>
              <span className="section-eyebrow">Waste Services</span>
              <h2>Public Cleanliness Issues Handled</h2>
            </div>
            <Link to={reportTarget} className="btn btn-primary">
              Submit a Report
            </Link>
          </div>

          <div className="landing-services-grid">
            {WASTE_SERVICES.map((service) => (
              <article key={service.title} className="civic-card landing-service-card">
                <span className="service-priority-tag">{service.badge}</span>
                <h3>{service.title}</h3>
                <p className="small-text muted" style={{ marginBottom: 0 }}>
                  {service.detail}
                </p>
              </article>
            ))}
          </div>
        </section>

        {/* --- Community Impact --- */}
        <section id="impact" className="landing-section">
          <div className="civic-card impact-panel">
            <div className="impact-header">
              <div>
                <span className="section-eyebrow">Community Impact</span>
                <h2>Real Portal Activity &amp; Coverage</h2>
                <p className="small-text muted" style={{ marginBottom: 0 }}>
                  Live figures reflect actual records in SwachhMitra. Rejected uploads and
                  duplicate reports are never counted toward completed civic impact.
                </p>
              </div>
              <div className="photo-action-row">
                <Link to={trackTarget} className="btn btn-secondary">
                  Track by ID
                </Link>
                <Link to="/register" className="btn btn-primary">
                  Create Citizen Account
                </Link>
              </div>
            </div>

            {portalStats.areas.length > 0 && (
              <div className="coverage-chips-block">
                <strong className="small-text">Configured Service Zones:</strong>
                <div className="coverage-chips">
                  {portalStats.areas.map((area) => (
                    <span key={area.id} className="badge badge-reported">
                      {area.name}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </section>

        {/* --- Contact & Civic Help --- */}
        <section id="contact" className="landing-section">
          <div className="landing-section-head">
            <div>
              <span className="section-eyebrow">Contact &amp; Help</span>
              <h2>Civic Support &amp; Local Authority Directory</h2>
            </div>
          </div>

          <div className="equal-two-col">
            <article className="civic-card">
              <h3>Local Authority Offices</h3>
              {portalStats.subOffices.length === 0 ? (
                <p className="small-text muted">
                  Reports submitted outside mapped zones are automatically queued for administrator
                  routing to the appropriate Local Authority.
                </p>
              ) : (
                <ul className="office-directory-list">
                  {portalStats.subOffices.map((office) => (
                    <li key={office.id}>
                      <strong>{office.name}</strong>
                      <span className="badge">{office.code}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="small-text muted" style={{ marginBottom: 0 }}>
                Need help with an active report? Sign in to your Citizen Dashboard and open{" "}
                <strong>Help &amp; Support</strong> or check status anytime using your{" "}
                <code>WR-</code> Tracking ID.
              </p>
            </article>

            <article className="civic-card">
              <h3>Quick Portal Actions</h3>
              <p className="small-text muted">
                All citizens, field staff, Local Authority managers, and administrators sign in
                through one unified portal login—your dashboard opens automatically based on your
                account role.
              </p>
              <div className="photo-action-row" style={{ marginTop: "0.75rem" }}>
                <Link to={reportTarget} className="btn btn-primary">
                  Report Waste
                </Link>
                <Link to={trackTarget} className="btn btn-secondary">
                  Track a Report
                </Link>
                <Link to="/dashboard" className="btn btn-secondary">
                  Public Map
                </Link>
                <Link to="/login" className="btn btn-secondary">
                  Portal Login
                </Link>
              </div>
            </article>
          </div>
        </section>
      </div>

      {/* --- Footer --- */}
      <footer className="landing-footer">
        <div className="landing-footer-inner">
          <BrandLogo light />
          <div className="landing-footer-links">
            <Link to="/report">Report Waste</Link>
            <Link to="/track">Track a Report</Link>
            <Link to="/dashboard">Public Map</Link>
            <Link to="/login">Login</Link>
            <Link to="/register">Register</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
