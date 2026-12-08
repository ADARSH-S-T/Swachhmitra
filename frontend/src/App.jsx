import { Route, Routes, useLocation } from "react-router-dom";
import Navbar from "./components/Navbar";
import ProtectedRoute from "./components/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import AdminPage from "./pages/AdminPage";
import CitizenPage from "./pages/CitizenPage";
import CollectorPage from "./pages/CollectorPage";
import DashboardPage from "./pages/DashboardPage";
import HomePage from "./pages/HomePage";
import LoginPage from "./pages/LoginPage";
import PublicReportPage from "./pages/PublicReportPage";
import PublicTrackPage from "./pages/PublicTrackPage";
import RegisterPage from "./pages/RegisterPage";
import SubOfficePage from "./pages/SubOfficePage";

const WORKSPACE_PREFIXES = ["/citizen", "/admin", "/sub-office", "/collector"];

function AppLayout() {
  const location = useLocation();
  const isWorkspaceRoute = WORKSPACE_PREFIXES.some(
    (prefix) => location.pathname === prefix || location.pathname.startsWith(`${prefix}/`)
  );
  const isHomeRoute = location.pathname === "/";

  return (
    <div className="app-shell">
      {!isWorkspaceRoute && <Navbar floating={isHomeRoute} />}
      <main className={isWorkspaceRoute ? "workspace-root" : isHomeRoute ? "landing-root" : "container"}>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/report" element={<PublicReportPage />} />
          <Route path="/track" element={<PublicTrackPage />} />
          <Route path="/track/:publicId" element={<PublicTrackPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          <Route
            path="/citizen"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="home" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/citizen/contribute"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="contribute" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/citizen/track"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="track" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/citizen/track/:publicId"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="track" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/citizen/contributions"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="contributions" />
              </ProtectedRoute>
            }
          />
          <Route
            path="/citizen/help"
            element={
              <ProtectedRoute allowedRoles={["citizen"]}>
                <CitizenPage section="help" />
              </ProtectedRoute>
            }
          />

          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={["admin"]}>
                <AdminPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/sub-office"
            element={
              <ProtectedRoute allowedRoles={["sub_office"]}>
                <SubOfficePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/collector"
            element={
              <ProtectedRoute allowedRoles={["collector"]}>
                <CollectorPage />
              </ProtectedRoute>
            }
          />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <AppLayout />
    </AuthProvider>
  );
}
