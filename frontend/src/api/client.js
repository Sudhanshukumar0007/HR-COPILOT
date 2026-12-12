const API_BASE = "/api";

export async function request(path, options = {}) {
  const { headers = {}, ...rest } = options;
  const response = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: {
      "Content-Type": "application/json",
      ...headers,
    },
  });

  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json")
    ? await response.json()
    : await response.text();

  if (!response.ok) {
    const detail =
      typeof data === "object" && data !== null && "detail" in data
        ? data.detail
        : response.statusText;
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  return data;
}

export function health() {
  return request("/health");
}
