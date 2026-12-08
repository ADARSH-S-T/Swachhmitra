import { useEffect, useState } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router-dom";
import { ROLE_HOME, useAuth, VALID_ROLES } from "../context/AuthContext";
import BrandLogo from "./BrandLogo";

const NAV_ITEMS = [
  { label: "Home", to: "/" },
  { label: "About", to: "/#about", hash: "about" },
  { label: "How It Works", to: "/#how-it-works", hash: "how-it-works" },
  { label: "Services", to: "/#services", hash: "services" },
  { label: "Contact", to: "/#contact", hash: "contact" },
];

export default function Navbar({ floating = false }) {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname, location.hash]);

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  const handleAnchorNav = (event, item) => {
    setMenuOpen(false);
    if (!item.hash) return;
    if (location.pathname === "/") {
      event.preventDefault();
      const target = document.getElementById(item.hash);
      if (target) {
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      if (location.hash !== `#${item.hash}`) {
        window.history.replaceState(null, "", `/#${item.hash}`);
      }
    }
  };

  const hasValidRole = Boolean(user?.role && VALID_ROLES.includes(user.role));
  const brandTarget = user && hasValidRole ? ROLE_HOME[user.role] : "/";
  const activeHash = location.pathname === "/" ? location.hash.replace("#", "") : "";

  return (
    <header className={floating ? "public-navbar-wrap public-navbar-floating" : "public-navbar-wrap public-navbar-sticky"}>
      <div className="public-navbar-pill">
        <Link to={brandTarget} className="brand-anchor" aria-label="SwachhMitra Home">
          <BrandLogo compact={floating} />
        </Link>

        <button
          type="button"
          className="public-nav-toggle"
          aria-label="Toggle navigation menu"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((prev) => !prev)}
        >
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none" aria-hidden="true">
            <path
              d={menuOpen ? "M6 6L18 18M18 6L6 18" : "M4 6h16M4 12h16M4 18h16"}
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
        </button>

        <nav className={`public-nav-links ${menuOpen ? "open" : ""}`} aria-label="Main navigation">
          {NAV_ITEMS.map((item) => {
            const isActive = item.hash
              ? activeHash === item.hash
              : location.pathname === "/" && !activeHash;
            return (
              <Link
                key={item.label}
                to={item.to}
                onClick={(e) => handleAnchorNav(e, item)}
                className={`public-nav-link ${isActive ? "active" : ""}`}
              >
                {item.label}
              </Link>
            );
          })}

          {!floating && (
            <NavLink
              to="/dashboard"
              className={({ isActive }) => `public-nav-link ${isActive ? "active" : ""}`}
            >
              Public Map
            </NavLink>
          )}

          <div className="public-nav-actions">
            {!user && (
              <Link to="/login" className="btn btn-primary public-login-pill">
                Login
              </Link>
            )}

            {user && hasValidRole && (
              <Link to={ROLE_HOME[user.role]} className="btn btn-primary public-login-pill">
                My Dashboard
              </Link>
            )}

            {user && (
              <button type="button" className="btn btn-secondary btn-small" onClick={handleLogout}>
                Sign Out
              </button>
            )}
          </div>
        </nav>
      </div>
    </header>
  );
}
