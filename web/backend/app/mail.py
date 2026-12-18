"""Resend(https://resend.com)의 HTTP API로 메일을 보낸다 — 회사가 쓰는
Microsoft 365는 관리자 권한 없이는 SMTP도 Graph API도 열 수 없어서(2026-12
확인) 대신 고른 서비스. SMTP 클라이언트 라이브러리를 따로 추가하지 않고
이미 의존성에 있는 httpx로 REST 호출 하나만 한다.

RESEND_API_KEY가 없으면(로컬 개발 기본값) 실제로 보내지 않고 링크를 로그에
남긴다 — SESSION_SECRET_KEY 등 이 프로젝트의 다른 설정들과 같은 "안전한
개발용 기본값" 원칙."""
import logging

import httpx

from .config import MAIL_FROM, MAIL_TEST_REDIRECT_TO, RESEND_API_KEY

logger = logging.getLogger(__name__)

_RESEND_URL = "https://api.resend.com/emails"


class MailError(Exception):
    pass


def _apply_test_redirect(to_email: str, subject: str, html: str) -> tuple[str, str, str]:
    """MAIL_TEST_REDIRECT_TO가 설정돼 있으면 실제 수신자 대신 그 주소로 보내고,
    원래 보내려던 대상이 누구였는지 제목과 본문 맨 위에 표시한다."""
    if not MAIL_TEST_REDIRECT_TO:
        return to_email, subject, html
    labeled_subject = f"[대상: {to_email}] {subject}"
    labeled_html = f"<p><b>[테스트 발송 — 원래 수신자: {to_email}]</b></p>{html}"
    return MAIL_TEST_REDIRECT_TO, labeled_subject, labeled_html


def send_verification_email(to_email: str, verify_url: str) -> None:
    if not RESEND_API_KEY:
        logger.warning("RESEND_API_KEY 미설정 — 실제 발송 대신 인증 링크만 로그에 남김: %s -> %s", to_email, verify_url)
        return

    subject = "[UX Insight] 가입 메일 인증"
    html = (
        "<p>UX Insight 가입을 완료하려면 아래 버튼을 눌러 메일 인증을 끝내 주세요.</p>"
        f'<p><a href="{verify_url}">메일 인증하기</a></p>'
        "<p>이 링크는 24시간 동안만 유효합니다. 본인이 요청한 가입이 아니라면 이 메일을 무시해 주세요.</p>"
    )
    send_to, subject, html = _apply_test_redirect(to_email, subject, html)
    try:
        response = httpx.post(
            _RESEND_URL,
            headers={"Authorization": f"Bearer {RESEND_API_KEY}"},
            json={
                "from": MAIL_FROM,
                "to": [send_to],
                "subject": subject,
                "html": html,
            },
            timeout=10,
        )
        response.raise_for_status()
    except httpx.HTTPError as error:
        # 발송 실패를 숨기지 않는다 — 회원가입 자체는 이미 끝난 뒤라, 호출부가
        # 이 예외를 계정 생성 실패로 착각해 롤백하지 않도록 주의해서 다뤄야 한다
        # (routers/auth.py에서 생성된 계정은 남기고 "재발송"을 안내한다).
        logger.exception("인증 메일 발송 실패: %s", to_email)
        raise MailError(f"메일 발송 실패: {error}") from error
