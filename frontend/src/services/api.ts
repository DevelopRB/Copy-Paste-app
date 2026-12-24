const TOKEN_KEY = "filetrack_token";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && !path.endsWith("/auth/login")) {
    clearToken();
    if (!window.location.pathname.startsWith("/login")) {
      window.location.assign("/login");
    }
  }
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const body = await response.json();
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* response had no JSON body */
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export function timezoneOffsetMinutes(): number {
  return new Date().getTimezoneOffset();
}

export function formatStamp(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" }).format(new Date(value));
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(value));
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat(undefined, { timeStyle: "medium" }).format(new Date(value));
}

export function formatSize(bytes: number | null | undefined): string {
  if (bytes == null) return "—";
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function activityLabel(eventType: string): string {
  const labels: Record<string, string> = {
    FILE_ADDED: "Added",
    FILE_MODIFIED: "Modified",
    FILE_DELETED: "Deleted",
    FILE_REPLACED: "Replaced",
    FILE_MOVED: "Moved",
    FILE_RENAMED: "Renamed",
    MONITORING_GAP: "Monitoring gap",
    FOLDER_CREATED: "Folder created",
    FOLDER_DELETED: "Folder deleted",
    FOLDER_RENAMED: "Folder renamed",
    FOLDER_MOVED: "Folder moved",
    NAS_DISCONNECTED: "Disconnected",
    NAS_RECONNECTED: "Reconnected",
  };
  return labels[eventType] ?? eventType;
}

export function recordLabel(recordClass: string): string {
  if (recordClass === "reconciled") return "Reconciled";
  if (recordClass === "delayed_upload") return "Uploaded later";
  return "Observed";
}

export async function downloadAuthorized(path: string, filename: string): Promise<void> {
  const headers = new Headers();
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(path, { headers });
  if (!response.ok) {
    throw new ApiError(response.status, "Export failed");
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export async function downloadReport(params: URLSearchParams, filename: string): Promise<void> {
  return downloadAuthorized(`/api/reports/export?${params.toString()}`, filename);
}
