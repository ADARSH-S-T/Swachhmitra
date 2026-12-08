import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import BrandLogo from "./BrandLogo";

const ROLE_TITLES = {
  citizen: "Citizen Portal",
  collector: "Field Staff Workspace",
  sub_office: "Local Authority Console",
  admin: "System Administration",
};

export default function AppShell({
  roleLabel,
  pageTitle,
  pageSubtitle,
  breadcrumbs = [],
  headerActions = null,
  sidebarItems = [],
  activeKey,
  onSelect,
  children,
}) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const handleNavClick = (item) => {
    setDrawerOpen(false);
    if (item.to) {
      navigate(item.to);
    } else if (onSelect) {
      onSelect(item.key);
    }
  };

  return (
    <div className="civic-app-shell">
      <header className="civic-topbar">
        <div className="civic-topbar-inner">
          <div className="civic-topbar-left">
            <button
              type="button"
              className="sidebar-toggle-btn"
              aria-label="Toggle navigation menu"
              aria-expanded={drawerOpen}
              onClick={() => setDrawerOpen((prev) => !prev)}
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" aria-hidden="true">
                <path
                  d="M4 6h16M4 12h16M4 18h16"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                />
              </svg>
            </button>
            <BrandLogo light />
          </div>

          <div className="civic-topbar-right">
            {user && (
              <div className="user-pill">
                <span className="user-pill-name">{user.name}</span>
                <span className="user-pill-role">
                  {roleLabel || ROLE_TITLES[user.role] || user.role}
                </span>
              </div>
            )}
            {user && (
              <button type="button" className="btn btn-topbar-outline btn-small" onClick={handleLogout}>
                Sign Out
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="civic-workspace">
        {drawerOpen && (
          <div
            className="sidebar-backdrop"
            aria-hidden="true"
            onClick={() => setDrawerOpen(false)}
          />
        )}

        <aside
          className={`civic-sidebar ${drawerOpen ? "open" : ""}`}
          aria-label="Workspace navigation"
        >
          <div className="sidebar-section-label">
            {roleLabel || ROLE_TITLES[user?.role] || "Navigation"}
          </div>
          <nav className="sidebar-nav">
            {sidebarItems.map((item) => {
              const isActive = activeKey === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  className={`sidebar-link ${isActive ? "active" : ""}`}
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => handleNavClick(item)}
                >
                  <span className="sidebar-link-text">{item.label}</span>
                  {typeof item.badge === "number" && item.badge > 0 && (
                    <span className={`sidebar-badge ${item.badgeTone || ""}`}>{item.badge}</span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="sidebar-footer-note">
            <strong>SwachhMitra</strong>
            <span>Urban Cleanliness &amp; Waste Management Portal</span>
          </div>
        </aside>

        <main className="civic-main">
          <div className="civic-page-header">
            <div>
              {breadcrumbs.length > 0 && (
                <nav className="breadcrumb-row" aria-label="Breadcrumb">
                  {breadcrumbs.map((crumb, idx) => (
                    <span key={crumb} className="breadcrumb-item">
                      {idx > 0 && <span aria-hidden="true">/</span>}
                      <span>{crumb}</span>
                    </span>
                  ))}
                </nav>
              )}
              <h1 className="civic-page-title">{pageTitle}</h1>
              {pageSubtitle && <p className="civic-page-subtitle">{pageSubtitle}</p>}
            </div>
            {headerActions && <div className="civic-header-actions">{headerActions}</div>}
          </div>

          <div className="civic-content">{children}</div>
        </main>
      </div>
    </div>
  );
}
