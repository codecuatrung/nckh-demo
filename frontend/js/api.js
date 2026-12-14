/** HTTP client cho /api/v1/* kèm Bearer token, upload binary (.xlsx), tải file (.xlsx/.pdf) và lỗi RFC 9457. */

const TOKEN_KEY = "vattutieuhao.accessToken";
const REFRESH_KEY = "vattutieuhao.refreshToken";

export function getToken() {
  try {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export function setToken(token) {
  try {
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore storage errors in private mode
  }
}

export function getRefreshToken() {
  try {
    return sessionStorage.getItem(REFRESH_KEY) || "";
  } catch {
    return "";
  }
}

export function setRefreshToken(token) {
  try {
    if (token) sessionStorage.setItem(REFRESH_KEY, token);
    else sessionStorage.removeItem(REFRESH_KEY);
  } catch {
    // ignore storage errors in private mode
  }
}

export function clearSession() {
  setToken("");
  setRefreshToken("");
}

let refreshPromise = null;
async function tryRefreshSession() {
  const refresh = getRefreshToken();
  if (!refresh) return false;
  if (!refreshPromise) {
    refreshPromise = fetch("/api/v1/auth/refresh", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refreshToken: refresh }),
    })
      .then(async (res) => {
        if (!res.ok) {
          clearSession();
          return false;
        }
        const data = await res.json();
        setToken(data.accessToken || "");
        setRefreshToken(data.refreshToken || "");
        return Boolean(data.accessToken);
      })
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

function authHeaders(extra = {}) {
  const headers = { ...extra };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

async function parseError(response) {
  const data = await response.json().catch(() => null);
  const traceId = (data && data.traceId) || response.headers.get("X-Request-Id") || "";
  let message =
    (data && typeof data.detail === "string" && data.detail) ||
    (data && typeof data.title === "string" && data.title) ||
    (response.status >= 500
      ? "Máy chủ chưa xử lý được yêu cầu. Hãy thử lại."
      : "Yêu cầu chưa hợp lệ.");
  if (response.status >= 500 && traceId && !message.includes(traceId)) {
    message = `${message} (Mã tra cứu: ${traceId})`;
  }
  const error = new Error(message);
  error.status = response.status;
  error.traceId = traceId;
  error.problem = data;
  return error;
}

export async function request(path, { method = "GET", body, auth = true, _retried = false } = {}) {
  const headers = auth ? authHeaders() : {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const url = path.startsWith("/") ? path : "/api/v1/" + path;
  let response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    const error = new Error("Không kết nối được máy chủ. Hãy thử lại.");
    error.status = 0;
    throw error;
  }
  if (response.status === 401 && auth && !_retried && !url.includes("/auth/")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) return request(path, { method, body, auth, _retried: true });
  }
  if (!response.ok) throw await parseError(response);
  return response.json().catch(() => null);
}

export async function apiUploadBinary(path, fileOrBlob, { _retried = false } = {}) {
  const url = path.startsWith("/") ? path : "/api/v1/" + path;
  const response = await fetch(url, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/octet-stream" }),
    body: fileOrBlob,
  });
  if (response.status === 401 && !_retried && !url.includes("/auth/")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) return apiUploadBinary(path, fileOrBlob, { _retried: true });
  }
  if (!response.ok) throw await parseError(response);
  return response.json();
}

async function triggerBlobDownload(response, fallbackFilename) {
  const blob = await response.blob();
  const disp = response.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : fallbackFilename;
  const blobUrl = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = blobUrl;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(blobUrl), 1500);
}

export async function apiDownloadPost(path, body, fallbackFilename, { _retried = false } = {}) {
  const url = path.startsWith("/") ? path : "/api/v1/" + path;
  const response = await fetch(url, {
    method: "POST",
    headers: authHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(body ?? {}),
  });
  if (response.status === 401 && !_retried && !url.includes("/auth/")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) return apiDownloadPost(path, body, fallbackFilename, { _retried: true });
  }
  if (!response.ok) throw await parseError(response);
  await triggerBlobDownload(response, fallbackFilename);
}

export async function apiDownloadGet(path, fallbackFilename, { _retried = false } = {}) {
  const url = path.startsWith("/") ? path : "/api/v1/" + path;
  const response = await fetch(url, {
    method: "GET",
    headers: authHeaders(),
  });
  if (response.status === 401 && !_retried && !url.includes("/auth/")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) return apiDownloadGet(path, fallbackFilename, { _retried: true });
  }
  if (!response.ok) throw await parseError(response);
  await triggerBlobDownload(response, fallbackFilename);
}

export const apiGet = (path) => request(path, { method: "GET" });
export const apiPost = (path, body) => request(path, { method: "POST", body });
export const apiPut = (path, body) => request(path, { method: "PUT", body });
export const apiPatch = (path, body) => request(path, { method: "PATCH", body });
export const apiDelete = (path) => request(path, { method: "DELETE" });
