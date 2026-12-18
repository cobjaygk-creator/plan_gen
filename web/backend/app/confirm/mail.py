"""컨펌 시스템 전용 메일 — 두 방향이 서로 다른 시간 규칙을 가진다.

* 담당자 -> 팀장(신규/재제출 요청): 11~16시(KST)만 즉시, 그 외엔 발송하지
  않고 scheduler.py의 11시 종합 발송에 맡긴다(이 모듈은 "보낼지 말지"는
  판단하지 않고, 호출된 즉시 보낸다 — 시간 판단은 routes.py/scheduler.py
  쪽 책임).
* 팀장 -> 담당자(검토 완료): 시간 제한 없이 항상 즉시.

RESEND_API_KEY 미설정 시 로그만 남기는 건 mail.py와 같은 원칙."""
import logging

import httpx

from ..config import MAIL_FROM, MAIL_TEST_REDIRECT_TO, RESEND_API_KEY
from .models import ConfirmRequest

logger = logging.getLogger(__name__)

_RESEND_URL = "https://api.resend.com/emails"

_JOB_TYPE_LABELS = {"planner": "기획", "designer": "디자인"}


class MailError(Exception):
    pass


def _send(to_email: str, subject: str, html: str) -> None:
    if not RESEND_API_KEY:
        logger.warning("RESEND_API_KEY 미설정 — 실제 발송 대신 로그만 남김: %s / %s", to_email, subject)
        return
    send_to = to_email
    if MAIL_TEST_REDIRECT_TO:
        # 테스트 기간: 실제 수신자 대신 한 주소로 몰아 보내고, 원래 수신자를
        # 제목/본문에 표시한다 — mail.py의 _apply_test_redirect와 같은 원칙.
        subject = f"[대상: {to_email}] {subject}"
        html = f"<p><b>[테스트 발송 — 원래 수신자: {to_email}]</b></p>{html}"
        send_to = MAIL_TEST_REDIRECT_TO
    try:
        response = httpx.post(
            _RESEND_URL,
            headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
            json={"from": MAIL_FROM, "to": [send_to], "subject": subject, "html": html},
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        logger.exception("컨펌 메일 발송 실패: %s / %s", to_email, subject)
        raise MailError(f"메일 발송 실패: {error}") from error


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
    )
    _send(reviewer_email, "[컨펌 요청] 새 요청이 등록됐습니다", html)


def send_digest_mail(reviewer_email: str, requests: list[tuple[ConfirmRequest, str]]) -> None:
    """11시 종합 발송 — requests는 (ConfirmRequest, requester_name) 리스트."""
    if not requests:
        return
    rows = "".join(_request_row(r, name) for r, name in requests)
    html = f"<p>어제 16시 이후 등록된 컨펌 요청 {len(requests)}건입니다.</p><ul>{rows}</ul>"
    _send(reviewer_email, f"[컨펌 요청] 대기 중인 요청 {len(requests)}건", html)


def send_review_result_mail(requester_email: str, request: ConfirmRequest, comment: str | None) -> None:
    """팀장이 승인/수정요청을 누른 직후 담당자에게 항상 즉시 보내는 메일."""
    if request.status == "approved":
        html = f"<p><b>{request.task_name}</b> 요청이 승인되었습니다.</p>"
        subject = f"[컨펌 완료] {request.task_name}"
    else:
        comment_html = f"<p>코멘트: {comment}</p>" if comment else ""
        html = f"<p><b>{request.task_name}</b> 요청에 수정이 필요합니다.</p>{comment_html}"
        subject = f"[수정요청] {request.task_name}"
    _send(requester_email, subject, html)
