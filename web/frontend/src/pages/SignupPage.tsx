import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api/client";
import "./LoginPage.css";

const EMAIL_DOMAIN = "actoz.com"; // 백엔드 SIGNUP_EMAIL_DOMAIN과 같은 값 — 다르면 서버가 최종 판단한다.

export function SignupPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirm, setPasswordConfirm] = useState("");
  const [name, setName] = useState("");
  const [defaultJobType, setDefaultJobType] = useState<"planner" | "designer">("planner");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [sentMessage, setSentMessage] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (password !== passwordConfirm) {
      setError("비밀번호가 일치하지 않습니다.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.register(email, password, name, defaultJobType);
      setSentMessage(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "가입 요청에 실패했습니다.");
    } finally {
      setSubmitting(false);
    }
  }

  if (sentMessage) {
    return (
      <div className="login-screen">
        <div className="card login-card">
          <h1>메일을 확인해 주세요</h1>
          <p className="lede">{sentMessage}</p>
          <div className="login-foot">
            메일이 안 왔나요? <Link to="/login">로그인 화면</Link>에서 다시 보낼 수 있습니다.
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="login-screen">
      <div className="card login-card">
        <div className="brand-mark">
          <div>
            <div className="brand-name">UX Insight</div>
            <div className="brand-sub">배틀패스 SB 생성기</div>
          </div>
        </div>
        <h1>회원가입</h1>
        <p className="lede">
          {EMAIL_DOMAIN} 메일 주소로만 가입할 수 있습니다.
          <br />가입 후 메일 인증을 완료해야 로그인할 수 있습니다.
        </p>
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="su-name">이름</label>
            <input id="su-name" type="text" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required />
          </div>
          <div className="field">
            <label htmlFor="su-email">이메일</label>
            <input
              id="su-email"
              type="email"
              autoComplete="username"
              placeholder={`you@${EMAIL_DOMAIN}`}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="su-pw">비밀번호</label>
            <input
              id="su-pw"
              type="password"
              autoComplete="new-password"
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="su-pw-confirm">비밀번호 확인</label>
            <input
              id="su-pw-confirm"
              type="password"
              autoComplete="new-password"
              minLength={8}
              value={passwordConfirm}
              onChange={(e) => setPasswordConfirm(e.target.value)}
              required
            />
          </div>
          <div className="field">
            <label htmlFor="su-job-type">담당 구분</label>
            <select
              id="su-job-type"
              value={defaultJobType}
              onChange={(e) => setDefaultJobType(e.target.value as "planner" | "designer")}
            >
              <option value="planner">기획</option>
              <option value="designer">디자인</option>
            </select>
          </div>
          {error && <div className="error-text">{error}</div>}
          <button type="submit" className="btn btn-primary" style={{ width: "100%" }} disabled={submitting}>
            {submitting ? "가입 요청 중..." : "가입하기"}
          </button>
        </form>
        <div className="login-foot">
          이미 계정이 있으신가요? <Link to="/login">로그인</Link>
        </div>
      </div>
    </div>
  );
}
