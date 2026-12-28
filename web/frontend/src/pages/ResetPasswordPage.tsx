import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import "./LoginPage.css";

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (newPassword !== confirmPassword) {
      setError("새 비밀번호가 서로 다릅니다.");
      return;
    }
    setSubmitting(true);
    try {
      await api.resetPassword(token, newPassword);
      setDone(true);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "요청에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  if (!token) {
    return (
      <div className="login-screen">
        <div className="card login-card">
          <h1>비밀번호 재설정</h1>
          <p className="lede">유효하지 않은 링크입니다. 재설정 메일을 다시 요청해 주세요.</p>
          <Link to="/forgot-password" className="btn btn-primary" style={{ width: "100%", display: "block", textAlign: "center" }}>
            다시 요청하기
          </Link>
        </div>
      </div>
    );
  }

  if (done) {
    return (
      <div className="login-screen">
        <div className="card login-card">
          <h1>비밀번호 변경 완료</h1>
          <p className="lede">새 비밀번호로 로그인할 수 있습니다.</p>
          <Link to="/login" className="btn btn-primary" style={{ width: "100%", display: "block", textAlign: "center" }}>
            로그인하러 가기
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="login-screen">
      <div className="card login-card">
        <h1>비밀번호 재설정</h1>
        <p className="lede">새로 사용할 비밀번호를 입력해 주세요.</p>
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="rp-new">새 비밀번호</label>
            <input
              id="rp-new"
              type="password"
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              minLength={8}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="rp-confirm">새 비밀번호 확인</label>
            <input
              id="rp-confirm"
              type="password"
              autoComplete="new-password"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              minLength={8}
              required
            />
          </div>
          {error && <div className="error-text">{error}</div>}
          <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={submitting}>
            {submitting ? "변경 중..." : "비밀번호 변경"}
          </button>
        </form>
        <div className="login-foot">
          <Link to="/login">로그인 화면으로</Link>
        </div>
      </div>
    </div>
  );
}
