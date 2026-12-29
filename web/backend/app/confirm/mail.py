"""컨펌 시스템 전용 메일 — 두 방향이 서로 다른 시간 규칙을 가진다.

* 담당자 -> 팀장(신규/재제출 요청): 11~16시(KST)만 즉시, 그 외엔 발송하지
  않고 scheduler.py의 11시 종합 발송에 맡긴다(이 모듈은 "보낼지 말지"는
  판단하지 않고, 호출된 즉시 보낸다 — 시간 판단은 routes.py/scheduler.py
  쪽 책임).
* 팀장 -> 담당자(검토 완료): 시간 제한 없이 항상 즉시.

실제 전송(개인 Gmail SMTP)과 GMAIL_SMTP_* 미설정 시 로그만 남기는 건
mail_sender.py가 맡는다."""
import logging

from ..config import APP_BASE_URL, MAIL_TEST_REDIRECT_TO
from ..database import SessionLocal
from ..email_template import button, comment_box, job_type_chip, render_email
from ..mail_sender import MailError, send_email
from ..models import User
from .models import ConfirmRequest

_ROLE_LABEL = {"reviewer": "팀장", "member": "팀원"}
_JOB_TYPE_LABEL = {"planner": "기획", "designer": "디자인"}
# 팀장(reviewer) 몫으로 가는 메일은 실제 계정 이메일이 "team" 같은 테스트
# 로그인 아이디라도, 화이트리스트에 등록된 진짜 팀장 주소로 표시한다 —
# 추후 실제 발송으로 전환하면 이 상수와 호출부를 제거할 것.
_TEAM_LEAD_EMAIL = "sanso@actoz.com"

logger = logging.getLogger(__name__)


def _recipient_display(to_email: str) -> tuple[str, str]:
    """테스트 발송 표시용 — (표시할 주소, 역할 라벨)을 반환한다(발송 주소
    자체는 그대로 MAIL_TEST_REDIRECT_TO 한 곳으로 몰린다). 팀장 몫이면
    표시 주소를 _TEAM_LEAD_EMAIL로 바꿔치기하고, 그 외엔 실제 이메일을
    그대로 보여준다."""
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == to_email).first()
    finally:
        db.close()
    if user is None:
        return to_email, ""
    if user.role == "reviewer":
        return _TEAM_LEAD_EMAIL, _ROLE_LABEL["reviewer"]
    role = _ROLE_LABEL.get(user.role, user.role)
    job_type = _JOB_TYPE_LABEL.get(user.default_job_type, user.default_job_type)
    return to_email, f"{role}/{job_type}"

# ConfirmPage.tsx의 StatusFilter 탭 키와 맞춰 "바로가기" 링크가 정확한
# 탭으로 열리게 한다.
_TAB_FOR_STATUS = {"pending": "unapproved", "needs_fix": "needs_fix", "approved": "approved"}

__all__ = [
    "MailError", "send_new_request_mail", "send_digest_mail", "send_review_result_mail",
    "send_request_discarded_mail", "send_overdue_reminder_mail",
]


def _confirm_link_button(tab: str) -> str:
    return button(f"{APP_BASE_URL}/confirm?tab={tab}")


def _send(to_email: str, subject: str, body_html: str) -> None:
    send_to = to_email
    preheader = subject
    if MAIL_TEST_REDIRECT_TO:
        # 테스트 기간: 실제 수신자 대신 한 주소(MAIL_TEST_REDIRECT_TO)로 몰아
        # 보내고, 원래 수신자가 누구/어떤 역할이었는지 제목·본문에 표시만
        # 한다 — 상황별로 맞는 사람에게 전달되는지 확인하는 용도.
        display_email, role_label = _recipient_display(to_email)
        role_suffix = f" ({role_label})" if role_label else ""
        subject = f"[대상: {display_email}{role_suffix}] {subject}"
        body_html = (
            f'<p style="margin:0 0 16px;padding:10px 12px;background:#fff7e6;border-radius:8px;'
            f'font-size:12.5px;color:#7a5b00;"><b>테스트 발송 — 원래 수신자: {display_email}{role_suffix}</b></p>{body_html}'
        )
        send_to = MAIL_TEST_REDIRECT_TO
    send_email(send_to, subject, render_email(preheader, body_html))


def _request_row(request: ConfirmRequest, requester_name: str) -> str:
    chip = job_type_chip(request.job_type, request.job_type)
    link = request.task_url or request.file_path or ""
    link_html = (
        f'<div style="margin-top:4px;font-size:12.5px;color:#626f86;word-break:break-all;">{link}</div>'
        if link
        else ""
    )
    return (
        '<div style="padding:12px 14px;margin-bottom:8px;border:1px solid #eef0f3;border-radius:8px;">'
        f"{chip} "
        f'<span style="font-weight:700;color:#172b4d;">{request.task_name}</span>'
        f'<div style="margin-top:2px;font-size:12.5px;color:#626f86;">{requester_name}</div>'
        f"{link_html}"
        "</div>"
    )


def send_new_request_mail(reviewer_email: str, request: ConfirmRequest, requester_name: str) -> None:
    """요청 1건이 올라왔을 때 팀장에게 즉시 보내는 메일(11~16시용)."""
    body = (
        '<p style="margin:0 0 12px;">새 컨펌 요청이 등록됐습니다.</p>'
        f"{_request_row(request, requester_name)}"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 등록 - {request.task_name}", body)


def send_digest_mail(reviewer_email: str, requests: list[tuple[ConfirmRequest, str]]) -> None:
    """11시 종합 발송 — requests는 (ConfirmRequest, requester_name) 리스트."""
    if not requests:
        return
    rows = "".join(_request_row(r, name) for r, name in requests)
    body = (
        f'<p style="margin:0 0 12px;">어제 16시 이후 등록된 컨펌 요청 {len(requests)}건입니다.</p>'
        f"{rows}"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 등록 - {len(requests)}건", body)


def send_review_result_mail(requester_email: str, request: ConfirmRequest, comment: str | None) -> None:
    """팀장이 승인/수정요청을 누른 직후 담당자에게 항상 즉시 보내는 메일."""
    title = f'<p style="margin:0 0 6px;font-size:15px;"><b>{request.task_name}</b></p>'
    if request.status == "approved":
        body = title + '<p style="margin:0;color:#216e4e;font-weight:700;">컨펌완료 처리되었습니다.</p>'
        subject = f"[컨펌] 완료 - {request.task_name}"
    else:
        body = title + '<p style="margin:0;color:#ae2e24;font-weight:700;">수정요청(반려)되었습니다.</p>'
        if comment:
            body += comment_box("코멘트", comment)
        subject = f"[컨펌] 수정요청 - {request.task_name}"
    body += _confirm_link_button(_TAB_FOR_STATUS[request.status])
    _send(requester_email, subject, body)


def send_overdue_reminder_mail(reviewer_email: str, requests: list[tuple[ConfirmRequest, str]]) -> None:
    """컨펌대기 상태로 오래(기본 48시간 이상) 방치된 건들을 모아 알리는
    리마인드 메일 — 종합 발송(등록 직후 안내)과 달리 "며칠째 그대로
    대기 중"이라는 걸 다시 환기시키는 목적이라 문구를 다르게 쓴다."""
    if not requests:
        return
    rows = "".join(_request_row(r, name) for r, name in requests)
    body = (
        f'<p style="margin:0 0 12px;">컨펌대기 상태로 오래 처리되지 않은 요청 {len(requests)}건입니다. '
        "확인 부탁드립니다.</p>"
        f"{rows}"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 장기 미처리 알림 - {len(requests)}건", body)


def send_request_discarded_mail(reviewer_email: str, task_name: str, requester_name: str) -> None:
    """수정요청(반려)한 건을 담당자가 재제출하지 않고 "업무 폐기"로 완전히
    지웠을 때, 그 반려를 내린 팀장에게 알린다 — 안 그러면 팀장은 그 건이
    재작업 중인지 포기됐는지 알 길이 없다. 삭제 뒤에 호출되므로(ORM
    객체가 이미 지워진 뒤라) ConfirmRequest가 아니라 문자열을 받는다."""
    body = f'<p style="margin:0;"><b>{requester_name}</b>님이 수정요청하신 <b>{task_name}</b> 건을 폐기했습니다.</p>'
    _send(reviewer_email, f"[컨펌] 폐기 - {task_name}", body)
