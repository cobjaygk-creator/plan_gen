import httpx
import pytest

from app import mail


def test_send_verification_email_logs_instead_of_sending_when_key_is_unset(monkeypatch, caplog):
    monkeypatch.setattr(mail, "RESEND_API_KEY", "")
    with caplog.at_level("WARNING"):
        mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")
    assert "kim@actoz.com" in caplog.text
    assert "https://example.com/auth/verify?token=abc" in caplog.text


def test_send_verification_email_posts_to_resend_when_key_is_set(monkeypatch):
    captured = {}

    def fake_post(url, headers, json, timeout):
        captured.update(url=url, headers=headers, json=json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(mail, "RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(mail.httpx, "post", fake_post)

    mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")

    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["headers"]["Authorization"] == "Bearer re_test_key"
    assert captured["json"]["to"] == ["kim@actoz.com"]
    assert "https://example.com/auth/verify?token=abc" in captured["json"]["html"]


def test_send_verification_email_raises_mail_error_on_http_failure(monkeypatch):
    def fake_post(url, headers, json, timeout):
        return httpx.Response(401, request=httpx.Request("POST", url))

    monkeypatch.setattr(mail, "RESEND_API_KEY", "re_test_key")
    monkeypatch.setattr(mail.httpx, "post", fake_post)

    with pytest.raises(mail.MailError):
        mail.send_verification_email("kim@actoz.com", "https://example.com/auth/verify?token=abc")
