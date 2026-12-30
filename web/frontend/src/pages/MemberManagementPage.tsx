import { useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { AccessLog, User } from "../api/types";
import "./HistoryPage.css";

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const ROLE_LABEL: Record<User["role"], string> = { member: "담당자", reviewer: "팀장" };
const JOB_TYPE_LABEL: Record<User["default_job_type"], string> = { planner: "기획", designer: "디자인" };

export function MemberManagementPage() {
  const [users, setUsers] = useState<User[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [resettingId, setResettingId] = useState<number | null>(null);
  const [accessLogs, setAccessLogs] = useState<AccessLog[] | null>(null);

  function load() {
    api.listUsers().then(setUsers).catch((err) => setError(err instanceof ApiError ? err.message : "불러오기에 실패했습니다."));
    api.listAccessLogs().then(setAccessLogs).catch(() => setAccessLogs([]));
  }

  useEffect(load, []);

  async function handleResetPassword(user: User) {
    if (!window.confirm(`${user.name}(${user.email})의 비밀번호를 초기화하시겠습니까?\n기존 비밀번호는 더 이상 사용할 수 없습니다.`)) {
      return;
    }
    setResettingId(user.id);
    try {
      const { password } = await api.resetUserPassword(user.id);
      window.alert(`새 비밀번호: ${password}\n\n이 비밀번호는 다시 확인할 수 없으니, 지금 바로 ${user.name}님께 전달해 주세요.`);
    } catch (err) {
      window.alert(err instanceof ApiError ? err.message : "비밀번호 초기화에 실패했습니다.");
    } finally {
      setResettingId(null);
    }
  }

  return (
    <>
      <div className="page-head">
        <h1>회원관리</h1>
        <p>가입된 회원 목록을 확인하고 비밀번호를 초기화합니다.</p>
      </div>
      <div className="card table-card">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "16px 20px", borderBottom: "1px solid var(--border)" }}>
          <span className="eyebrow">전체 {users?.length ?? 0}명</span>
        </div>

        {error ? (
          <div className="empty-history">{error}</div>
        ) : users === null ? (
          <div className="empty-history">불러오는 중...</div>
        ) : users.length === 0 ? (
          <div className="empty-history">가입된 회원이 없습니다.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>이메일</th>
                <th>이름</th>
                <th>역할</th>
                <th>구분</th>
                <th>인증여부</th>
                <th>가입일</th>
                <th>관리</th>
              </tr>
            </thead>
            <tbody>
              {users.map((user) => (
                <tr key={user.id}>
                  <td>{user.email}</td>
                  <td>{user.name}</td>
                  <td>{ROLE_LABEL[user.role]}</td>
                  <td>{user.role === "reviewer" ? ROLE_LABEL.reviewer : JOB_TYPE_LABEL[user.default_job_type]}</td>
                  <td>
                    {user.is_verified ? (
                      <span className="pill ok">
                        <span className="dot" />
                        인증완료
                      </span>
                    ) : (
                      <span className="pill warn">
                        <span className="dot" />
                        미인증
                      </span>
                    )}
                  </td>
                  <td className="tabular">{formatDateTime(user.created_at)}</td>
                  <td className="row-actions">
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => handleResetPassword(user)}
                      disabled={resettingId === user.id}
                    >
                      비밀번호 초기화
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="page-head" style={{ marginTop: 32 }}>
        <h1 style={{ fontSize: "18px" }}>회원 접속 로그</h1>
        <p>회원이 로그인한 시간과 IP를 확인합니다.</p>
      </div>
      <div className="card table-card">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "16px 20px", borderBottom: "1px solid var(--border)" }}>
          <span className="eyebrow">최근 {accessLogs?.length ?? 0}건</span>
        </div>

        {accessLogs === null ? (
          <div className="empty-history">불러오는 중...</div>
        ) : accessLogs.length === 0 ? (
          <div className="empty-history">아직 로그인 기록이 없습니다.</div>
        ) : (
          <table>
            <thead>
              <tr>
                <th>로그인 시간</th>
                <th>이메일</th>
                <th>IP</th>
              </tr>
            </thead>
            <tbody>
              {accessLogs.map((log) => (
                <tr key={log.id}>
                  <td className="tabular">{formatDateTime(log.occurred_at)}</td>
                  <td>{log.email}</td>
                  <td className="tabular">{log.ip_address}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}
