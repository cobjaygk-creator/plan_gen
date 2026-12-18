from app.config import is_auto_refresh_enabled


def test_auto_refresh_is_off_by_default_local_env():
    # APP_ENV 미설정(로컬 기본값) 상태 — 자동 수집/분류 스케줄러는 꺼져 있어야 한다.
    assert is_auto_refresh_enabled("local") is False


def test_auto_refresh_is_on_only_for_the_literal_production_value():
    assert is_auto_refresh_enabled("production") is True
    # 비슷하게 생긴 값으로 실수해도 켜지면 안 된다 — 명시적인 정확한 값만 허용.
    assert is_auto_refresh_enabled("Production") is False
    assert is_auto_refresh_enabled("prod") is False
    assert is_auto_refresh_enabled("") is False
