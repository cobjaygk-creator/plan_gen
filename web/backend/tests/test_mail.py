import base64
import smtplib

import pytest

from app import mail, mail_sender


def _decoded_body(raw_message: str) -> str:
    body = raw_message.split("\n\n", 1)[1]
    return base64.b64decode(body).decode("utf-8")


def test_send_verification_email_logs_instead_of_sending_when_key_is_unset(monkeypatch, caplog):
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_USER", "")
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_APP_PASSWORD", "")
    with caplog.at_level("WARNING"):
        mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")
    assert "kim@actoz.com" in caplog.text


def test_send_verification_email_sends_via_smtp_when_configured(monkeypatch):
    captured = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            captured["host"] = host
            captured["port"] = port

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            captured["starttls"] = True

        def login(self, user, password):
            captured["login"] = (user, password)

        def sendmail(self, from_addr, to_addrs, message):
            captured["from_addr"] = from_addr
            captured["to_addrs"] = to_addrs
            captured["message"] = message

    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_USER", "sender@gmail.com")
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_APP_PASSWORD", "app-password")
    monkeypatch.setattr(mail_sender, "MAIL_FROM", "sender@gmail.com")
    monkeypatch.setattr(mail_sender.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail, "MAIL_TEST_REDIRECT_TO", "")

    mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")

    assert captured["host"] == "smtp.gmail.com"
    assert captured["login"] == ("sender@gmail.com", "app-password")
    assert captured["to_addrs"] == ["kim@actoz.com"]
    assert "https://example.com/auth/verify?token=abc" in _decoded_body(captured["message"])


def test_send_verification_email_raises_mail_error_on_smtp_failure(monkeypatch):
    class FailingSMTP:
        def __init__(self, host, port, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            raise smtplib.SMTPException("boom")

    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_USER", "sender@gmail.com")
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_APP_PASSWORD", "app-password")
    monkeypatch.setattr(mail_sender.smtplib, "SMTP", FailingSMTP)

    with pytest.raises(mail.MailError):
        mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")
