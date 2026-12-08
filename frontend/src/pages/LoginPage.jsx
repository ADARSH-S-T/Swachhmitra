import { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import BrandLogo from "../components/BrandLogo";
import { ROLE_HOME, useAuth, VALID_ROLES } from "../context/AuthContext";

function resolvePostAuthDestination(role, rawTarget) {
  const fallback = ROLE_HOME[role] || "/";
  if (!rawTarget || typeof rawTarget !== "string") return fallback;
  const trimmed = rawTarget.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return fallback;
  if (trimmed === "/report" || trimmed.startsWith("/track") || trimmed === "/dashboard") {
    return trimmed;
  }
  const rolePrefix = ROLE_HOME[role];
  if (rolePrefix && (trimmed === rolePrefix || trimmed.startsWith(`${rolePrefix}/`))) {
    return trimmed;
  }
  return fallback;
}

export default function LoginPage() {
  const { user, authError, login, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const requestedReturn = searchParams.get("next") || location.state?.from || "";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (user) {
    const hasValidRole = Boolean(user.role && VALID_ROLES.includes(user.role));
    if (!hasValidRole) {
      return (
        <section className="civic-card auth-page-wrap">
          <div className="auth-brand-header">
            <BrandLogo />
          </div>
          <h1>Access Restricted</h1>
          <div className="alert-error" role="alert">
            Your account has no assigned role. Please contact an administrator.
          </div>
          <button type="button" className="btn btn-secondary" onClick={logout}>
            Sign Out
          </button>
        </section>
      );
    }

    const dest = resolvePostAuthDestination(user.role, requestedReturn);
    return (
      <section className="civic-card auth-page-wrap">
        <div className="auth-brand-header">
          <BrandLogo />
        </div>
        <h1>Already Signed In</h1>
        <p className="muted">
          Signed in as <strong>{user.name}</strong>.
        </p>
        <div className="photo-action-row">
          <button type="button" className="btn btn-primary" onClick={() => navigate(dest)}>
            Continue
          </button>
          <button type="button" className="btn btn-secondary" onClick={logout}>
            Sign Out
          </button>
        </div>
      </section>
    );
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!email.trim() || !password) {
      setError("Please enter both email and password.");
      return;
    }

    setSubmitting(true);
    try {
      const signedInUser = await login(email.trim(), password);
      if (!signedInUser?.role || !VALID_ROLES.includes(signedInUser.role)) {
        setError("Your account has no assigned role. Please contact an administrator.");
        return;
      }
      navigate(resolvePostAuthDestination(signedInUser.role, requestedReturn), { replace: true });
    } catch (err) {
      setError(err.message || "Login failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="civic-card auth-page-wrap">
      <div className="auth-brand-header">
        <BrandLogo />
      </div>

      <h1 style={{ fontSize: "1.35rem", marginBottom: "0.35rem" }}>Portal Sign In</h1>
      <p className="muted small-text" style={{ marginTop: 0 }}>
        Sign in with your SwachhMitra credentials. Your dashboard is selected automatically from
        your account.
      </p>

      {(error || authError) && (
        <div className="alert-error" role="alert">
          {error || authError}
        </div>
      )}

      <form onSubmit={handleSubmit} className="form-stack">
        <div className="field">
          <label htmlFor="login-email">Email Address</label>
          <input
            id="login-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="login-password">Password</label>
          <input
            id="login-password"
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Signing In..." : "Sign In"}
        </button>
      </form>

      <p className="small-text muted" style={{ marginTop: "1rem", marginBottom: 0 }}>
        New resident or citizen?{" "}
        <Link to="/register" state={requestedReturn ? { from: requestedReturn } : undefined}>
          Create a Citizen account
        </Link>
      </p>
    </section>
  );
}
