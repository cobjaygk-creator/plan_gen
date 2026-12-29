"""개인 Gmail 계정의 SMTP(앱 비밀번호)로 메일을 보낸다 — mail.py와
confirm/mail.py가 공유하는 발송 로직. GMAIL_SMTP_USER/GMAIL_SMTP_APP_PASSWORD가
없으면(로컬 개발 기본값) 실제로 보내지 않고 로그만 남긴다."""
import logging
import smtplib
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

from .config import GMAIL_SMTP_APP_PASSWORD, GMAIL_SMTP_USER, MAIL_FROM, MAIL_FROM_NAME

logger = logging.getLogger(__name__)

_SMTP_HOST = "smtp.gmail.com"
_SMTP_PORT = 587


class MailError(Exception):
    pass


def is_configured() -> bool:
    return bool(GMAIL_SMTP_USER and GMAIL_SMTP_APP_PASSWORD)


def send_email(to_email: str, subject: str, html: str) -> None:
    if not is_configured():
        logger.warning("GMAIL_SMTP_USER/GMAIL_SMTP_APP_PASSWORD 미설정 — 실제 발송 대신 로그만 남김: %s / %s", to_email, subject)
        return

    message = MIMEText(html, "html", "utf-8")
    message["Subject"] = subject
    message["From"] = formataddr((str(Header(MAIL_FROM_NAME, "utf-8")), MAIL_FROM))
    message["To"] = to_email

    try:
        with smtplib.SMTP(_SMTP_HOST, _SMTP_PORT, timeout=10) as smtp:
            smtp.starttls()
            smtp.login(GMAIL_SMTP_USER, GMAIL_SMTP_APP_PASSWORD)
            smtp.sendmail(MAIL_FROM, [to_email], message.as_string())
    except smtplib.SMTPException as error:
        logger.exception("메일 발송 실패: %s / %s", to_email, subject)
        raise MailError(f"메일 발송 실패: {error}") from error
