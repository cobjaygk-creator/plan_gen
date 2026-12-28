def _captured_mail(monkeypatch):
    """send_verification_email을 가짜로 바꿔 실제 네트워크 호출 없이 (받는
    사람, 인증 링크)를 받아적게 한다."""
    sent = []
    monkeypatch.setattr(
        "app.routers.auth.send_verification_email",
        lambda to_email, verify_url: sent.append((to_email, verify_url)),
    )
    return sent


def _extract_token(verify_url: str) -> str:
    return verify_url.split("token=", 1)[1]


def test_register_rejects_non_company_domain(client, monkeypatch):
    _captured_mail(monkeypatch)
    res = client.post(
        "/auth/register", json={"email": "kim@gmail.com", "password": "correcthorse", "name": "김기획"},
    )
    assert res.status_code == 400


def test_register_sends_a_verification_email_and_creates_an_unverified_account(client, db_factory, monkeypatch):
    sent = _captured_mail(monkeypatch)
    res = client.post(
        "/auth/register", json={"email": "Kim@actoz.com", "password": "correcthorse", "name": "김기획"},
    )
    assert res.status_code == 201
    assert len(sent) == 1
    to_email, verify_url = sent[0]
    assert to_email == "kim@actoz.com"  # 소문자로 정규화
    assert "/auth/verify?token=" in verify_url

    from app.models import User
    user = db_factory().query(User).filter(User.email == "kim@actoz.com").first()
    assert user is not None and user.is_verified is False


def test_register_rejects_emails_not_on_the_team_allowlist(client, monkeypatch):
    _captured_mail(monkeypatch)
    monkeypatch.setattr("app.routers.auth.SIGNUP_ALLOWED_EMAILS", {"sanso@actoz.com"})

    res = client.post(
        "/auth/register", json={"email": "kim@actoz.com", "password": "correcthorse", "name": "김기획"},
    )
    assert res.status_code == 400


def test_register_allows_emails_on_the_team_allowlist(client, monkeypatch):
    sent = _captured_mail(monkeypatch)
    monkeypatch.setattr("app.routers.auth.SIGNUP_ALLOWED_EMAILS", {"sanso@actoz.com"})

    res = client.post(
        "/auth/register", json={"email": "Sanso@actoz.com", "password": "correcthorse", "name": "김주영"},
    )
    assert res.status_code == 201
    assert len(sent) == 1


def test_register_rejects_duplicate_email(client, make_user, monkeypatch):
    _captured_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")
    res = client.post(
        "/auth/register", json={"email": "kim@actoz.com", "password": "another1", "name": "김기획"},
    )
    assert res.status_code == 409


def test_login_blocked_until_email_is_verified(client, monkeypatch):
    sent = _captured_mail(monkeypatch)
    client.post("/auth/register", json={"email": "kim@actoz.com", "password": "correcthorse", "name": "김기획"})

    blocked = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})
    assert blocked.status_code == 403

    _, verify_url = sent[0]
    verify_res = client.get(f"/auth/verify?token={_extract_token(verify_url)}", follow_redirects=False)
    assert verify_res.status_code in (302, 307)
    assert verify_res.headers["location"] == "/verify-result?ok=1"

    ok = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})
    assert ok.status_code == 200


def test_verify_rejects_unknown_token(client):
    res = client.get("/auth/verify?token=not-a-real-token", follow_redirects=False)
    assert res.headers["location"] == "/verify-result?ok=0&reason=invalid"


def test_verify_rejects_a_token_already_used(client, monkeypatch):
    sent = _captured_mail(monkeypatch)
    client.post("/auth/register", json={"email": "kim@actoz.com", "password": "correcthorse", "name": "김기획"})
    token = _extract_token(sent[0][1])

    first = client.get(f"/auth/verify?token={token}", follow_redirects=False)
    assert first.headers["location"] == "/verify-result?ok=1"

    second = client.get(f"/auth/verify?token={token}", follow_redirects=False)
    assert second.headers["location"] == "/verify-result?ok=0&reason=used"


def test_verify_rejects_an_expired_token(client, make_user, db_factory, monkeypatch):
    from datetime import timedelta
    from app.models import EmailVerificationToken, _utcnow
    from app.tokens import generate_token, hash_token

    user = make_user(email="kim@actoz.com", password="correcthorse", is_verified=False)
    token = generate_token()
    db = db_factory()
    db.add(EmailVerificationToken(
        user_id=user.id, token_hash=hash_token(token), expires_at=_utcnow() - timedelta(seconds=1),
    ))
    db.commit()

    res = client.get(f"/auth/verify?token={token}", follow_redirects=False)
    assert res.headers["location"] == "/verify-result?ok=0&reason=expired"


def test_resend_verification_gives_the_same_reply_whether_or_not_the_account_exists(client, make_user, monkeypatch):
    _captured_mail(monkeypatch)
    make_user(email="verified@actoz.com", password="correcthorse", is_verified=True)
    make_user(email="pending@actoz.com", password="correcthorse", is_verified=False)

    unknown = client.post("/auth/resend-verification", json={"email": "nobody@actoz.com"})
    already_verified = client.post("/auth/resend-verification", json={"email": "verified@actoz.com"})
    pending = client.post("/auth/resend-verification", json={"email": "pending@actoz.com"})

    assert unknown.status_code == already_verified.status_code == pending.status_code == 200
    assert unknown.json() == already_verified.json() == pending.json()


def test_resend_verification_actually_sends_a_new_email_for_a_pending_account(client, make_user, monkeypatch):
    sent = _captured_mail(monkeypatch)
    make_user(email="pending@actoz.com", password="correcthorse", is_verified=False)

    client.post("/auth/resend-verification", json={"email": "pending@actoz.com"})
    assert len(sent) == 1
    assert sent[0][0] == "pending@actoz.com"


def test_resend_verification_is_rate_limited(client, make_user, monkeypatch):
    sent = _captured_mail(monkeypatch)
    make_user(email="pending@actoz.com", password="correcthorse", is_verified=False)

    client.post("/auth/resend-verification", json={"email": "pending@actoz.com"})
    client.post("/auth/resend-verification", json={"email": "pending@actoz.com"})
    assert len(sent) == 1  # 두 번째는 쿨다운 안에 있어 조용히 무시됨


def test_login_with_correct_credentials_succeeds(client, make_user):
    make_user(email="kim@team.com", password="correcthorse", name="김기획")
    res = client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    assert res.status_code == 200
    assert res.json()["email"] == "kim@team.com"
    assert res.json()["name"] == "김기획"
    assert "password" not in res.json()
    assert "password_hash" not in res.json()


def test_login_with_wrong_password_rejected(client, make_user):
    make_user(email="kim@team.com", password="correcthorse")
    res = client.post("/auth/login", json={"email": "kim@team.com", "password": "wrongpass"})
    assert res.status_code == 401


def test_login_with_unknown_email_rejected(client):
    res = client.post("/auth/login", json={"email": "nobody@team.com", "password": "whatever"})
    assert res.status_code == 401


def test_login_error_message_does_not_reveal_which_field_was_wrong(client, make_user):
    make_user(email="kim@team.com", password="correcthorse")
    wrong_password = client.post("/auth/login", json={"email": "kim@team.com", "password": "nope"})
    unknown_email = client.post("/auth/login", json={"email": "nobody@team.com", "password": "nope"})
    assert wrong_password.json()["detail"] == unknown_email.json()["detail"]


def test_me_requires_login(client):
    res = client.get("/auth/me")
    assert res.status_code == 401


def test_me_returns_current_user_after_login(client, make_user):
    make_user(email="kim@team.com", password="correcthorse", name="김기획")
    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    res = client.get("/auth/me")
    assert res.status_code == 200
    assert res.json()["email"] == "kim@team.com"


def test_logout_clears_session(client, make_user):
    make_user(email="kim@team.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    assert client.get("/auth/me").status_code == 200

    client.post("/auth/logout")
    assert client.get("/auth/me").status_code == 401


def test_health_check_does_not_require_login(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"ok": True}


def test_access_logs_require_admin_login(client, make_user):
    res = client.get("/auth/access-logs")
    assert res.status_code == 401  # 아예 로그인하지 않은 경우

    make_user(email="kim@team.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    res = client.get("/auth/access-logs")
    assert res.status_code == 403  # 로그인은 했지만 관리자 계정이 아닌 경우


def test_login_records_access_log_visible_only_to_admin(client, make_user, monkeypatch):
    import app.deps as deps_module
    monkeypatch.setattr(deps_module, "ADMIN_EMAILS", {"admin@team.com"})

    make_user(email="admin@team.com", password="correcthorse", name="관리자")
    make_user(email="kim@team.com", password="correcthorse", name="김기획")

    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    client.post("/auth/logout")
    client.post("/auth/login", json={"email": "admin@team.com", "password": "correcthorse"})

    res = client.get("/auth/access-logs")
    assert res.status_code == 200
    emails = [row["email"] for row in res.json()]
    assert emails == ["admin@team.com", "kim@team.com"]  # 최신순
    assert all(row["ip_address"] for row in res.json())


def test_site_visits_require_admin(client, make_user):
    res = client.get("/auth/site-visits")
    assert res.status_code == 401

    make_user(email="kim@team.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    res = client.get("/auth/site-visits")
    assert res.status_code == 403


def test_site_visits_are_visible_to_admin(client, make_user, db_factory, monkeypatch):
    # 로그인 없이 쓰는 시스템이라(가입 자체가 없음) 실제 접속 통계는
    # main.py의 SPA 캐치올이 남긴 SiteVisit이 유일한 출처다 — 여기서는
    # 그 라우트를 직접 거치지 않고 DB에 미리 적재해, "관리자만 조회
    # 가능한지"와 "최신순 정렬"만 이 엔드포인트 자체의 책임으로 검증한다.
    from datetime import datetime, timedelta, timezone
    import app.deps as deps_module
    from app.models import SiteVisit
    monkeypatch.setattr(deps_module, "ADMIN_EMAILS", {"admin@team.com"})
    make_user(email="admin@team.com", password="correcthorse", name="관리자")

    now = datetime.now(timezone.utc)
    db = db_factory()
    db.add(SiteVisit(ip_address="1.2.3.4", path="/event-bench", occurred_at=now - timedelta(minutes=1)))
    db.add(SiteVisit(ip_address="5.6.7.8", path="/", occurred_at=now))
    db.commit()

    client.post("/auth/login", json={"email": "admin@team.com", "password": "correcthorse"})
    res = client.get("/auth/site-visits")
    assert res.status_code == 200
    paths = [row["path"] for row in res.json()]
    assert paths == ["/", "/event-bench"]  # insertion(=시간)순의 역순 — 최신순


def test_users_list_requires_admin(client, make_user):
    res = client.get("/auth/users")
    assert res.status_code == 401

    make_user(email="kim@team.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    res = client.get("/auth/users")
    assert res.status_code == 403


def test_users_list_shows_all_members_to_admin(client, make_user, monkeypatch):
    import app.deps as deps_module
    monkeypatch.setattr(deps_module, "ADMIN_EMAILS", {"admin@team.com"})

    make_user(email="admin@team.com", password="correcthorse", name="관리자")
    make_user(email="kim@team.com", password="correcthorse", name="김기획", is_verified=False)

    client.post("/auth/login", json={"email": "admin@team.com", "password": "correcthorse"})
    res = client.get("/auth/users")
    assert res.status_code == 200
    body = res.json()
    emails = {row["email"] for row in body}
    assert emails == {"admin@team.com", "kim@team.com"}
    kim = next(row for row in body if row["email"] == "kim@team.com")
    assert kim["is_verified"] is False
    assert kim["name"] == "김기획"


def test_reset_password_requires_admin(client, make_user):
    target = make_user(email="kim@team.com", password="correcthorse")
    res = client.post(f"/auth/users/{target.id}/reset-password")
    assert res.status_code == 401

    make_user(email="member@team.com", password="correcthorse")
    client.post("/auth/login", json={"email": "member@team.com", "password": "correcthorse"})
    res = client.post(f"/auth/users/{target.id}/reset-password")
    assert res.status_code == 403


def test_reset_password_issues_a_new_random_password_the_old_one_no_longer_works(client, make_user, monkeypatch):
    import app.deps as deps_module
    monkeypatch.setattr(deps_module, "ADMIN_EMAILS", {"admin@team.com"})
    make_user(email="admin@team.com", password="correcthorse", name="관리자")
    target = make_user(email="kim@team.com", password="correcthorse", name="김기획")

    client.post("/auth/login", json={"email": "admin@team.com", "password": "correcthorse"})
    res = client.post(f"/auth/users/{target.id}/reset-password")
    assert res.status_code == 200
    new_password = res.json()["password"]
    assert len(new_password) == 10

    client.post("/auth/logout")
    old_login = client.post("/auth/login", json={"email": "kim@team.com", "password": "correcthorse"})
    assert old_login.status_code == 401

    new_login = client.post("/auth/login", json={"email": "kim@team.com", "password": new_password})
    assert new_login.status_code == 200


def test_reset_password_rejects_unknown_user(client, make_user, monkeypatch):
    import app.deps as deps_module
    monkeypatch.setattr(deps_module, "ADMIN_EMAILS", {"admin@team.com"})
    make_user(email="admin@team.com", password="correcthorse", name="관리자")

    client.post("/auth/login", json={"email": "admin@team.com", "password": "correcthorse"})
    res = client.post("/auth/users/999999/reset-password")
    assert res.status_code == 404


def _captured_reset_mail(monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.routers.auth.send_password_reset_email",
        lambda to_email, reset_url: sent.append((to_email, reset_url)),
    )
    return sent


def _extract_reset_token(reset_url: str) -> str:
    return reset_url.split("token=", 1)[1]


def test_forgot_password_gives_the_same_reply_whether_or_not_the_account_exists(client, make_user, monkeypatch):
    _captured_reset_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")

    known = client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    unknown = client.post("/auth/forgot-password", json={"email": "nobody@actoz.com"})

    assert known.status_code == unknown.status_code == 200
    assert known.json() == unknown.json()


def test_forgot_password_sends_a_reset_email_for_an_existing_account(client, make_user, monkeypatch):
    sent = _captured_reset_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")

    client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    assert len(sent) == 1
    assert sent[0][0] == "kim@actoz.com"
    assert "reset-password?token=" in sent[0][1]


def test_forgot_password_is_rate_limited(client, make_user, monkeypatch):
    sent = _captured_reset_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")

    client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    assert len(sent) == 1  # 두 번째는 쿨다운 안에 있어 조용히 무시됨


def test_reset_password_changes_password_and_old_password_no_longer_works(client, make_user, monkeypatch):
    sent = _captured_reset_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")

    client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    token = _extract_reset_token(sent[0][1])

    res = client.post("/auth/reset-password", json={"token": token, "new_password": "brandnew1"})
    assert res.status_code == 200

    old_login = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})
    assert old_login.status_code == 401

    new_login = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "brandnew1"})
    assert new_login.status_code == 200


def test_reset_password_token_is_single_use(client, make_user, monkeypatch):
    sent = _captured_reset_mail(monkeypatch)
    make_user(email="kim@actoz.com", password="correcthorse")

    client.post("/auth/forgot-password", json={"email": "kim@actoz.com"})
    token = _extract_reset_token(sent[0][1])

    first = client.post("/auth/reset-password", json={"token": token, "new_password": "brandnew1"})
    assert first.status_code == 200

    second = client.post("/auth/reset-password", json={"token": token, "new_password": "anotherone"})
    assert second.status_code == 400


def test_reset_password_rejects_unknown_token(client):
    res = client.post("/auth/reset-password", json={"token": "not-a-real-token", "new_password": "brandnew1"})
    assert res.status_code == 400


def test_change_password_requires_login(client):
    res = client.post("/auth/change-password", json={"current_password": "x", "new_password": "brandnew1"})
    assert res.status_code == 401


def test_change_password_rejects_wrong_current_password(client, make_user):
    make_user(email="kim@actoz.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})

    res = client.post("/auth/change-password", json={"current_password": "wrongpass", "new_password": "brandnew1"})
    assert res.status_code == 400

    # 비밀번호가 바뀌지 않았어야 한다
    client.post("/auth/logout")
    still_old = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})
    assert still_old.status_code == 200


def test_change_password_succeeds_with_correct_current_password(client, make_user):
    make_user(email="kim@actoz.com", password="correcthorse")
    client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})

    res = client.post("/auth/change-password", json={"current_password": "correcthorse", "new_password": "brandnew1"})
    assert res.status_code == 200

    client.post("/auth/logout")
    old_login = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "correcthorse"})
    assert old_login.status_code == 401

    new_login = client.post("/auth/login", json={"email": "kim@actoz.com", "password": "brandnew1"})
    assert new_login.status_code == 200
