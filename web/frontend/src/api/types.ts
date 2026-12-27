export interface User {
  id: number;
  email: string;
  name: string;
  role: "member" | "reviewer";
  default_job_type: "planner" | "designer";
  is_verified: boolean;
  created_at: string;
}

export type ConfirmJobType = "planner" | "designer";
export type ConfirmStatus = "draft" | "pending" | "approved" | "needs_fix";

export interface ConfirmReview {
  // "resubmitted"는 팀장의 판단이 아니라, 담당자가 반려 건을 재제출하며
  // 남긴 코멘트 로그다.
  action: "approved" | "needs_fix" | "resubmitted";
  comment: string | null;
  created_at: string;
  reverted: boolean;
  reviewer_name: string | null;
}

export interface ConfirmRequest {
  id: number;
  task_name: string;
  task_url: string | null;
  file_path: string | null;
  memo: string | null;
  job_type: ConfirmJobType;
  status: ConfirmStatus;
  requester_id: number;
  requester_name: string;
  created_at: string;
  updated_at: string;
  reviews: ConfirmReview[];
}

export type GenerationStatus = "pending" | "running" | "done" | "error" | "needs_review";

export interface Generation {
  id: number;
  month: string;
  source_filename: string;
  status: GenerationStatus;
  current_step: number;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface WireframeGeneration {
  id: number;
  source_filename: string;
  page_id: string;
  page_title: string | null;
  status: "queued" | "running" | "done" | "error";
  model: string | null;
  cost_usd: number | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  has_edits: boolean;
  edited_at: string | null;
}

export interface ProgressEvent {
  status: GenerationStatus;
  step: number;
  error_message: string | null;
}

export interface AccessLog {
  id: number;
  email: string;
  ip_address: string;
  occurred_at: string;
}

export interface SiteVisit {
  id: number;
  ip_address: string;
  path: string;
  occurred_at: string;
}
