import { createContext, useContext, useEffect, useState } from "react";
import { apiRequest, AUTH_TOKEN_KEY } from "../api/client";

const AuthContext = createContext(null);

export const VALID_ROLES = ["admin", "sub_office", "collector", "citizen"];

export const ROLE_HOME = {
  admin: "/admin",
  sub_office: "/sub-office",
  collector: "/collector",
  citizen: "/citizen",
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [token, setToken] = useState(() => localStorage.getItem(AUTH_TOKEN_KEY) || "");
  const [loading, setLoading] = useState(Boolean(localStorage.getItem(AUTH_TOKEN_KEY)));
  const [authError, setAuthError] = useState("");

  useEffect(() => {
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    setAuthError("");
    apiRequest("/api/auth/me", { token })
      .then((data) => {
        setUser(data.user);
      })
      .catch((err) => {
        if (err?.status === 403) {
          setAuthError(
            err.message || "Your account has no assigned role. Please contact an administrator."
          );
        }
        localStorage.removeItem(AUTH_TOKEN_KEY);
        setToken("");
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, [token]);

  const login = async (email, password) => {
    setAuthError("");
    const data = await apiRequest("/api/auth/login", {
      method: "POST",
      body: { email, password },
      token: "",
    });
    if (!data.user?.role || !VALID_ROLES.includes(data.user.role)) {
      throw new Error("Your account has no assigned role. Please contact an administrator.");
    }
    localStorage.setItem(AUTH_TOKEN_KEY, data.token);
    setToken(data.token);
    setUser(data.user);
    return data.user;
  };

  const registerCitizen = async ({ name, email, password, phone }) => {
    setAuthError("");
    const data = await apiRequest("/api/auth/register", {
      method: "POST",
      body: { name, email, password, phone },
      token: "",
    });
    localStorage.setItem(AUTH_TOKEN_KEY, data.token);
    setToken(data.token);
    setUser(data.user);
    return data.user;
  };

  const logout = () => {
    localStorage.removeItem(AUTH_TOKEN_KEY);
    setToken("");
    setUser(null);
    setAuthError("");
  };

  return (
    <AuthContext.Provider value={{ user, token, loading, authError, login, registerCitizen, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
