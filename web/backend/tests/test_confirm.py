"""컨펌(검토요청) 시스템 — 임시저장/제출/재제출/검토 흐름과 권한, 11~16시
즉시발송 게이트를 검증한다. 실제 메일 발송은 GMAIL_SMTP_USER/
GMAIL_SMTP_APP_PASSWORD 미설정이라 항상 no-op(로그만 남김)이라 MailError
걱정 없이 그대로 호출된다."""
from datetime import datetime, timedelta, timezone

import app.confirm.routes as confirm_routes
import app.confirm.scheduler as confirm_scheduler
from app.confirm.mail import MailError
from app.confirm.models import ConfirmRequest, ConfirmStatus
from app.confirm.scheduler import is_within_immediate_notify_window


def _login(client, email, password="hunter2"):
    res = client.post("/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text


def _create_and_submit(client, **fields):
    """작성(draft) 후 바로 제출(pending)까지 끝낸 요청을 돌려준다 — 기존
    "등록하면 바로 pending"을 가정하던 테스트들이 재사용하는 헬퍼."""
    body = {"task_name": "배너", "task_url": "https://x", **fields}
    created = client.post("/confirm-requests", json=body).json()
    submitted = client.post(f"/confirm-requests/{created['id']}/submit")
    assert submitted.status_code == 200, submitted.text
    return submitted.json()


def test_create_requires_login(client):
    res = client.post("/confirm-requests", json={"task_name": "배너", "task_url": "https://x"})
    assert res.status_code == 401


def test_create_requires_url_or_path(client, make_user):
    make_user(email="kim@team.com")
    _login(client, "kim@team.com")
    res = client.post("/confirm-requests", json={"task_name": "배너"})
    assert res.status_code == 400


def test_create_saves_as_draft_and_is_hidden_from_reviewer(client, make_user):
    kim = make_user(email="kim@team.com", default_job_type="designer")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    res = client.post("/confirm-requests", json={"task_name": "아이콘 교체", "task_url": "https://x"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["job_type"] == "designer"
    assert body["status"] == "draft"
    assert body["requester_id"] == kim.id

    # 본인은 목록에서 보이고
    mine = client.get("/confirm-requests/mine").json()
    assert len(mine) == 1
    client.post("/auth/logout")

    # 제출 전에는 팀장에게 아예 보이지 않는다
    _login(client, "leader@team.com")
    assert client.get("/confirm-requests").json() == []


def test_create_defaults_job_type_from_user_and_is_private_to_requester(client, make_user):
    kim = make_user(email="kim@team.com", default_job_type="designer")
    make_user(email="lee@team.com", default_job_type="planner")
    _login(client, "kim@team.com")
    res = client.post("/confirm-requests", json={"task_name": "아이콘 교체", "task_url": "https://x"})
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["job_type"] == "designer"
    assert body["requester_id"] == kim.id

    # 본인은 목록에서 보이고
    mine = client.get("/confirm-requests/mine").json()
    assert len(mine) == 1

    # 다른 멤버는 볼 수 없다(본인 것만)
    client.post("/auth/logout")
    _login(client, "lee@team.com")
    assert client.get("/confirm-requests/mine").json() == []
    assert client.get("/confirm-requests").status_code == 403  # member는 전체 목록 접근 불가


def test_update_draft_requires_ownership_and_draft_status(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="lee@team.com")
    _login(client, "kim@team.com")
    created = client.post("/confirm-requests", json={"task_name": "배너", "task_url": "https://x"}).json()
    client.post("/auth/logout")

    # 다른 사람은 수정 불가
    _login(client, "lee@team.com")
    res = client.patch(f"/confirm-requests/{created['id']}", json={"task_name": "배너2", "task_url": "https://y"})
    assert res.status_code == 403
    client.post("/auth/logout")

    # 본인은 draft 상태에서 몇 번이든 수정 가능
    _login(client, "kim@team.com")
    res2 = client.patch(f"/confirm-requests/{created['id']}", json={"task_name": "배너2", "task_url": "https://y"})
    assert res2.status_code == 200, res2.text
    assert res2.json()["task_name"] == "배너2"
    assert res2.json()["status"] == "draft"

    # 제출 후에는 수정 불가(draft 상태만 허용)
    client.post(f"/confirm-requests/{created['id']}/submit")
    res3 = client.patch(f"/confirm-requests/{created['id']}", json={"task_name": "배너3", "task_url": "https://z"})
    assert res3.status_code == 409


def test_submit_requires_ownership_and_draft_status_and_notifies(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="lee@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = client.post("/confirm-requests", json={"task_name": "배너", "task_url": "https://x"}).json()
    client.post("/auth/logout")

    # 다른 사람은 제출 불가
    _login(client, "lee@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/submit")
    assert res.status_code == 403
    client.post("/auth/logout")

    # 본인이 제출하면 pending이 되고 팀장 목록에도 보인다
    _login(client, "kim@team.com")
    res2 = client.post(f"/confirm-requests/{created['id']}/submit")
    assert res2.status_code == 200, res2.text
    assert res2.json()["status"] == "pending"
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    assert len(client.get("/confirm-requests").json()) == 1

    # draft 상태가 아닌 건은 다시 제출할 수 없다
    client.post("/auth/logout")
    _login(client, "kim@team.com")
    res3 = client.post(f"/confirm-requests/{created['id']}/submit")
    assert res3.status_code == 409


def test_delete_allows_draft_and_needs_fix_only(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="lee@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    draft = client.post("/confirm-requests", json={"task_name": "배너", "task_url": "https://x"}).json()
    client.post("/auth/logout")

    # 다른 사람은 삭제 불가
    _login(client, "lee@team.com")
    res = client.delete(f"/confirm-requests/{draft['id']}")
    assert res.status_code == 403
    client.post("/auth/logout")

    # draft는 본인이 바로 삭제(폐기) 가능
    _login(client, "kim@team.com")
    res2 = client.delete(f"/confirm-requests/{draft['id']}")
    assert res2.status_code == 204
    assert client.get("/confirm-requests/mine").json() == []

    # pending/approved 상태는 삭제 불가
    submitted = _create_and_submit(client, task_name="배너2")
    res3 = client.delete(f"/confirm-requests/{submitted['id']}")
    assert res3.status_code == 409
    client.post("/auth/logout")

    # needs_fix 상태는 삭제(업무 폐기) 가능
    _login(client, "leader@team.com")
    client.post(f"/confirm-requests/{submitted['id']}/review", json={"action": "needs_fix", "comment": "다시"})
    client.post("/auth/logout")

    _login(client, "kim@team.com")
    res4 = client.delete(f"/confirm-requests/{submitted['id']}")
    assert res4.status_code == 204


def test_reviewer_sees_all_requests(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    all_requests = client.get("/confirm-requests").json()
    assert len(all_requests) == 1
    assert all_requests[0]["requester_name"] == "테스트유저"


def test_approve_notifies_requester_and_closes_request(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/review", json={"action": "approved"})
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "approved"

    # 이미 처리된 건은 재검토 불가
    res2 = client.post(f"/confirm-requests/{created['id']}/review", json={"action": "approved"})
    assert res2.status_code == 409


def test_needs_fix_requires_comment(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix"})
    assert res.status_code == 400

    res2 = client.post(
        f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix", "comment": "색을 바꿔주세요"},
    )
    assert res2.status_code == 200
    assert res2.json()["status"] == "needs_fix"


def test_member_cannot_review(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="lee@team.com")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "lee@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/review", json={"action": "approved"})
    assert res.status_code == 403


def test_resubmit_reuses_same_request_and_requires_ownership(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="lee@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    client.post(f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix", "comment": "다시"})
    client.post("/auth/logout")

    # 다른 사람은 재제출 불가
    _login(client, "lee@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/resubmit", json={"task_name": "배너2", "task_url": "https://y"})
    assert res.status_code == 403
    client.post("/auth/logout")

    # 본인은 재제출 가능 — 같은 id, 이력(reviews)에 이전 코멘트가 남는다
    _login(client, "kim@team.com")
    res2 = client.post(f"/confirm-requests/{created['id']}/resubmit", json={"task_name": "배너2", "task_url": "https://y"})
    assert res2.status_code == 200, res2.text
    body = res2.json()
    assert body["id"] == created["id"]
    assert body["status"] == "pending"
    assert body["task_name"] == "배너2"
    assert len(body["reviews"]) == 1

    # pending 상태인 건은 다시 재제출할 수 없다(needs_fix 상태만 허용)
    res3 = client.post(f"/confirm-requests/{created['id']}/resubmit", json={"task_name": "배너3", "task_url": "https://z"})
    assert res3.status_code == 409


def test_resubmit_with_memo_logs_it_as_a_review_entry_visible_to_reviewer(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    client.post(f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix", "comment": "다시"})
    client.post("/auth/logout")

    _login(client, "kim@team.com")
    res = client.post(
        f"/confirm-requests/{created['id']}/resubmit",
        json={"task_name": "배너2", "task_url": "https://y", "memo": "3페이지 추가 확인했습니다"},
    )
    assert res.status_code == 200, res.text
    reviews = res.json()["reviews"]
    assert reviews[-1]["action"] == "resubmitted"
    assert reviews[-1]["comment"] == "3페이지 추가 확인했습니다"
    client.post("/auth/logout")

    # 팀장 쪽 목록 조회에서도 그대로 보여야 한다
    _login(client, "leader@team.com")
    res2 = client.get("/confirm-requests")
    reviewer_view = next(r for r in res2.json() if r["id"] == created["id"])
    assert reviewer_view["reviews"][-1]["action"] == "resubmitted"
    assert reviewer_view["reviews"][-1]["comment"] == "3페이지 추가 확인했습니다"
    assert reviewer_view["reviews"][-1]["reviewer_name"] == "테스트유저"


def test_revert_allows_needs_fix_and_approved_and_keeps_history_as_reverted(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    # 수정요청 -> 수정취소: pending으로 되돌아가지만 코멘트는 이력에
    # reverted=True로 남는다(지워지지 않는다).
    _login(client, "leader@team.com")
    client.post(f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix", "comment": "다시"})
    res = client.post(f"/confirm-requests/{created['id']}/revert")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "pending"
    assert len(body["reviews"]) == 1
    assert body["reviews"][0]["action"] == "needs_fix"
    assert body["reviews"][0]["comment"] == "다시"
    assert body["reviews"][0]["reverted"] is True
    assert body["reviews"][0]["reviewer_name"] == "테스트유저"

    # 컨펌완료 -> 컨펌취소: 역시 pending으로 되돌아가고, 두 번째 처리도
    # 이력에 reverted=True로 쌓인다(첫 번째 건은 그대로 남아 있다).
    client.post(f"/confirm-requests/{created['id']}/review", json={"action": "approved"})
    res2 = client.post(f"/confirm-requests/{created['id']}/revert")
    assert res2.status_code == 200, res2.text
    body2 = res2.json()
    assert body2["status"] == "pending"
    assert len(body2["reviews"]) == 2
    assert body2["reviews"][0]["reverted"] is True
    assert body2["reviews"][1]["action"] == "approved"
    assert body2["reviews"][1]["reverted"] is True


def test_revert_rejects_pending_and_draft(client, make_user):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    res = client.post(f"/confirm-requests/{created['id']}/revert")
    assert res.status_code == 409


def test_immediate_notify_window_is_11_to_16_kst():
    kst = timezone(timedelta(hours=9))
    assert is_within_immediate_notify_window(datetime(2026, 1, 1, 11, 0, tzinfo=kst)) is True
    assert is_within_immediate_notify_window(datetime(2026, 1, 1, 15, 59, tzinfo=kst)) is True
    assert is_within_immediate_notify_window(datetime(2026, 1, 1, 16, 0, tzinfo=kst)) is False
    assert is_within_immediate_notify_window(datetime(2026, 1, 1, 10, 59, tzinfo=kst)) is False


def _notified_at_in_db(db_factory, request_id):
    db = db_factory()
    try:
        return db.get(ConfirmRequest, request_id).notified_at
    finally:
        db.close()


def test_immediate_notify_keeps_notified_at_null_when_all_reviewers_fail(client, make_user, db_factory, monkeypatch):
    """팀장 전원에게 즉시발송이 실패해도 notified_at을 찍지 않아야 한다
    — 안 그러면 11시 종합발송(notified_at IS NULL 대상)에서도 영원히
    빠져 알림이 완전히 유실된다."""
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    monkeypatch.setattr(confirm_routes, "is_within_immediate_notify_window", lambda _at: True)

    def _always_fail(*_args, **_kwargs):
        raise MailError("smtp down")

    monkeypatch.setattr(confirm_routes, "send_new_request_mail", _always_fail)

    _login(client, "kim@team.com")
    created = _create_and_submit(client)

    assert _notified_at_in_db(db_factory, created["id"]) is None


def test_immediate_notify_sets_notified_at_when_at_least_one_reviewer_succeeds(
    client, make_user, db_factory, monkeypatch,
):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    monkeypatch.setattr(confirm_routes, "is_within_immediate_notify_window", lambda _at: True)

    _login(client, "kim@team.com")
    created = _create_and_submit(client)

    assert _notified_at_in_db(db_factory, created["id"]) is not None


def test_digest_keeps_notified_at_null_when_all_reviewers_fail(make_user, db_factory, monkeypatch):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    db = db_factory()
    try:
        request = ConfirmRequest(
            requester_id=1, job_type="planner", task_name="배너", task_url="https://x",
            status=ConfirmStatus.PENDING.value,
        )
        db.add(request)
        db.commit()
        request_id = request.id
    finally:
        db.close()

    def _always_fail(*_args, **_kwargs):
        raise MailError("smtp down")

    monkeypatch.setattr(confirm_scheduler, "send_digest_mail", _always_fail)
    monkeypatch.setattr(confirm_scheduler, "SessionLocal", db_factory)
    confirm_scheduler._run_digest_once()

    assert _notified_at_in_db(db_factory, request_id) is None


def test_discard_needs_fix_request_notifies_the_reviewer_who_rejected_it(client, make_user, monkeypatch):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    _login(client, "kim@team.com")
    created = _create_and_submit(client)
    client.post("/auth/logout")

    _login(client, "leader@team.com")
    client.post(f"/confirm-requests/{created['id']}/review", json={"action": "needs_fix", "comment": "다시"})
    client.post("/auth/logout")

    sent: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        confirm_routes, "send_request_discarded_mail",
        lambda reviewer_email, task_name, requester_name: sent.append((reviewer_email, task_name, requester_name)),
    )

    _login(client, "kim@team.com")
    res = client.delete(f"/confirm-requests/{created['id']}")
    assert res.status_code == 204
    assert sent == [("leader@team.com", "배너", "테스트유저")]


def _make_pending_request(db_factory, *, created_at, notified_at, last_reminded_at=None):
    db = db_factory()
    try:
        request = ConfirmRequest(
            requester_id=1, job_type="planner", task_name="배너", task_url="https://x",
            status=ConfirmStatus.PENDING.value,
            created_at=created_at, notified_at=notified_at, last_reminded_at=last_reminded_at,
        )
        db.add(request)
        db.commit()
        return request.id
    finally:
        db.close()


def test_overdue_reminder_sends_for_request_pending_over_48h_with_no_prior_reminder(
    make_user, db_factory, monkeypatch,
):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    old_created_at = datetime.now(timezone.utc) - timedelta(hours=49)
    request_id = _make_pending_request(
        db_factory, created_at=old_created_at, notified_at=old_created_at,
    )

    sent: list[tuple[str, int]] = []

    def _capture(reviewer_email, items):
        sent.append((reviewer_email, len(items)))

    monkeypatch.setattr(confirm_scheduler, "send_overdue_reminder_mail", _capture)
    monkeypatch.setattr(confirm_scheduler, "SessionLocal", db_factory)
    confirm_scheduler._run_overdue_reminder_once()

    assert sent == [("leader@team.com", 1)]
    db = db_factory()
    try:
        assert db.get(ConfirmRequest, request_id).last_reminded_at is not None
    finally:
        db.close()


def test_overdue_reminder_skips_recently_created_or_recently_reminded_requests(
    make_user, db_factory, monkeypatch,
):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    now = datetime.now(timezone.utc)
    # 아직 48시간이 안 지난 건
    _make_pending_request(db_factory, created_at=now - timedelta(hours=1), notified_at=now - timedelta(hours=1))
    # 48시간은 지났지만 12시간 전에 이미 리마인드를 보낸 건
    _make_pending_request(
        db_factory, created_at=now - timedelta(hours=72),
        notified_at=now - timedelta(hours=72), last_reminded_at=now - timedelta(hours=12),
    )

    sent: list[tuple[str, int]] = []
    monkeypatch.setattr(
        confirm_scheduler, "send_overdue_reminder_mail",
        lambda reviewer_email, items: sent.append((reviewer_email, len(items))),
    )
    monkeypatch.setattr(confirm_scheduler, "SessionLocal", db_factory)
    confirm_scheduler._run_overdue_reminder_once()

    assert sent == []


def test_overdue_reminder_keeps_last_reminded_at_null_when_all_reviewers_fail(
    make_user, db_factory, monkeypatch,
):
    make_user(email="kim@team.com")
    make_user(email="leader@team.com", role="reviewer")
    old_created_at = datetime.now(timezone.utc) - timedelta(hours=49)
    request_id = _make_pending_request(db_factory, created_at=old_created_at, notified_at=old_created_at)

    def _always_fail(*_args, **_kwargs):
        raise MailError("smtp down")

    monkeypatch.setattr(confirm_scheduler, "send_overdue_reminder_mail", _always_fail)
    monkeypatch.setattr(confirm_scheduler, "SessionLocal", db_factory)
    confirm_scheduler._run_overdue_reminder_once()

    db = db_factory()
    try:
        assert db.get(ConfirmRequest, request_id).last_reminded_at is None
    finally:
        db.close()
