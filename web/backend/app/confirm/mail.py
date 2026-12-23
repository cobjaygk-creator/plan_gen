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
from ..mail_sender import MailError, send_email
from .models import ConfirmRequest

logger = logging.getLogger(__name__)

_JOB_TYPE_LABELS = {"planner": "기획", "designer": "디자인"}

# ConfirmPage.tsx의 StatusFilter 탭 키와 맞춰 "바로가기" 링크가 정확한
# 탭으로 열리게 한다.
_TAB_FOR_STATUS = {"pending": "unapproved", "needs_fix": "needs_fix", "approved": "approved"}

__all__ = [
    "MailError", "send_new_request_mail", "send_digest_mail", "send_review_result_mail",
    "send_request_discarded_mail", "send_overdue_reminder_mail",
]


def _confirm_link_button(tab: str) -> str:
    url = f"{APP_BASE_URL}/confirm?tab={tab}"
    return (
        f'<p><a href="{url}" '
        'style="display:inline-block;padding:10px 18px;background:#2563eb;color:#fff;'
        'text-decoration:none;border-radius:6px;font-weight:bold;">바로가기</a></p>'
    )


def _send(to_email: str, subject: str, html: str) -> None:
    send_to = to_email
    if MAIL_TEST_REDIRECT_TO:
        # 테스트 기간: 실제 수신자 대신 한 주소로 몰아 보내고, 원래 수신자를
        # 제목/본문에 표시한다 — mail.py의 _apply_test_redirect와 같은 원칙.
        subject = f"[대상: {to_email}] {subject}"
        html = f"<p><b>[테스트 발송 — 원래 수신자: {to_email}]</b></p>{html}"
        send_to = MAIL_TEST_REDIRECT_TO
    send_email(send_to, subject, html)


def _request_row(request: ConfirmRequest, requester_name: str) -> str:
    label = _JOB_TYPE_LABELS.get(request.job_type, request.job_type)
    link = request.task_url or request.file_path or ""
    return (
        f"<li><b>[{label}] {request.task_name}</b> — {requester_name}"
        + (f" ({link})" if link else "")
        + "</li>"
    )


def send_new_request_mail(reviewer_email: str, request: ConfirmRequest, requester_name: str) -> None:
    """요청 1건이 올라왔을 때 팀장에게 즉시 보내는 메일(11~16시용)."""
    html = (
        "<p>새 컨펌 요청이 등록됐습니다.</p>"
        f"<ul>{_request_row(request, requester_name)}</ul>"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 등록 - {request.task_name}", html)


def send_digest_mail(reviewer_email: str, requests: list[tuple[ConfirmRequest, str]]) -> None:
    """11시 종합 발송 — requests는 (ConfirmRequest, requester_name) 리스트."""
    if not requests:
        return
    rows = "".join(_request_row(r, name) for r, name in requests)
    html = (
        f"<p>어제 16시 이후 등록된 컨펌 요청 {len(requests)}건입니다.</p><ul>{rows}</ul>"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 등록 - {len(requests)}건", html)


def send_review_result_mail(requester_email: str, request: ConfirmRequest, comment: str | None) -> None:
    """팀장이 승인/수정요청을 누른 직후 담당자에게 항상 즉시 보내는 메일."""
    if request.status == "approved":
        html = f"<p><b>{request.task_name}</b> 요청이 승인되었습니다.</p>"
        subject = f"[컨펌] 완료 - {request.task_name}"
    else:
        comment_html = f"<p>코멘트: {comment}</p>" if comment else ""
        html = f"<p><b>{request.task_name}</b> 요청에 수정이 필요합니다.</p>{comment_html}"
        subject = f"[컨펌] 수정요청 - {request.task_name}"
    html += _confirm_link_button(_TAB_FOR_STATUS[request.status])
    _send(requester_email, subject, html)


def send_overdue_reminder_mail(reviewer_email: str, requests: list[tuple[ConfirmRequest, str]]) -> None:
    """컨펌대기 상태로 오래(기본 48시간 이상) 방치된 건들을 모아 알리는
    리마인드 메일 — 종합 발송(등록 직후 안내)과 달리 "며칠째 그대로
    대기 중"이라는 걸 다시 환기시키는 목적이라 문구를 다르게 쓴다."""
    if not requests:
        return
    rows = "".join(_request_row(r, name) for r, name in requests)
    html = (
        f"<p>컨펌대기 상태로 오래 처리되지 않은 요청 {len(requests)}건입니다. 확인 부탁드립니다.</p><ul>{rows}</ul>"
        f"{_confirm_link_button(_TAB_FOR_STATUS['pending'])}"
    )
    _send(reviewer_email, f"[컨펌] 장기 미처리 알림 - {len(requests)}건", html)


def send_request_discarded_mail(reviewer_email: str, task_name: str, requester_name: str) -> None:
    """수정요청(반려)한 건을 담당자가 재제출하지 않고 "업무 폐기"로 완전히
    지웠을 때, 그 반려를 내린 팀장에게 알린다 — 안 그러면 팀장은 그 건이
    재작업 중인지 포기됐는지 알 길이 없다. 삭제 뒤에 호출되므로(ORM
    객체가 이미 지워진 뒤라) ConfirmRequest가 아니라 문자열을 받는다."""
    html = f"<p><b>{requester_name}</b>님이 수정요청하신 <b>{task_name}</b> 건을 폐기했습니다.</p>"
    _send(reviewer_email, f"[컨펌] 폐기 - {task_name}", html)
