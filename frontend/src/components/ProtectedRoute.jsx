import { Navigate, useLocation } from "react-router-dom";
import { useAuth, VALID_ROLES } from "../context/AuthContext";

export default function ProtectedRoute({ allowedRoles, children }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <section className="civic-card">
        <p className="muted">Verifying session...</p>
      </section>
    );
  }

  if (!user) {
    const from = `${location.pathname}${location.search}`;
    return <Navigate to="/login" replace state={{ from }} />;
  }

  if (!user.role || !VALID_ROLES.includes(user.role)) {
    return (
      <section className="civic-card">
        <div className="alert-error" role="alert">
          Your account has no assigned role. Please contact an administrator.
        </div>
      </section>
    );
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <section className="civic-card">
        <div className="alert-error" role="alert">
          Access denied. Your role ({user.role}) does not have permission to view this page.
        </div>
      </section>
    );
  }

  return children;
}
