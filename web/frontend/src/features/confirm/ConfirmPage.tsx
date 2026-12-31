import { useEffect, useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useAuth } from "../../auth/AuthContext";
import { api, ApiError } from "../../api/client";
import type { ConfirmJobType, ConfirmRequest, ConfirmReview, ConfirmStatus } from "../../api/types";
import "./confirm.css";

// 코멘트에 붙인 이미지는 본문 텍스트 안에 "![img](url)" 토큰으로 끼워
// 저장한다 — 별도 첨부 테이블 없이 기존 Text 컬럼 그대로 재사용하기 위함.
const COMMENT_IMAGE_RE = /!\[img\]\(([^)]+)\)/g;

function CommentText({ text }: { text: string }) {
  const parts = text.split(COMMENT_IMAGE_RE);
  return (
    <>
      {parts.map((part, i) =>
        i % 2 === 1 ? (
          <img key={i} src={part} alt="첨부 이미지" className="confirm-comment-image" />
        ) : (
          part && <span key={i}>{part}</span>
        )
      )}
    </>
  );
}

function CommentEditor({
  value, onChange, placeholder,
}: {
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
}) {
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);

  async function attachImage(file: File) {
    setUploading(true);
    setUploadError(null);
    try {
      const { url } = await api.uploadConfirmCommentImage(file);
      onChange(`${value}${value && !value.endsWith("\n") ? "\n" : ""}![img](${url})\n`);
    } catch (err) {
      setUploadError(err instanceof ApiError ? err.message : "이미지 업로드에 실패했습니다.");
    } finally {
      setUploading(false);
    }
  }

  function handlePaste(e: React.ClipboardEvent<HTMLTextAreaElement>) {
    const item = Array.from(e.clipboardData.items).find((i) => i.type.startsWith("image/"));
    if (!item) return;
    const file = item.getAsFile();
    if (!file) return;
    e.preventDefault();
    void attachImage(file);
  }

  function handleDrop(e: React.DragEvent<HTMLTextAreaElement>) {
    const file = Array.from(e.dataTransfer.files).find((f) => f.type.startsWith("image/"));
    if (!file) return;
    e.preventDefault();
    void attachImage(file);
  }

  const images = Array.from(value.matchAll(COMMENT_IMAGE_RE)).map((m) => m[1]);
  const textOnly = value.replace(COMMENT_IMAGE_RE, "").trim();

  return (
    <div className="confirm-comment-editor">
      <textarea
        placeholder={placeholder}
        value={textOnly}
        onChange={(e) => {
          const attachments = images.map((url) => `![img](${url})`).join("\n");
          onChange(attachments ? `${e.target.value}\n${attachments}` : e.target.value);
        }}
        onPaste={handlePaste}
        onDrop={handleDrop}
        onDragOver={(e) => e.preventDefault()}
      />
      <div className="confirm-comment-editor-hint">
        {uploading ? "이미지 업로드 중..." : "스크린샷을 붙여넣거나(Ctrl+V) 끌어다 놓으면 첨부됩니다."}
      </div>
      {uploadError && <div className="error-text">{uploadError}</div>}
      {images.length > 0 && (
        <div className="confirm-comment-editor-previews">
          {images.map((url, i) => (
            <div key={url} className="confirm-comment-editor-preview">
              <img src={url} alt="첨부 이미지" />
              <button
                type="button"
                className="confirm-comment-editor-preview-remove"
                onClick={() => {
                  const next = images.filter((_, idx) => idx !== i);
                  const attachments = next.map((u) => `![img](${u})`).join("\n");
                  onChange(attachments ? `${textOnly}\n${attachments}` : textOnly);
                }}
              >
                ✕
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

const JOB_TYPE_LABEL: Record<ConfirmJobType, string> = { planner: "기획", designer: "디자인" };
const STATUS_LABEL: Record<ConfirmStatus, string> = {
  draft: "초안", pending: "컨펌대기", approved: "컨펌완료", needs_fix: "수정요청",
};

// 업무 URL은 항상 사내 업무요청 게시판(work.actoz.com) 링크라서, 사용자는
// 업무번호만 입력하고 전체 URL은 여기서 조립한다.
const WORK_URL_PREFIX = "https://work.actoz.com/project/my/";

function workNumberFromUrl(url: string): string {
  return url.startsWith(WORK_URL_PREFIX) ? url.slice(WORK_URL_PREFIX.length) : url;
}

function workUrlFromNumber(numberOrUrl: string): string {
  const trimmed = numberOrUrl.trim();
  if (!trimmed) return "";
  // 숫자만 입력했으면 업무번호로 보고 URL을 조립하고, 이미 URL을 붙여넣은
  // 경우(과거 데이터 재제출 등)는 그대로 둔다.
  return /^\d+$/.test(trimmed) ? `${WORK_URL_PREFIX}${trimmed}` : trimmed;
}

function formatDateTime(value: string): string {
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  }).format(new Date(value));
}

const PAGE_SIZE = 16;

// 자정 기준 일수 차이 — 시각은 무시하고 "오늘/어제/2일전"을 달력 날짜로
// 가른다.
function daysAgo(value: string): number {
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  return Math.round((startOfDay(new Date()) - startOfDay(new Date(value))) / 86_400_000);
}

// 컨펌완료 건을 "언제 처리됐는지" 기준으로 묶으려면 등록일(created_at)이
// 아니라 실제 컨펌 처리 시각이 필요하다 — 마지막 비취소 컨펌완료 이력을
// 찾고, 없으면(이론상 approved인데 기록이 없는 경우) updated_at으로 대체.
function approvedAt(request: ConfirmRequest): string {
  const last = [...request.reviews].reverse().find((r) => !r.reverted && r.action === "approved");
  return last ? last.created_at : request.updated_at;
}

function approvedBucket(request: ConfirmRequest): 0 | 1 | 2 | 3 {
  const d = daysAgo(approvedAt(request));
  if (d <= 0) return 0;
  if (d === 1) return 1;
  if (d === 2) return 2;
  return 3;
}

function approvedYearOf(request: ConfirmRequest): number {
  return new Date(approvedAt(request)).getFullYear();
}

// 폼은 세 가지 쓰임새로 재사용된다 — 새로 작성(create, 저장하면 초안),
// 초안 수정(edit-draft, 저장해도 여전히 초안), 반려 건 재승인 요청
// (resubmit, 저장하면 바로 대기 상태로 올라간다). 버튼 문구와 제출 동작이
// 쓰임새마다 달라 mode로 구분한다.
type FormMode = "create" | "edit-draft" | "resubmit";

// 파일 경로는 최대 3개까지 등록할 수 있다 — DB/API는 여전히 file_path
// 문자열 하나라서, 줄바꿈으로 join/split해 배열처럼 다룬다(백엔드 스키마
// 변경 없이 프런트에서만 "최대 3개" UI를 얹는 방식).
const MAX_FILE_PATHS = 3;
type FilePaths = string[];

function filePathsFromString(value: string | null): FilePaths {
  const paths = (value ?? "").split("\n").map((p) => p.trim()).filter(Boolean);
  const padded = [...paths];
  while (padded.length < MAX_FILE_PATHS) padded.push("");
  return padded.slice(0, MAX_FILE_PATHS);
}

function filePathsToString(paths: FilePaths): string {
  return paths.map((p) => p.trim()).filter(Boolean).join("\n");
}

interface FormState {
  mode: FormMode;
  id: number | null; // create면 null
  job_type: ConfirmJobType;
  task_name: string;
  task_url: string;
  file_paths: FilePaths;
  memo: string;
  // 팀장이 이 건을 반려하며 남긴 코멘트 — 재제출 폼에서만 참고용으로
  // 읽기 전용 표시한다. 폼 제출 바디에는 포함되지 않는다.
  reviewComment: string | null;
}

function lastActiveNeedsFixComment(request: ConfirmRequest): string | null {
  const last = [...request.reviews].reverse().find((r) => !r.reverted);
  return last && last.action === "needs_fix" ? last.comment : null;
}

function emptyForm(defaultJobType: ConfirmJobType): FormState {
  return {
    mode: "create", id: null, job_type: defaultJobType, task_name: "", task_url: "",
    file_paths: filePathsFromString(null), memo: "", reviewComment: null,
  };
}

function requestToForm(request: ConfirmRequest, mode: FormMode): FormState {
  return {
    mode,
    id: request.id,
    job_type: request.job_type,
    task_name: request.task_name,
    task_url: request.task_url ?? "",
    file_paths: filePathsFromString(request.file_path),
    // 재제출(resubmit)은 반려 사유를 반영해 다시 작업한 뒤 올리는 것이라
    // 이전 메모를 그대로 들고 오면 안 지운 채 섞여 버린다 — 새로 쓰게
    // 비운다. 초안 수정(edit-draft)은 그대로 이어서 고치는 거라 유지.
    memo: mode === "resubmit" ? "" : request.memo ?? "",
    reviewComment: mode === "resubmit" ? lastActiveNeedsFixComment(request) : null,
  };
}

const FORM_TITLE: Record<FormMode, string> = {
  create: "컨펌 요청 작성", "edit-draft": "초안 수정", resubmit: "반려 건 재컨펌 요청",
};
const FORM_SUBMIT_LABEL: Record<FormMode, string> = {
  create: "초안완료", "edit-draft": "초안완료", resubmit: "재컨펌 요청",
};

function RequestForm({
  form, onChange, onSubmit, onCancel, submitting, error,
}: {
  form: FormState;
  onChange: (next: FormState) => void;
  onSubmit: () => void;
  onCancel: (() => void) | null;
  submitting: boolean;
  error: string | null;
}) {
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onSubmit();
  }

  return (
    <form className="confirm-card" onSubmit={handleSubmit}>
      <h2>{FORM_TITLE[form.mode]}</h2>
      {form.reviewComment && (
        <div className="confirm-review-comment-box">
          <span className="confirm-review-comment-label">팀장 수정요청 코멘트</span>
          <p><CommentText text={form.reviewComment} /></p>
        </div>
      )}
      <div className="confirm-field">
        <label>구분</label>
        <select value={form.job_type} onChange={(e) => onChange({ ...form, job_type: e.target.value as ConfirmJobType })}>
          <option value="planner">기획</option>
          <option value="designer">디자인</option>
        </select>
      </div>
      <div className="confirm-field">
        <label>업무명</label>
        <input
          value={form.task_name}
          onChange={(e) => onChange({ ...form, task_name: e.target.value })}
          placeholder="메인 배너 리뉴얼"
          required
        />
      </div>
      <div className="confirm-field">
        <label>업무번호</label>
        <input
          value={workNumberFromUrl(form.task_url)}
          onChange={(e) => onChange({ ...form, task_url: workUrlFromNumber(e.target.value) })}
          placeholder="23367"
          inputMode="numeric"
          required
        />
      </div>
      <div className="confirm-field">
        <label>파일 경로</label>
        {form.file_paths.map((path, i) => (
          <input
            key={i}
            value={path}
            onChange={(e) => {
              const next = [...form.file_paths];
              next[i] = e.target.value;
              onChange({ ...form, file_paths: next });
            }}
            placeholder={i === 0 ? "/project/assets/banner.psd" : `파일 경로 ${i + 1}`}
            className={i > 0 ? "confirm-field-extra-input" : undefined}
          />
        ))}
      </div>
      <div className="confirm-field">
        <label>메모 (선택)</label>
        <textarea
          value={form.memo}
          onChange={(e) => onChange({ ...form, memo: e.target.value })}
          style={{ minHeight: 48 }}
        />
      </div>
      {error && <div className="error-text">{error}</div>}
      <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}>
        {onCancel && (
          <button type="button" className="btn btn-ghost" onClick={onCancel}>
            취소
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "저장 중..." : FORM_SUBMIT_LABEL[form.mode]}
        </button>
      </div>
    </form>
  );
}

const HISTORY_ACTION_LABEL: Record<ConfirmReview["action"], string> = {
  approved: "컨펌완료", needs_fix: "수정요청", resubmitted: "재컨펌 요청",
};

type HistoryEntry =
  | { kind: "submitted"; created_at: string; requester_name: string }
  | { kind: "review"; review: ConfirmReview };

function FilePathsModal({
  paths, onCopy, onClose,
}: {
  paths: string[];
  onCopy: (path: string) => void;
  onClose: () => void;
}) {
  // 버튼마다 따로 복사 여부를 들고 있어야 한다 — 하나로 공유하면 아무
  // 경로나 복사해도 전체 버튼이 동시에 체크 표시로 바뀐다.
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);

  function handleCopy(i: number, path: string) {
    onCopy(path);
    setCopiedIndex(i);
    setTimeout(() => setCopiedIndex((cur) => (cur === i ? null : cur)), 1500);
  }

  return (
    <div className="confirm-modal-overlay" onClick={onClose}>
      <div className="confirm-modal" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-modal-head">
          <h3>파일 경로</h3>
          <button type="button" className="confirm-modal-close" onClick={onClose} aria-label="닫기">
            ✕
          </button>
        </div>
        <div className="confirm-modal-body">
          {paths.map((path, i) => (
            <div key={i} className="confirm-path-item">
              <span className="confirm-path-text">{path}</span>
              <button
                type="button"
                className="btn btn-ghost btn-sm confirm-path-copy-btn"
                onClick={() => handleCopy(i, path)}
                aria-label="복사"
              >
                {copiedIndex === i ? "✓" : "복사"}
              </button>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function HistoryModal({ request, onClose }: { request: ConfirmRequest; onClose: () => void }) {
  // "이 요청이 언제 시작돼 어떤 과정을 거쳤는지"를 보여준다 — reviews에는
  // 등록(제출) 자체는 안 남기 때문에 맨 앞에 합성 항목으로 붙이고, 최신
  // 항목이 위로 오도록 전체를 역순으로 보여준다(request.reviews는
  // created_at 오름차순이라 뒤집으면 최신순이 된다).
  const entries: HistoryEntry[] = [
    { kind: "submitted" as const, created_at: request.created_at, requester_name: request.requester_name },
    ...request.reviews.map((review): HistoryEntry => ({ kind: "review", review })),
  ].reverse();

  return (
    <div className="confirm-modal-overlay" onClick={onClose}>
      <div className="confirm-modal" onClick={(e) => e.stopPropagation()}>
        <div className="confirm-modal-head">
          <h3>처리 이력</h3>
          <button type="button" className="confirm-modal-close" onClick={onClose} aria-label="닫기">
            ✕
          </button>
        </div>
        <div className="confirm-modal-body">
          {entries.map((entry, i) =>
            entry.kind === "submitted" ? (
              <div key={i} className="confirm-history-item submitted">
                <div className="confirm-history-item-head">
                  <span className="confirm-history-action">컨펌요청이 되었습니다</span>
                  <span className="confirm-history-date">{formatDateTime(entry.created_at)}</span>
                </div>
                <p className="confirm-history-reviewer">{entry.requester_name}</p>
              </div>
            ) : (
              <div
                key={i}
                className={`confirm-history-item ${entry.review.action}${entry.review.reverted ? " reverted" : ""}`}
              >
                <div className="confirm-history-item-head">
                  <span className="confirm-history-action">
                    {HISTORY_ACTION_LABEL[entry.review.action]}
                    {entry.review.reverted && <span className="confirm-history-reverted-tag">취소됨</span>}
                  </span>
                  <span className="confirm-history-date">{formatDateTime(entry.review.created_at)}</span>
                </div>
                {entry.review.reviewer_name && <p className="confirm-history-reviewer">{entry.review.reviewer_name}</p>}
                {entry.review.comment && (
                  <p className="confirm-history-comment"><CommentText text={entry.review.comment} /></p>
                )}
              </div>
            ),
          )}
        </div>
      </div>
    </div>
  );
}

function RequestCard({
  request, canReview, onReviewed, onEditDraft, onResubmit, onSubmitDraft, onDelete,
}: {
  request: ConfirmRequest;
  canReview: boolean;
  onReviewed: (updated: ConfirmRequest) => void;
  onEditDraft: (() => void) | null;
  onResubmit: (() => void) | null;
  onSubmitDraft: (() => void) | null;
  onDelete: (() => void) | null;
}) {
  // "검토" 버튼 하나로 코멘트를 쓴 뒤 수정요청/컨펌 중 고르게 하면, 코멘트까지
  // 다 쓰고 엉뚱한 버튼을 눌러 반대로 처리하는 실수가 나온다 — 처음부터
  // 수정요청/컨펌완료 중 뭘 할지 먼저 고르게 하고, 그 선택에 맞는 입력창과
  // 단일 제출 버튼만 보여준다.
  const [reviewMode, setReviewMode] = useState<"needs_fix" | "approved" | null>(null);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [showPaths, setShowPaths] = useState(false);
  const paths = filePathsFromString(request.file_path).filter(Boolean);

  function copyPathLegacy(path: string): boolean {
    // navigator.clipboard는 https(또는 localhost)에서만 동작한다 — 운영
    // 서버가 http라서 여기로 떨어진다. textarea+execCommand는 보안 컨텍스트
    // 제약이 없는 구식 방식이라 http에서도 동작한다.
    const textarea = document.createElement("textarea");
    textarea.value = path;
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    document.body.removeChild(textarea);
    return ok;
  }

  async function copyPath(path: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(path);
      } else if (!copyPathLegacy(path)) {
        throw new Error("복사 실패");
      }
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      if (copyPathLegacy(path)) {
        setCopied(true);
        setTimeout(() => setCopied(false), 1500);
      } else {
        setError("경로 복사에 실패했습니다. 직접 선택해 복사해 주세요.");
      }
    }
  }

  function handleDelete() {
    if (window.confirm("삭제하시겠습니까?")) {
      onDelete?.();
    }
  }

  async function act(action: "approved" | "needs_fix") {
    if (action === "needs_fix" && !comment.trim()) {
      setError("수정이 필요한 내용을 코멘트로 입력해 주세요.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const updated = await api.reviewConfirmRequest(request.id, action, comment.trim() || undefined);
      onReviewed(updated);
      setReviewMode(null);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리에 실패했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function approveFromNeedsFix() {
    setBusy(true);
    setError(null);
    try {
      const updated = await api.reviewConfirmRequest(request.id, "approved");
      onReviewed(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리에 실패했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function revertToPending(confirmMessage: string) {
    if (!window.confirm(confirmMessage)) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await api.revertConfirmRequest(request.id);
      onReviewed(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리에 실패했습니다.");
    } finally {
      setBusy(false);
    }
  }

  const isDraft = request.status === "draft";
  const canOpenReview = canReview && request.status === "pending";
  const canResubmit = Boolean(onResubmit) && request.status === "needs_fix";
  const canReviewerActOnNeedsFix = canReview && request.status === "needs_fix";
  const canReviewerCancelApproval = canReview && request.status === "approved";
  // 취소(수정취소/컨펌취소)된 처리는 더 이상 "활성" 처리가 아니므로 날짜
  // 줄에는 반영하지 않는다 — 이력 팝업에서만 reverted=True로 계속 보인다.
  // "재컨펌 요청"(resubmitted)은 팀장의 승인/반려 판단이 아니라 담당자가
  // 재제출하며 남긴 코멘트 로그라 날짜 줄의 "컨펌완료/수정요청" 표시
  // 대상에서는 제외한다 — 이력 팝업에서는 그대로 보인다.
  const activeLastReview =
    [...request.reviews].reverse().find((r) => !r.reverted && r.action !== "resubmitted") ?? null;
  const reviewLabel = activeLastReview?.action === "needs_fix" ? "수정요청" : "컨펌완료";
  // 등록(제출) 자체도 이력의 일부로 센다 — 팝업에는 항상 "컨펌요청이
  // 되었습니다" 항목이 먼저 들어가므로, 리뷰가 하나도 없어도 뱃지는 뜬다.
  const historyCount = request.reviews.length + 1;

  return (
    <div className={`confirm-box ${request.job_type}`}>
      <div className="confirm-box-head">
        <div className="confirm-box-meta-line">
          <span className={`confirm-badge-type ${request.job_type}`}>{JOB_TYPE_LABEL[request.job_type]}</span>
          <span className="confirm-box-author-name">{request.requester_name}</span>
          <span className={`confirm-badge-status ${request.status}`}>{STATUS_LABEL[request.status]}</span>
        </div>
        <div className="confirm-box-head-right">
          <button
            type="button"
            className="confirm-history-badge"
            onClick={() => setShowHistory(true)}
            title="처리 이력 보기"
          >
            이력 {historyCount}
          </button>
        </div>
      </div>
      <p className="confirm-box-title">{request.task_name}</p>
      <div className="confirm-box-dates">
        <span className="confirm-box-date">컨펌요청 {formatDateTime(request.created_at)}</span>
        {activeLastReview && (
          <span className="confirm-box-date">{reviewLabel} {formatDateTime(activeLastReview.created_at)}</span>
        )}
      </div>
      <div className="confirm-box-divider" />
      <div className="confirm-box-actions">
        <div className="confirm-box-links">
          {request.task_url && (
            <a className="btn btn-ghost btn-sm" href={request.task_url} target="_blank" rel="noreferrer">
              업무 바로가기 ↗
            </a>
          )}
          {paths.length === 1 && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => copyPath(paths[0])}>
              {copied ? "경로 복사됨" : "경로 복사"}
            </button>
          )}
          {paths.length > 1 && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setShowPaths(true)}>
              경로 복사 ({paths.length})
            </button>
          )}
        </div>
        {isDraft ? (
          <div className="confirm-box-draft-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={handleDelete} disabled={!onDelete}>
              삭제
            </button>
            <button type="button" className="btn btn-ghost btn-sm" onClick={onEditDraft ?? undefined}>
              수정
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={onSubmitDraft ?? undefined}>
              컨펌요청
            </button>
          </div>
        ) : canOpenReview ? (
          <div className="confirm-box-draft-actions">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => setReviewMode((v) => (v === "needs_fix" ? null : "needs_fix"))}
            >
              수정요청
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setReviewMode((v) => (v === "approved" ? null : "approved"))}
            >
              컨펌완료
            </button>
          </div>
        ) : canResubmit ? (
          <div className="confirm-box-draft-actions">
            <button type="button" className="btn btn-ghost btn-sm" onClick={handleDelete} disabled={!onDelete}>
              업무 폐기
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={onResubmit ?? undefined}>
              재컨펌 요청
            </button>
          </div>
        ) : canReviewerActOnNeedsFix ? (
          <div className="confirm-box-draft-actions">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              onClick={() => revertToPending("수정요청을 취소하고 컨펌대기로 되돌리시겠습니까?")}
              disabled={busy}
            >
              수정취소
            </button>
            <button type="button" className="btn btn-primary btn-sm" onClick={approveFromNeedsFix} disabled={busy}>
              컨펌완료
            </button>
          </div>
        ) : canReviewerCancelApproval ? (
          <button
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={() => revertToPending("컨펌완료를 취소하고 컨펌대기로 되돌리시겠습니까?")}
            disabled={busy}
          >
            컨펌취소
          </button>
        ) : (
          <span className="confirm-box-noop">–</span>
        )}
      </div>
      {!reviewMode && error && <div className="error-text">{error}</div>}
      {reviewMode && (
        <div className="confirm-review-panel">
          <CommentEditor
            placeholder={
              reviewMode === "needs_fix" ? "수정이 필요한 내용을 입력하세요" : "코멘트 (선택)"
            }
            value={comment}
            onChange={setComment}
          />
          {error && <div className="error-text">{error}</div>}
          <div className="confirm-review-panel-actions">
            <button
              type="button"
              className="btn btn-ghost btn-sm"
              disabled={busy}
              onClick={() => {
                setReviewMode(null);
                setComment("");
                setError(null);
              }}
            >
              취소
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busy}
              onClick={() => act(reviewMode)}
            >
              {reviewMode === "needs_fix" ? "수정요청" : "컨펌"}
            </button>
          </div>
        </div>
      )}
      {showHistory && <HistoryModal request={request} onClose={() => setShowHistory(false)} />}
      {showPaths && (
        <FilePathsModal
          paths={paths}
          onCopy={copyPath}
          onClose={() => setShowPaths(false)}
        />
      )}
    </div>
  );
}

// 담당자(작성자) 화면은 4단계 파이프라인을 그대로 탭으로 보여준다: 작성한
// 초안(draft, 본인만 보임) -> 제출한 건(미승인=pending) -> 반려(needs_fix,
// 재승인 요청 또는 폐기 선택) -> 승인완료(approved). 팀장 화면은 초안을
// 볼 수 없으니(제출 전이라 애초에 목록에 없음) 3개 탭만 쓴다.
type StatusFilter = "draft" | "unapproved" | "needs_fix" | "approved";

const VALID_FILTERS: readonly string[] = ["draft", "unapproved", "needs_fix", "approved"];

function isStatusFilter(value: string | null): value is StatusFilter {
  return value !== null && VALID_FILTERS.includes(value);
}

const REQUESTER_TABS: { key: StatusFilter; label: string }[] = [
  { key: "draft", label: "초안" },
  { key: "unapproved", label: "컨펌대기" },
  { key: "needs_fix", label: "수정요청" },
  { key: "approved", label: "컨펌완료" },
];
const REVIEWER_TABS: { key: StatusFilter; label: string }[] = [
  { key: "unapproved", label: "컨펌대기" },
  { key: "needs_fix", label: "수정요청" },
  { key: "approved", label: "컨펌완료" },
];

function matchesFilter(request: ConfirmRequest, filter: StatusFilter): boolean {
  if (filter === "unapproved") return request.status === "pending";
  return request.status === filter;
}

function StatusDashboard({ requests, filter, onFilterChange, tabs }: {
  requests: ConfirmRequest[];
  filter: StatusFilter;
  onFilterChange: (next: StatusFilter) => void;
  tabs: { key: StatusFilter; label: string }[];
}) {
  const submitted = requests.filter((r) => r.status !== "draft");
  const counts = {
    all: submitted.length,
    pending: submitted.filter((r) => r.status === "pending").length,
    approved: submitted.filter((r) => r.status === "approved").length,
    needs_fix: submitted.filter((r) => r.status === "needs_fix").length,
  };
  const tabCounts: Record<StatusFilter, number> = {
    draft: requests.filter((r) => r.status === "draft").length,
    unapproved: counts.pending,
    needs_fix: counts.needs_fix,
    approved: counts.approved,
  };
  return (
    <div className="confirm-dashboard">
      <div className="confirm-stat-panel">
        <div className="confirm-stat">
          <span className="confirm-stat-value">{counts.all}</span>
          <span className="confirm-stat-label">전체 건수</span>
        </div>
        <div className="confirm-stat pending">
          <span className="confirm-stat-value">{counts.pending}</span>
          <span className="confirm-stat-label">대기</span>
        </div>
        <div className="confirm-stat approved">
          <span className="confirm-stat-value">{counts.approved}</span>
          <span className="confirm-stat-label">컨펌</span>
        </div>
        <div className="confirm-stat needs_fix">
          <span className="confirm-stat-value">{counts.needs_fix}</span>
          <span className="confirm-stat-label">수정요청</span>
        </div>
      </div>
      <div className="confirm-tabs">
        {tabs.map((tab) => (
          <button
            key={tab.key}
            type="button"
            className={`confirm-tab ${filter === tab.key ? "active" : ""}`}
            onClick={() => onFilterChange(tab.key)}
          >
            {tab.label}
            <span className="confirm-tab-count">{tabCounts[tab.key]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function ConfirmPage() {
  const { user, loading: authLoading } = useAuth();
  const isReviewer = user?.role === "reviewer";

  const [searchParams, setSearchParams] = useSearchParams();
  const initialTabParam = searchParams.get("tab");

  const [requests, setRequests] = useState<ConfirmRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState<FormState | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  // 섹션(탭, 컨펌완료는 날짜 그룹)별로 "더보기"를 눌러 몇 개까지 펼쳤는지
  // 기억한다 — 키에 없으면 기본 PAGE_SIZE.
  const [visibleCounts, setVisibleCounts] = useState<Record<string, number>>({});
  const [filter, setFilter] = useState<StatusFilter>(
    isStatusFilter(initialTabParam) ? initialTabParam : "unapproved",
  );
  // 컨펌완료 탭은 시간이 갈수록 무한히 쌓이는 유일한 탭이라 연도 필터가
  // 필요하다 — 기본값은 올해. 올해를 보는 동안만 기존 오늘/어제/2일전/전체
  // 그룹핑을 쓰고, 다른 연도를 고르면 날짜 그룹 없이 그 연도 전체를
  // 최신순으로 펼친다("전체"는 모든 연도를 그렇게 보여준다).
  const [approvedYear, setApprovedYear] = useState<number | "all">(new Date().getFullYear());

  const tabs = isReviewer ? REVIEWER_TABS : REQUESTER_TABS;

  // 탭을 클릭해도 URL의 ?tab=은 바뀌지 않아 새로고침하면 항상 첫 탭으로
  // 되돌아갔다 — filter가 바뀔 때마다 URL에 반영해 새로고침해도 같은
  // 탭이 유지되게 한다. 히스토리는 쌓지 않는다(replace).
  useEffect(() => {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("tab", filter);
      return next;
    }, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter]);

  // 작성/수정/재제출 폼을 열 때 브라우저 히스토리에 더미 항목을 하나
  // 쌓아둔다 — 이러면 폼이 열린 상태에서 뒤로가기를 눌렀을 때 전혀
  // 다른 페이지로 나가버리지 않고 폼만 닫히고 목록이 보인다.
  const formHistoryPushed = useRef(false);

  useEffect(() => {
    function handlePopState() {
      formHistoryPushed.current = false;
      setForm(null);
    }
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  function openForm(next: FormState) {
    setFormError(null);
    setForm(next);
    window.history.pushState({ confirmForm: true }, "");
    formHistoryPushed.current = true;
  }

  function closeForm() {
    if (formHistoryPushed.current) {
      formHistoryPushed.current = false;
      window.history.back();
    } else {
      setForm(null);
    }
  }

  async function load() {
    setLoading(true);
    try {
      const data = isReviewer ? await api.listAllConfirmRequests() : await api.listMyConfirmRequests();
      setRequests(data);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!user) return;
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isReviewer, user]);

  function startNewRequest() {
    openForm(emptyForm(user?.default_job_type ?? "planner"));
  }

  function startEditDraft(request: ConfirmRequest) {
    openForm(requestToForm(request, "edit-draft"));
  }

  function startResubmit(request: ConfirmRequest) {
    openForm(requestToForm(request, "resubmit"));
  }

  async function handleSubmitForm() {
    if (!form) return;
    if (!form.task_url.trim()) {
      setFormError("업무번호를 입력해야 합니다.");
      return;
    }
    const filePath = filePathsToString(form.file_paths);
    if (!filePath) {
      setFormError("파일 경로를 최소 1개 입력해야 합니다.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    const body = {
      task_name: form.task_name.trim(),
      task_url: form.task_url.trim() || undefined,
      file_path: filePath,
      memo: form.memo.trim() || undefined,
      job_type: form.job_type,
    };
    try {
      if (form.mode === "resubmit" && form.id) {
        await api.resubmitConfirmRequest(form.id, body);
      } else if (form.mode === "edit-draft" && form.id) {
        await api.updateConfirmDraft(form.id, body);
        setFilter("draft");
      } else {
        await api.createConfirmRequest(body);
        setFilter("draft");
      }
      closeForm();
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "저장에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmitDraft(id: number) {
    if (!window.confirm("컨펌요청하시겠습니까?")) return;
    await api.submitConfirmRequest(id);
    setFilter("unapproved");
    await load();
  }

  async function handleDelete(id: number) {
    await api.deleteConfirmRequest(id);
    await load();
  }

  function handleReviewed(updated: ConfirmRequest) {
    setRequests((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
  }

  if (authLoading) return null;
  if (!user) {
    return (
      <div className="confirm-page">
        <div className="confirm-card">로그인 후 이용할 수 있습니다.</div>
      </div>
    );
  }

  const filtered = requests.filter((r) => matchesFilter(r, filter));

  const approvedYears =
    filter === "approved"
      ? Array.from(new Set([new Date().getFullYear(), ...filtered.map(approvedYearOf)])).sort((a, b) => b - a)
      : [];
  const yearFiltered =
    filter === "approved" && approvedYear !== "all"
      ? filtered.filter((r) => approvedYearOf(r) === approvedYear)
      : filtered;

  function cardPropsFor(request: ConfirmRequest) {
    return {
      request,
      canReview: isReviewer,
      onReviewed: handleReviewed,
      onEditDraft: !isReviewer && request.status === "draft" ? () => startEditDraft(request) : null,
      onResubmit: !isReviewer && request.requester_id === user?.id ? () => startResubmit(request) : null,
      onSubmitDraft: !isReviewer && request.status === "draft" ? () => handleSubmitDraft(request.id) : null,
      onDelete:
        !isReviewer && (request.status === "draft" || request.status === "needs_fix")
          ? () => handleDelete(request.id)
          : null,
    };
  }

  // 한 섹션(탭 전체, 또는 컨펌완료의 날짜 그룹 하나)을 그리드 + "더보기"로
  // 렌더링한다. key로 펼친 개수를 따로 기억해 섹션마다 독립적으로
  // 더보기가 동작한다.
  function renderSection(key: string, items: ConfirmRequest[], heading?: string) {
    if (items.length === 0) return null;
    const visible = visibleCounts[key] ?? PAGE_SIZE;
    const shown = items.slice(0, visible);
    const remaining = items.length - shown.length;
    return (
      <div className="confirm-group" key={key}>
        {heading && (
          <div className="confirm-group-head">
            <h2>{heading}</h2>
            <span className="confirm-section-count">{items.length}건</span>
          </div>
        )}
        <div className="confirm-box-grid">
          {shown.map((request) => (
            <RequestCard key={request.id} {...cardPropsFor(request)} />
          ))}
        </div>
        {remaining > 0 && (
          <button
            type="button"
            className="btn btn-ghost btn-sm confirm-load-more"
            onClick={() => setVisibleCounts((prev) => ({ ...prev, [key]: visible + PAGE_SIZE }))}
          >
            더보기 ({remaining}건 더 있음)
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="confirm-page">
      <div className="confirm-head">
        <div>
          <h1>컨펌 요청</h1>
          <p>{isReviewer ? "팀원이 제출한 요청을 검토하고 컨펌하거나 반려하세요." : "작업물을 작성해 임시저장하고, 준비되면 제출해 팀장의 검토를 받으세요."}</p>
        </div>
        {!isReviewer && !form && (
          <button type="button" className="btn btn-primary" onClick={startNewRequest}>
            새 컨펌 요청
          </button>
        )}
      </div>

      {!isReviewer && form && (
        <RequestForm
          form={form}
          onChange={setForm}
          onSubmit={handleSubmitForm}
          onCancel={closeForm}
          submitting={submitting}
          error={formError}
        />
      )}

      {!loading && <StatusDashboard requests={requests} filter={filter} onFilterChange={setFilter} tabs={tabs} />}

      <div className="confirm-section">
        <div className="confirm-section-head">
          <span className="confirm-section-count">전체 {yearFiltered.length}건</span>
          {filter === "approved" && (
            <select
              className="confirm-year-select"
              value={approvedYear}
              onChange={(e) => setApprovedYear(e.target.value === "all" ? "all" : Number(e.target.value))}
            >
              {approvedYears.map((y) => (
                <option key={y} value={y}>{y}년</option>
              ))}
              <option value="all">전체</option>
            </select>
          )}
        </div>
        {loading ? (
          <div className="confirm-empty">불러오는 중...</div>
        ) : requests.length === 0 ? (
          <div className="confirm-empty">아직 등록된 요청이 없습니다.</div>
        ) : yearFiltered.length === 0 ? (
          <div className="confirm-empty">해당하는 요청이 없습니다.</div>
        ) : filter === "approved" && approvedYear === new Date().getFullYear() ? (
          <>
            {renderSection(
              "approved-0",
              yearFiltered.filter((r) => approvedBucket(r) === 0),
              "오늘",
            )}
            {renderSection(
              "approved-1",
              yearFiltered.filter((r) => approvedBucket(r) === 1),
              "어제",
            )}
            {renderSection(
              "approved-2",
              yearFiltered.filter((r) => approvedBucket(r) === 2),
              "2일전",
            )}
            {renderSection(
              "approved-rest",
              yearFiltered.filter((r) => approvedBucket(r) === 3),
              "전체",
            )}
          </>
        ) : (
          renderSection(filter === "approved" ? `approved-year-${approvedYear}` : filter, yearFiltered)
        )}
      </div>
    </div>
  );
}
