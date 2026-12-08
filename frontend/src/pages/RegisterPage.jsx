import { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import BrandLogo from "../components/BrandLogo";
import { ROLE_HOME, useAuth } from "../context/AuthContext";

function resolveCitizenReturn(rawTarget) {
  if (!rawTarget || typeof rawTarget !== "string") return "/citizen";
  const trimmed = rawTarget.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return "/citizen";
  if (
    trimmed === "/report" ||
    trimmed.startsWith("/track") ||
    trimmed === "/dashboard" ||
    trimmed === "/citizen" ||
    trimmed.startsWith("/citizen/")
  ) {
    return trimmed;
  }
  return "/citizen";
}

export default function RegisterPage() {
  const { user, registerCitizen } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const requestedReturn = searchParams.get("next") || location.state?.from || "";

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (user) {
    const fallbackHome = ROLE_HOME[user.role] || "/";
    return (
      <section className="civic-card auth-page-wrap">
        <div className="auth-brand-header">
          <BrandLogo />
        </div>
        <h1>Account Active</h1>
        <p className="muted">You are already signed in as {user.name}.</p>
        <Link to={fallbackHome} className="btn btn-primary">
          Go to Dashboard
        </Link>
      </section>
    );
  }

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError("");

    if (!name.trim() || !email.trim() || !password) {
      setError("Name, email, and password are required.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await registerCitizen({
        name: name.trim(),
        email: email.trim(),
        phone: phone.trim(),
        password,
      });
      navigate(resolveCitizenReturn(requestedReturn), { replace: true });
    } catch (err) {
      setError(err.message || "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="civic-card auth-page-wrap">
      <div className="auth-brand-header">
        <BrandLogo />
      </div>
      <h1 style={{ fontSize: "1.35rem", marginBottom: "0.35rem" }}>Create Citizen Account</h1>
      <p className="muted small-text" style={{ marginTop: 0 }}>
        Register with SwachhMitra to submit waste reports, track cleanup progress, and view your
        verified community contributions.
      </p>

      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="form-stack">
        <div className="field">
          <label htmlFor="reg-name">Full Name</label>
          <input
            id="reg-name"
            type="text"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="reg-email">Email</label>
          <input
            id="reg-email"
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="reg-phone">Phone (Optional)</label>
          <input
            id="reg-phone"
            type="text"
            autoComplete="tel"
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="reg-password">Password (minimum 8 characters)</label>
          <input
            id="reg-password"
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </div>
        <div className="field">
          <label htmlFor="reg-confirm">Confirm Password</label>
          <input
            id="reg-confirm"
            type="password"
            autoComplete="new-password"
            minLength={8}
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            required
          />
        </div>
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Creating Account..." : "Create Citizen Account"}
        </button>
      </form>

      <p className="small-text muted" style={{ marginTop: "1rem", marginBottom: 0 }}>
        Already have an account?{" "}
        <Link to="/login" state={requestedReturn ? { from: requestedReturn } : undefined}>
          Sign In
        </Link>
      </p>
    </section>
  );
}
