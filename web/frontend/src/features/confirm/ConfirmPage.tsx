import { useEffect, useState, type FormEvent } from "react";
import { useAuth } from "../../auth/AuthContext";
import { api, ApiError } from "../../api/client";
import type { ConfirmJobType, ConfirmRequest, ConfirmStatus } from "../../api/types";
import "./confirm.css";

const JOB_TYPE_LABEL: Record<ConfirmJobType, string> = { planner: "기획", designer: "디자인" };
const STATUS_LABEL: Record<ConfirmStatus, string> = { pending: "대기중", approved: "승인", needs_fix: "수정요청" };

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

interface FormState {
  id: number | null; // null이면 신규 등록, 값이 있으면 그 건을 재제출
  job_type: ConfirmJobType;
  task_name: string;
  task_url: string;
  file_path: string;
  memo: string;
}

function emptyForm(defaultJobType: ConfirmJobType): FormState {
  return { id: null, job_type: defaultJobType, task_name: "", task_url: "", file_path: "", memo: "" };
}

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
      <h2>{form.id ? "컨펌 요청 재제출" : "컨펌 요청 등록"}</h2>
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
        />
      </div>
      <div className="confirm-field">
        <label>파일 경로</label>
        <input
          value={form.file_path}
          onChange={(e) => onChange({ ...form, file_path: e.target.value })}
          placeholder="/project/assets/banner.psd"
        />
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
          <button type="button" onClick={onCancel}>
            취소
          </button>
        )}
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "제출 중..." : form.id ? "재제출" : "요청 제출"}
        </button>
      </div>
    </form>
  );
}

function RequestRow({
  index, request, canReview, onReviewed, onResubmit,
}: {
  index: number;
  request: ConfirmRequest;
  canReview: boolean;
  onReviewed: (updated: ConfirmRequest) => void;
  onResubmit: (() => void) | null;
}) {
  const [expanded, setExpanded] = useState(false);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  async function copyPath(path: string) {
    await navigator.clipboard.writeText(path);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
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
      setExpanded(false);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "처리에 실패했습니다.");
    } finally {
      setBusy(false);
    }
  }

  const hasExtra = request.reviews.length > 0 || expanded;

  return (
    <>
      <tr className="confirm-table-row">
        <td className="confirm-table-num">{index}</td>
        <td>
          <span className={`confirm-badge-status ${request.status}`}>{STATUS_LABEL[request.status]}</span>
        </td>
        <td>
          <span className={`confirm-badge-type ${request.job_type}`}>{JOB_TYPE_LABEL[request.job_type]}</span>
        </td>
        <td className="confirm-table-title">{request.task_name}</td>
        <td className="confirm-table-meta">{request.requester_name}</td>
        <td className="confirm-table-meta">{formatDateTime(request.created_at)}</td>
        <td>
          <div className="confirm-item-links">
            {request.task_url && (
              <a className="confirm-link-chip" href={request.task_url} target="_blank" rel="noreferrer">
                업무 바로가기 ↗
              </a>
            )}
            {request.file_path && (
              <button type="button" className="confirm-link-chip" onClick={() => copyPath(request.file_path!)}>
                {copied ? "경로 복사됨" : "경로 복사"}
              </button>
            )}
          </div>
        </td>
        <td className="confirm-table-actions">
          {canReview && request.status === "pending" && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => setExpanded((v) => !v)}>
              검토
            </button>
          )}
          {onResubmit && request.status === "needs_fix" && (
            <button type="button" className="btn btn-ghost btn-sm" onClick={onResubmit}>
              재제출
            </button>
          )}
        </td>
      </tr>
      {hasExtra && (
        <tr className="confirm-table-extra-row">
          <td colSpan={8}>
            {request.reviews.length > 0 && (
              <ul className="confirm-review-list">
                {request.reviews.map((review, idx) => (
                  <li key={idx}>
                    {formatDateTime(review.created_at)} · {STATUS_LABEL[review.action === "approved" ? "approved" : "needs_fix"]}
                    {review.comment ? ` — ${review.comment}` : ""}
                  </li>
                ))}
              </ul>
            )}
            {expanded && (
              <div className="confirm-review-panel">
                <textarea
                  placeholder="수정이 필요하면 코멘트를 입력하세요"
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                />
                {error && <div className="error-text">{error}</div>}
                <div className="confirm-review-panel-actions">
                  <button type="button" className="btn btn-ghost btn-sm" disabled={busy} onClick={() => act("needs_fix")}>
                    수정요청
                  </button>
                  <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => act("approved")}>
                    승인
                  </button>
                </div>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

// 탭은 "승인" / "미승인"(대기+수정요청 전부) 두 개로 단순화한다 — 팀장이
// 당장 봐야 할 건 "끝난 것"과 "아직 손이 가야 하는 것"의 구분이지, 대기와
// 수정요청을 따로 들여다볼 일은 적다는 판단. 위 현황판 4칸(전체·대기·
// 컨펌·수정요청)은 세부 숫자를 그대로 보여주려고 남겨둔다.
type StatusFilter = "approved" | "unapproved";

const FILTER_TABS: { key: StatusFilter; label: string }[] = [
  { key: "approved", label: "승인" },
  { key: "unapproved", label: "미승인" },
];

function StatusDashboard({ requests, filter, onFilterChange }: {
  requests: ConfirmRequest[];
  filter: StatusFilter;
  onFilterChange: (next: StatusFilter) => void;
}) {
  const counts = {
    all: requests.length,
    pending: requests.filter((r) => r.status === "pending").length,
    approved: requests.filter((r) => r.status === "approved").length,
    needs_fix: requests.filter((r) => r.status === "needs_fix").length,
  };
  const tabCounts: Record<StatusFilter, number> = {
    approved: counts.approved,
    unapproved: counts.pending + counts.needs_fix,
  };
  return (
    <div className="confirm-dashboard">
      <div className="confirm-stat-row">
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
        {FILTER_TABS.map((tab) => (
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

  const [requests, setRequests] = useState<ConfirmRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState<FormState | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [filter, setFilter] = useState<StatusFilter>("unapproved");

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
    setFormError(null);
    setForm(emptyForm(user?.default_job_type ?? "planner"));
  }

  function startResubmit(request: ConfirmRequest) {
    setFormError(null);
    setForm({
      id: request.id,
      job_type: request.job_type,
      task_name: request.task_name,
      task_url: request.task_url ?? "",
      file_path: request.file_path ?? "",
      memo: request.memo ?? "",
    });
  }

  async function handleSubmitForm() {
    if (!form) return;
    if (!form.task_url.trim() && !form.file_path.trim()) {
      setFormError("업무번호 또는 파일 경로 중 하나는 입력해야 합니다.");
      return;
    }
    setSubmitting(true);
    setFormError(null);
    const body = {
      task_name: form.task_name.trim(),
      task_url: form.task_url.trim() || undefined,
      file_path: form.file_path.trim() || undefined,
      memo: form.memo.trim() || undefined,
      job_type: form.job_type,
    };
    try {
      if (form.id) {
        await api.resubmitConfirmRequest(form.id, body);
      } else {
        await api.createConfirmRequest(body);
      }
      setForm(null);
      await load();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "제출에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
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

  return (
    <div className="confirm-page">
      <div className="confirm-head">
        <div>
          <h1>컨펌 요청</h1>
          <p>{isReviewer ? "팀원이 등록한 요청을 검토하고 승인하거나 수정요청을 남기세요." : "작업물을 등록하고 팀장의 검토 결과를 확인하세요."}</p>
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
          onCancel={() => setForm(null)}
          submitting={submitting}
          error={formError}
        />
      )}

      {!loading && <StatusDashboard requests={requests} filter={filter} onFilterChange={setFilter} />}

      <div className="confirm-card confirm-table-card">
        <div className="confirm-table-toolbar">
          <h2>{isReviewer ? "전체 컨펌 요청" : "내 요청 현황"}</h2>
          <span className="confirm-table-count">
            전체 {requests.filter((r) => (filter === "approved" ? r.status === "approved" : r.status !== "approved")).length}건
          </span>
        </div>
        {loading ? (
          <div className="confirm-empty">불러오는 중...</div>
        ) : requests.length === 0 ? (
          <div className="confirm-empty">아직 등록된 요청이 없습니다.</div>
        ) : requests.filter((r) => (filter === "approved" ? r.status === "approved" : r.status !== "approved")).length === 0 ? (
          <div className="confirm-empty">해당하는 요청이 없습니다.</div>
        ) : (
          <div className="confirm-table-scroll">
            <table className="confirm-table">
              <thead>
                <tr>
                  <th>번호</th>
                  <th>상태</th>
                  <th>구분</th>
                  <th>업무명</th>
                  <th>작성자</th>
                  <th>등록일</th>
                  <th>바로가기</th>
                  <th>관리</th>
                </tr>
              </thead>
              <tbody>
                {requests
                  .filter((r) => (filter === "approved" ? r.status === "approved" : r.status !== "approved"))
                  .map((request, i, arr) => (
                    <RequestRow
                      key={request.id}
                      index={arr.length - i}
                      request={request}
                      canReview={isReviewer}
                      onReviewed={handleReviewed}
                      onResubmit={!isReviewer && request.requester_id === user?.id ? () => startResubmit(request) : null}
                    />
                  ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
