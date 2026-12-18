from datetime import datetime

from app.industry_brief.periods import KST
from app.industry_brief.scheduler import (
    BENCH_REFRESH_HOURS_KST,
    _seconds_until_next_hour,
    _seconds_until_next_run,
    start_daily_refresh_scheduler,
)
import threading


def test_seconds_until_next_run_same_day_before_seven():
    now = datetime(2026, 9, 7, 3, 0, 0, tzinfo=KST)
    seconds = _seconds_until_next_run(now)
    assert seconds == 4 * 3600


def test_seconds_until_next_run_rolls_over_after_seven():
    now = datetime(2026, 9, 7, 7, 0, 1, tzinfo=KST)
    seconds = _seconds_until_next_run(now)
    # Just past 07:00 -> waits almost a full day for tomorrow's 07:00.
    assert 23 * 3600 < seconds < 24 * 3600


def test_seconds_until_next_run_exactly_at_seven_rolls_to_tomorrow():
    now = datetime(2026, 9, 7, 7, 0, 0, tzinfo=KST)
    seconds = _seconds_until_next_run(now)
    assert seconds == 24 * 3600


def test_bench_refresh_runs_three_times_a_day():
    # 2026-12-18부터 타사 이벤트/사이트 갱신을 매시간에서 하루 3번(07/12/16시)으로
    # 줄였다 — 기계적으로 보이는 매시간 접속 패턴이 일부 소스의 차단 위험을
    # 키운다는 판단에 따른 것.
    assert BENCH_REFRESH_HOURS_KST == (7, 12, 16)


def test_seconds_until_next_hour_picks_the_nearest_upcoming_hour_today():
    now = datetime(2026, 12, 18, 9, 30, 0, tzinfo=KST)
    seconds = _seconds_until_next_hour(now, BENCH_REFRESH_HOURS_KST)
    assert seconds == 2.5 * 3600  # 다음은 오늘 12시


def test_seconds_until_next_hour_rolls_over_to_tomorrows_first_hour():
    now = datetime(2026, 12, 18, 16, 0, 1, tzinfo=KST)
    seconds = _seconds_until_next_hour(now, BENCH_REFRESH_HOURS_KST)
    # 오늘 16시를 막 지났으니 내일 07시까지 — 거의 15시간 남음.
    assert 14 * 3600 < seconds < 15 * 3600


def test_seconds_until_next_hour_exactly_at_a_scheduled_hour_waits_for_the_next_one():
    now = datetime(2026, 12, 18, 7, 0, 0, tzinfo=KST)
    seconds = _seconds_until_next_hour(now, BENCH_REFRESH_HOURS_KST)
    assert seconds == 5 * 3600  # 07시 정각이면 다음은 12시


def test_scheduler_does_not_start_a_thread_under_pytest():
    before = threading.active_count()
    start_daily_refresh_scheduler()
    assert threading.active_count() == before
