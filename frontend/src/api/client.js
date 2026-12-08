const API_BASE = import.meta.env.VITE_API_BASE_URL || "";
export const AUTH_TOKEN_KEY = "evsel_auth_token";

export function mediaUrl(path) {
  if (!path) return "";
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  if (path.startsWith("/api/media/")) {
    const token = localStorage.getItem(AUTH_TOKEN_KEY) || "";
    const sep = path.includes("?") ? "&" : "?";
    return token ? `${API_BASE}${path}${sep}token=${encodeURIComponent(token)}` : `${API_BASE}${path}`;
  }
  return `${API_BASE}${path}`;
}

export async function apiRequest(path, options = {}) {
  const { body, headers = {}, token, ...rest } = options;
  const finalHeaders = { ...headers };

  const storedToken = token ?? localStorage.getItem(AUTH_TOKEN_KEY);
  if (storedToken && !finalHeaders.Authorization) {
    finalHeaders.Authorization = `Bearer ${storedToken}`;
  }

  let finalBody = body;
  if (body && !(body instanceof FormData) && typeof body === "object") {
    finalHeaders["Content-Type"] = "application/json";
    finalBody = JSON.stringify(body);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: finalHeaders,
    body: finalBody,
  });

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : null;

  if (!response.ok) {
    const message = data?.error || `Request failed with status ${response.status}`;
    const err = new Error(message);
    err.status = response.status;
    err.data = data;
    throw err;
  }

  return data;
}
