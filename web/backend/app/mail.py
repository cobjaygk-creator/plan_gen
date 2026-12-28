"""가입 메일 인증 발송 — 실제 전송은 mail_sender.py(개인 Gmail SMTP)가 맡는다."""
from .config import MAIL_TEST_REDIRECT_TO
from .email_template import button, render_email
from .mail_sender import MailError, send_email

__all__ = ["MailError", "send_verification_email", "send_password_reset_email"]


def _apply_test_redirect(to_email: str, subject: str, html: str) -> tuple[str, str, str]:
    """MAIL_TEST_REDIRECT_TO가 설정돼 있으면 실제 수신자 대신 그 주소로 보내고,
    원래 보내려던 대상이 누구였는지 제목과 본문 맨 위에 표시한다."""
    if not MAIL_TEST_REDIRECT_TO:
        return to_email, subject, html
    labeled_subject = f"[대상: {to_email}] {subject}"
    labeled_html = (
        f'<p style="margin:0 0 16px;padding:10px 12px;background:#fff7e6;border-radius:8px;'
        f'font-size:12.5px;color:#7a5b00;"><b>테스트 발송 — 원래 수신자: {to_email}</b></p>{html}'
    )
    return MAIL_TEST_REDIRECT_TO, labeled_subject, labeled_html


def send_verification_email(to_email: str, verify_url: str) -> None:
    subject = "[UX Insight] 가입 메일 인증"
    body = (
        '<p style="margin:0 0 4px;">UX Insight 가입을 완료하려면 아래 버튼을 눌러 메일 인증을 끝내 주세요.</p>'
        f"{button(verify_url, '메일 인증하기')}"
        '<p style="margin:16px 0 0;font-size:12.5px;color:#626f86;">'
        "이 링크는 24시간 동안만 유효합니다. 본인이 요청한 가입이 아니라면 이 메일을 무시해 주세요."
        "</p>"
    )
    send_to, subject, body = _apply_test_redirect(to_email, subject, body)
    # 발송 실패를 숨기지 않는다 — 회원가입 자체는 이미 끝난 뒤라, 호출부가
    # 이 예외를 계정 생성 실패로 착각해 롤백하지 않도록 주의해서 다뤄야 한다
    # (routers/auth.py에서 생성된 계정은 남기고 "재발송"을 안내한다).
    send_email(send_to, subject, render_email(subject, body))


def send_password_reset_email(to_email: str, reset_url: str) -> None:
    subject = "[UX Insight] 비밀번호 재설정"
    body = (
        '<p style="margin:0 0 4px;">비밀번호를 재설정하려면 아래 버튼을 눌러 주세요.</p>'
        f"{button(reset_url, '비밀번호 재설정하기')}"
        '<p style="margin:16px 0 0;font-size:12.5px;color:#626f86;">'
        "이 링크는 1시간 동안만 유효합니다. 본인이 요청하지 않았다면 이 메일을 무시해 주세요."
        "</p>"
    )
    send_to, subject, body = _apply_test_redirect(to_email, subject, body)
    send_email(send_to, subject, render_email(subject, body))
