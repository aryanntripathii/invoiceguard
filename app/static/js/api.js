const KEY = "invoiceguard_api_key";

export class ApiError extends Error {
  constructor({ code, message, request_id, status, details }) {
    super(message || code || "Request failed");
    this.code = code;
    this.request_id = request_id;
    this.status = status;
    this.details = details || [];
  }
}

export function getApiKey() {
  try {
    return sessionStorage.getItem(KEY) || "";
  } catch {
    return "";
  }
}

export function setApiKey(value) {
  try {
    if (value) sessionStorage.setItem(KEY, value);
    else sessionStorage.removeItem(KEY);
  } catch {
    /* ignore */
  }
}

export function clearApiKey() {
  setApiKey("");
}

export async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const key = getApiKey();
  if (key) headers.Authorization = `Bearer ${key}`;

  let body = options.body;
  if (body && !(body instanceof FormData) && typeof body === "object") {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(path, { ...options, headers, body });
  } catch {
    throw new ApiError({ code: "NETWORK", message: "Network failure — you may be offline", status: 0 });
  }
  if (res.status === 204) return null;

  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("text/csv") || contentType.includes("application/pdf") || contentType.startsWith("image/")) {
    if (!res.ok) {
      throw new ApiError({ code: "HTTP_ERROR", message: res.statusText, status: res.status });
    }
    return res;
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = data.error || {};
    if (res.status === 401) {
      clearApiKey();
      window.dispatchEvent(new CustomEvent("ig:unauthorized"));
    }
    let message = err.message || res.statusText;
    if (res.status === 429) {
      const retry = res.headers.get("Retry-After");
      if (path.startsWith("/v1/leads")) {
        message = "Too many attempts, try again later";
      } else if (retry) {
        message = `Slow down — try again in ${retry}s`;
      } else {
        message = message || "Slow down — rate limited";
      }
    }
    throw new ApiError({
      code: err.code || "HTTP_ERROR",
      message,
      request_id: err.request_id,
      status: res.status,
      details: err.details || [],
    });
  }
  return data;
}
