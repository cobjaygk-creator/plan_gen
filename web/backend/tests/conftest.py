import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, get_db
from app.main import app
from app.models import User
from app.security import hash_password


@pytest.fixture(autouse=True)
def _never_send_real_mail_in_tests(monkeypatch):
    # 테스트는 실제 메일을 보내면 안 된다는 가정 위에서 짜여 있다(mail_sender.
    # is_configured()가 false면 로그만 남기고 끝) — 로컬 .env에 실 Gmail
    # 자격증명이 들어가 있어도(실수로 넣었거나 로컬 수동 테스트용으로 잠깐
    # 넣어둔 경우) pytest가 그 값을 읽어 매번 실제 메일을 발송해버린 적이
    # 있어, .env 내용과 무관하게 항상 비워 안전망으로 둔다.
    from app import mail_sender
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_USER", "")
    monkeypatch.setattr(mail_sender, "GMAIL_SMTP_APP_PASSWORD", "")


@pytest.fixture(autouse=True)
def _clear_brief_cache():
    # _brief_cache는 모듈 레벨 dict라 프로세스(=테스트 세션) 전체에 걸쳐
    # 산다 — db_factory는 테스트마다 새 SQLite 파일을 쓰지만 PK는 매번 1부터
    # 다시 시작하므로, 캐시를 안 비우면 이전 테스트의 brief.id=1로 채워둔
    # 캐시 항목을 이번 테스트가 그대로 돌려받는 오염이 생긴다(캐시 키가
    # 분 단위로 뭉치도록 고친 뒤 실제로 발생 확인).
    from app.industry_brief.routes import _brief_cache
    _brief_cache.clear()
    yield
    _brief_cache.clear()


@pytest.fixture()
def db_factory(tmp_path):
    # isolated per-test SQLite DB file — no shared state across tests, and
    # never touches the real web/backend/data/plan_gen.db
    engine = create_engine(
        f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False}
    )
    TestSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)
    return TestSessionLocal


@pytest.fixture()
def client(db_factory, tmp_path, monkeypatch):
    def override_get_db():
        db = db_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # pipeline_runner.run_generation() runs in a background thread and opens
    # its own DB session via the module-level SessionLocal — it doesn't go
    # through FastAPI's dependency injection, so the override above alone
    # doesn't reach it. Patch it directly, and redirect its file dirs into
    # tmp_path so tests never touch the real web/backend/data/.
    from app import pipeline_runner
    monkeypatch.setattr(pipeline_runner, "SessionLocal", db_factory)
    monkeypatch.setattr(pipeline_runner, "UPLOAD_DIR", tmp_path / "uploads")
    monkeypatch.setattr(pipeline_runner, "OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(pipeline_runner, "IMAGE_DIR", tmp_path / "images")

    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(db_factory):
    def _make_user(
        email="user@example.com", password="hunter2", name="테스트유저", is_verified=True,
        role="member", default_job_type="planner",
    ):
        db = db_factory()
        try:
            user = User(
                email=email, password_hash=hash_password(password), name=name, is_verified=is_verified,
                role=role, default_job_type=default_job_type,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            return user
        finally:
            db.close()
    return _make_user
