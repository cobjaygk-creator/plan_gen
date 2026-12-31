import type { ConfirmJobType, ConfirmRequest, User, Generation, AccessLog, SiteVisit, WireframeGeneration } from "./types";
import type { EditSaveResult, Patch, WireframeAnalysis, WireframeJob, WireframeRecord } from "../features/wireframe/types";
import type { CollectionHistory } from "../features/collection-history/types";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const isFormData = options.body instanceof FormData;
  const res = await fetch(path, {
    credentials: "include",
    ...options,
    headers: isFormData
      ? options.headers
      : { "Content-Type": "application/json", ...(options.headers ?? {}) },
  });

  if (!res.ok) {
    let detail = `요청이 실패했습니다 (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = body.detail;
    } catch {
      // response wasn't JSON — keep the generic message
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    request<User>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => request<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  me: () => request<User>("/auth/me"),
  register: (email: string, password: string, name: string, defaultJobType: ConfirmJobType) =>
    request<{ message: string }>("/auth/register", {
      method: "POST", body: JSON.stringify({ email, password, name, default_job_type: defaultJobType }),
    }),
  resendVerification: (email: string) =>
    request<{ message: string }>("/auth/resend-verification", { method: "POST", body: JSON.stringify({ email }) }),
  forgotPassword: (email: string) =>
    request<{ message: string }>("/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  resetPassword: (token: string, newPassword: string) =>
    request<{ message: string }>("/auth/reset-password", {
      method: "POST", body: JSON.stringify({ token, new_password: newPassword }),
    }),
  changePassword: (currentPassword: string, newPassword: string) =>
    request<{ message: string }>("/auth/change-password", {
      method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),
  getCollectionHistory: () => request<CollectionHistory>("/event-bench/collection-history"),
  listAccessLogs: () => request<AccessLog[]>("/auth/access-logs"),
  listSiteVisits: () => request<SiteVisit[]>("/auth/site-visits"),
  listUsers: () => request<User[]>("/auth/users"),
  resetUserPassword: (userId: number) =>
    request<{ password: string }>(`/auth/users/${userId}/reset-password`, { method: "POST" }),

  listGenerations: () => request<Generation[]>("/generations"),
  listWireframeHistory: () => request<WireframeGeneration[]>("/wireframe/history"),
  wireframeDownloadUrl: (id: number, version: "original" | "edited" = "original") =>
    `/wireframe/history/${id}/download?version=${version}`,
  wireframeZipUrl: (ids: number[], version: "original" | "edited" = "edited") =>
    `/wireframe/export?ids=${ids.join(",")}&version=${version}`,
  getWireframeRecord: (id: number) => request<WireframeRecord>(`/wireframe/history/${id}`),
  saveWireframeEdits: (id: number, patches: Patch[]) =>
    request<EditSaveResult>(`/wireframe/history/${id}/edits`, { method: "PUT", body: JSON.stringify({ patches }) }),
  getGeneration: (id: number) => request<Generation>(`/generations/${id}`),
  createGeneration: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Generation>("/generations", { method: "POST", body: form });
  },
  analyzeWireframe: (file: File, instruction = "") => {
    const form = new FormData();
    form.append("file", file);
    form.append("instruction", instruction);
    return request<WireframeAnalysis>("/wireframe/analyze", { method: "POST", body: form });
  },
  generateWireframe: (file: File, pageId: string, instruction = "") => {
    const form = new FormData();
    form.append("file", file);
    form.append("page_id", pageId);
    form.append("instruction", instruction);
    return request<{ jobId: string; historyId: number }>("/wireframe/generate", { method: "POST", body: form });
  },
  getWireframeJob: (jobId: string) => request<WireframeJob>(`/wireframe/jobs/${jobId}`),
  downloadUrl: (id: number) => `/generations/${id}/download`,
  streamUrl: (id: number) => `/generations/${id}/stream`,

  createConfirmRequest: (body: {
    task_name: string; task_url?: string; file_path?: string; memo?: string; job_type?: ConfirmJobType;
  }) => request<ConfirmRequest>("/confirm-requests", { method: "POST", body: JSON.stringify(body) }),
  updateConfirmDraft: (id: number, body: {
    task_name: string; task_url?: string; file_path?: string; memo?: string; job_type?: ConfirmJobType;
  }) => request<ConfirmRequest>(`/confirm-requests/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  submitConfirmRequest: (id: number) =>
    request<ConfirmRequest>(`/confirm-requests/${id}/submit`, { method: "POST" }),
  deleteConfirmRequest: (id: number) =>
    request<void>(`/confirm-requests/${id}`, { method: "DELETE" }),
  listMyConfirmRequests: () => request<ConfirmRequest[]>("/confirm-requests/mine"),
  listAllConfirmRequests: () => request<ConfirmRequest[]>("/confirm-requests"),
  reviewConfirmRequest: (id: number, action: "approved" | "needs_fix", comment?: string) =>
    request<ConfirmRequest>(`/confirm-requests/${id}/review`, {
      method: "POST", body: JSON.stringify({ action, comment }),
    }),
  resubmitConfirmRequest: (id: number, body: {
    task_name: string; task_url?: string; file_path?: string; memo?: string; job_type?: ConfirmJobType;
  }) => request<ConfirmRequest>(`/confirm-requests/${id}/resubmit`, { method: "POST", body: JSON.stringify(body) }),
  revertConfirmRequest: (id: number) =>
    request<ConfirmRequest>(`/confirm-requests/${id}/revert`, { method: "POST" }),
  uploadConfirmCommentImage: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ url: string }>("/confirm-requests/uploads", { method: "POST", body: form });
  },
};
