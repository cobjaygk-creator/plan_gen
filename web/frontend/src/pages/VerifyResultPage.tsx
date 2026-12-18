import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import "./LoginPage.css";

const REASON_LABEL: Record<string, string> = {
  expired: "인증 링크가 만료됐습니다(24시간이 지났습니다).",
  used: "이미 인증을 완료한 링크입니다.",
  invalid: "유효하지 않은 인증 링크입니다.",
};

export function VerifyResultPage() {
  const [params] = useSearchParams();
  const ok = params.get("ok") === "1";
  const reason = params.get("reason") ?? "invalid";

  const [email, setEmail] = useState("");
  const [sentMessage, setSentMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleResend(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.resendVerification(email);
      setSentMessage(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "요청에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  if (ok) {
    return (
      <div className="login-screen">
        <div className="card login-card">
          <h1>메일 인증 완료</h1>
          <p className="lede">가입이 끝났습니다. 이제 로그인할 수 있습니다.</p>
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
        <h1>메일 인증 실패</h1>
        <p className="lede">{REASON_LABEL[reason] ?? REASON_LABEL.invalid}</p>
        {sentMessage ? (
          <p className="lede">{sentMessage}</p>
        ) : (
          <form onSubmit={handleResend}>
            <div className="field">
              <label htmlFor="vr-email">가입한 이메일</label>
              <input id="vr-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            {error && <div className="error-text">{error}</div>}
            <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={submitting}>
              {submitting ? "요청 중..." : "인증 메일 다시 받기"}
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
