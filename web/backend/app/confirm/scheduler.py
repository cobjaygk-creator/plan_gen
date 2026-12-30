"""컨펌 요청 알림 타이밍.

* 11:00~16:00(KST) 등록/재제출: routes.py가 그 자리에서 즉시 발송한다.
* 그 외 시간: 아무 것도 보내지 않고 쌓아두다가, 매일 11:00(KST)에 이
  스레드가 아직 안 보낸(notified_at IS NULL) pending 건을 모아 종합
  메일 1통으로 보낸다.
* 같은 11:00(KST) 타이밍에, 이미 알림은 갔지만 컨펌대기 상태로 48시간
  이상 그대로 방치된 건이 있으면(그리고 마지막 리마인드로부터 24시간이
  지났으면) 장기 미처리 리마인드 메일도 함께 보낸다 — "등록 알림은
  갔는데 그 뒤로 아무도 안 봤다"를 잡아내기 위함.

팀장 쪽(이 모듈) 알림만 시간 게이트가 있다 — 담당자에게 가는 검토완료
메일(mail.send_review_result_mail)은 시간 제약 없이 항상 즉시 발송되며
이 스케줄러와 무관하다."""
import logging
import sys
import threading
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..database import SessionLocal
from ..models import User
from .mail import MailError, send_digest_mail, send_overdue_reminder_mail
from .models import ConfirmRequest, ConfirmStatus, has_real_email

logger = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9), name="KST")
NOTIFY_HOUR_START_KST = 11
NOTIFY_HOUR_END_KST = 16
DIGEST_HOUR_KST = 11
OVERDUE_THRESHOLD = timedelta(hours=48)
REMINDER_INTERVAL = timedelta(hours=24)


def now_kst() -> datetime:
    return datetime.now(KST)


def _as_aware_utc(dt: datetime | None) -> datetime | None:
    """SQLite는 DateTime(timezone=True) 컬럼이어도 저장 시 tzinfo를 조용히
    버린다 — DB를 거쳐온 값은 naive로 돌아오지만 이 앱의 모든 datetime은
    UTC로 저장되므로(industry_brief/routes.py의 같은 꼼수 참고) 비교 전에
    다시 붙여준다."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def is_within_immediate_notify_window(at: datetime) -> bool:
    return NOTIFY_HOUR_START_KST <= at.hour < NOTIFY_HOUR_END_KST


def _seconds_until_next_digest(now: datetime) -> float:
    target = now.replace(hour=DIGEST_HOUR_KST, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def _run_digest_once() -> None:
    db = SessionLocal()
    try:
        pending = db.scalars(
            select(ConfirmRequest)
            .where(ConfirmRequest.status == ConfirmStatus.PENDING.value)
            .where(ConfirmRequest.notified_at.is_(None))
        ).all()
        if not pending:
            logger.info("confirm: 11:00 KST 종합 발송 대상 없음")
            return
        requesters = {u.id: u for u in db.query(User).all()}
        reviewers = [u for u in requesters.values() if u.role == "reviewer" and has_real_email(u)]
        items = [(r, requesters[r.requester_id].name) for r in pending]
        sent_count = 0
        for reviewer in reviewers:
            try:
                send_digest_mail(reviewer.email, items)
                sent_count += 1
            except MailError:
                continue
        if sent_count == 0:
            # 팀장 전원에게 발송 실패(또는 reviewer가 한 명도 없음) —
            # notified_at을 찍으면 이 건들은 다음날 종합발송 대상에서도
            # 영원히 빠져버린다. 발송을 한 번도 성공 못했으면 null로
            # 남겨둬서 다음 11시에 다시 시도되게 한다.
            logger.warning(
                "confirm: 11:00 KST 종합 발송 전원 실패 — notified_at 보류 (%d건, 수신자 %d명)",
                len(pending), len(reviewers),
            )
            return
        sent_at = now_kst()
        for r in pending:
            r.notified_at = sent_at
        db.commit()
        logger.info("confirm: 11:00 KST 종합 발송 완료 (%d건, 수신자 %d명)", len(pending), len(reviewers))
    except Exception:
        logger.exception("confirm: 11:00 KST 종합 발송 실패")
    finally:
        db.close()


def _run_overdue_reminder_once() -> None:
    db = SessionLocal()
    try:
        now = now_kst()
        pending = db.scalars(
            select(ConfirmRequest)
            .where(ConfirmRequest.status == ConfirmStatus.PENDING.value)
            .where(ConfirmRequest.notified_at.isnot(None))
        ).all()
        overdue = [
            r for r in pending
            if now - _as_aware_utc(r.created_at) >= OVERDUE_THRESHOLD
            and (
                r.last_reminded_at is None
                or now - _as_aware_utc(r.last_reminded_at) >= REMINDER_INTERVAL
            )
        ]
        if not overdue:
            logger.info("confirm: 장기 미처리 리마인드 대상 없음")
            return
        requesters = {u.id: u for u in db.query(User).all()}
        reviewers = [u for u in requesters.values() if u.role == "reviewer" and has_real_email(u)]
        items = [(r, requesters[r.requester_id].name) for r in overdue]
        sent_count = 0
        for reviewer in reviewers:
            try:
                send_overdue_reminder_mail(reviewer.email, items)
                sent_count += 1
            except MailError:
                continue
        if sent_count == 0:
            # notified_at 때와 같은 이유 — last_reminded_at을 찍으면
            # 24시간 동안 재시도가 안 된다. 보류해서 다음 11시에 다시
            # 시도되게 한다.
            logger.warning(
                "confirm: 장기 미처리 리마인드 전원 실패 — last_reminded_at 보류 (%d건, 수신자 %d명)",
                len(overdue), len(reviewers),
            )
            return
        reminded_at = now
        for r in overdue:
            r.last_reminded_at = reminded_at
        db.commit()
        logger.info("confirm: 장기 미처리 리마인드 발송 완료 (%d건, 수신자 %d명)", len(overdue), len(reviewers))
    except Exception:
        logger.exception("confirm: 장기 미처리 리마인드 실패")
    finally:
        db.close()


def _loop() -> None:
    while True:
        wait_seconds = _seconds_until_next_digest(now_kst())
        threading.Event().wait(wait_seconds)
        _run_digest_once()
        _run_overdue_reminder_once()


def start_confirm_digest_scheduler() -> None:
    """앱 시작 시 한 번 호출. pytest 안에서는 띄우지 않는다(다른 자동
    스케줄러들과 같은 이유 — scheduler.py의 start_daily_refresh_scheduler
    참고)."""
    if "pytest" in sys.modules:
        return
    threading.Thread(target=_loop, name="confirm-daily-digest", daemon=True).start()
    logger.info("confirm: daily 11:00 KST digest scheduler started")
