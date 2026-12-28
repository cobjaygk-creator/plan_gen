import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import "./LoginPage.css";

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sentMessage, setSentMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.forgotPassword(email);
      setSentMessage(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "요청에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="login-screen">
      <div className="card login-card">
        <h1>비밀번호 재설정</h1>
        <p className="lede">가입한 이메일로 재설정 링크를 보내드립니다.</p>
        {sentMessage ? (
          <p className="lede">{sentMessage}</p>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="field">
              <label htmlFor="fp-email">가입한 이메일</label>
              <input id="fp-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            {error && <div className="error-text">{error}</div>}
            <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={submitting}>
              {submitting ? "요청 중..." : "재설정 메일 받기"}
            </button>
          </form>
        )}
        <div className="login-foot">
          <Link to="/login">로그인 화면으로</Link>
        </div>
      </div>
    </div>
  );
}
