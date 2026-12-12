const configuredApiUrl = import.meta.env.VITE_API_URL?.trim().replace(/\/$/, "");
const API_BASE = configuredApiUrl || "/api";
const AUTH_STORAGE_KEY = "hr_copilot_auth";

export function getStoredAuth() {
  try {
    const raw = sessionStorage.getItem(AUTH_STORAGE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveStoredAuth(auth) {
  if (!auth) {
    sessionStorage.removeItem(AUTH_STORAGE_KEY);
    return;
  }
  sessionStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(auth));
}

export async function request(path, options = {}) {
  const { headers = {}, auth = true, ...rest } = options;
  const stored = auth ? getStoredAuth() : null;
  const authHeader = stored?.access_token
    ? { Authorization: `Bearer ${stored.access_token}` }
    : {};

  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: {
      "Content-Type": "application/json",
      ...authHeader,
      ...headers,
    },
  });

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    if (response.status === 401 && auth) {
      saveStoredAuth(null);
    }
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? data.detail
        : response.statusText;
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  return data;
}

export function health() {
  return request("/health", { auth: false });
}

export function login(username, password) {
  return request("/auth/login", {
    method: "POST",
    auth: false,
    body: JSON.stringify({ username, password }),
  });
}

export function sendMessage(message, threadId) {
  return request("/chat", {
    method: "POST",
    body: JSON.stringify({ message, thread_id: threadId }),
  });
}

export function submitForm(threadId, action, values = {}, cancelled = false) {
  return request("/chat/form", {
    method: "POST",
    body: JSON.stringify({ thread_id: threadId, action, values, cancelled }),
  });
}

export function confirmAction(threadId, approved) {
  return request("/chat/confirm", {
    method: "POST",
    body: JSON.stringify({ thread_id: threadId, approved }),
  });
}

export function getPending() {
  return request("/manager/requests");
}

export function decide(requestId, decision, remark = "") {
  return request(`/manager/requests/${requestId}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision, remark }),
  });
}

export function listEmployees() {
  return request("/manager/employees");
}

export function addEmployee(payload) {
  return request("/manager/employees", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deactivateEmployee(userId) {
  return request(`/manager/employees/${userId}/deactivate`, {
    method: "POST",
  });
}

export function resetEmployeePassword(userId, password) {
  return request(`/manager/employees/${userId}/reset-password`, {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function setEmployeeBalances(userId, balances) {
  return request(`/manager/employees/${userId}/balances`, {
    method: "PUT",
    body: JSON.stringify(balances),
  });
}
