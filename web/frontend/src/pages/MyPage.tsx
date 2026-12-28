import { useState, type FormEvent } from "react";
import { useAuth } from "../auth/AuthContext";
import { api, ApiError } from "../api/client";
import "./HistoryPage.css";

const ROLE_LABEL: Record<string, string> = { member: "담당자", reviewer: "팀장" };

export function MyPage() {
  const { user } = useAuth();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!user) return null;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setMessage(null);
    if (newPassword !== confirmPassword) {
      setError("새 비밀번호가 서로 다릅니다.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.changePassword(currentPassword, newPassword);
      setMessage(res.message);
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "변경에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>마이페이지</h1>
        <p>내 정보를 확인하고 비밀번호를 변경합니다.</p>
      </div>

      <div className="card" style={{ padding: "20px 24px", marginBottom: 24 }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 4, marginBottom: 12 }}>
          <label style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--ink-muted)" }}>이메일</label>
          <div>{user.email}</div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 4, marginBottom: 12 }}>
          <label style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--ink-muted)" }}>이름</label>
          <div>{user.name}</div>
        </div>
        <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          <label style={{ fontSize: "12.5px", fontWeight: 600, color: "var(--ink-muted)" }}>역할</label>
          <div>{ROLE_LABEL[user.role] ?? user.role}</div>
        </div>
      </div>

      <div className="card" style={{ padding: "20px 24px", maxWidth: 420 }}>
        <h2 style={{ fontSize: "15px", margin: "0 0 14px" }}>비밀번호 변경</h2>
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="mp-current">현재 비밀번호</label>
            <input
              id="mp-current"
              type="password"
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="mp-new">새 비밀번호</label>
            <input
              id="mp-new"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              minLength={8}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="mp-confirm">새 비밀번호 확인</label>
            <input
              id="mp-confirm"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              minLength={8}
              required
            />
          </div>
          {error && <div className="error-text">{error}</div>}
          {message && <div className="lede" style={{ marginBottom: 0 }}>{message}</div>}
          <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={submitting}>
            {submitting ? "변경 중..." : "비밀번호 변경"}
          </button>
        </form>
      </div>
    </>
  );
}
