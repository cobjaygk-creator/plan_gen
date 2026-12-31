from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import inspect, text
from starlette.middleware.sessions import SessionMiddleware

from .config import CONFIRM_UPLOAD_DIR, SESSION_COOKIE_NAME, SESSION_MAX_AGE_SECONDS, SESSION_SECRET_KEY
from .database import Base, engine, get_db
from .media_cache import THUMBNAIL_DIR
from .models import SiteVisit
from .industry_brief.routes import router as industry_brief_router
from .industry_brief.scheduler import start_daily_refresh_scheduler
from .event_bench.routes import router as event_bench_router
from .preregistration.routes import router as preregistration_router
from .game_sites.routes import router as game_sites_router
from .sentiment_checker.routes import router as sentiment_checker_router
from .wireframe.routes import router as wireframe_router
from .confirm.routes import router as confirm_router
from .confirm.scheduler import start_confirm_digest_scheduler
from .routers import auth, generations

Base.metadata.create_all(bind=engine)
# Lightweight additive migration for existing local/OCI SQLite databases.
if "wireframe_generations" in inspect(engine).get_table_names():
    columns = {column["name"] for column in inspect(engine).get_columns("wireframe_generations")}
    if "output_path" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE wireframe_generations ADD COLUMN output_path VARCHAR(500)"))
if "users" in inspect(engine).get_table_names():
    columns = {column["name"] for column in inspect(engine).get_columns("users")}
    if "is_verified" not in columns:
        # 이 칸이 생기기 전부터 있던 계정(관리자가 직접 만든 계정)은 전부
        # 이미 검증된 것으로 취급한다 — 안 그러면 자율 가입 기능을 넣는
        # 순간 기존 계정 전부가 로그인이 막혀버린다.
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ADD COLUMN is_verified BOOLEAN DEFAULT 1"))
if "users" in inspect(engine).get_table_names():
    columns = {column["name"] for column in inspect(engine).get_columns("users")}
    if "role" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) DEFAULT 'member'"))
    if "default_job_type" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ADD COLUMN default_job_type VARCHAR(20) DEFAULT 'planner'"))
if "confirm_reviews" in inspect(engine).get_table_names():
    columns = {column["name"] for column in inspect(engine).get_columns("confirm_reviews")}
    if "reverted" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE confirm_reviews ADD COLUMN reverted BOOLEAN DEFAULT 0"))
if "confirm_requests" in inspect(engine).get_table_names():
    columns = {column["name"] for column in inspect(engine).get_columns("confirm_requests")}
    if "last_reminded_at" not in columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE confirm_requests ADD COLUMN last_reminded_at DATETIME"))


@asynccontextmanager
async def _lifespan(_: FastAPI):
    # 업계동향: 매일 오전 7시(KST) 자동 갱신, 그 전까지는 이전 스냅샷 유지.
    start_daily_refresh_scheduler()
    # 컨펌 요청: 매일 11시(KST) 종합 발송(11~16시 등록 건은 그 자리에서 즉시 발송).
    start_confirm_digest_scheduler()
    yield


app = FastAPI(title="UX Insight API", lifespan=_lifespan)

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET_KEY,
    session_cookie=SESSION_COOKIE_NAME,
    max_age=SESSION_MAX_AGE_SECONDS,
    same_site="lax",
    https_only=False,  # flip to True once served behind HTTPS in production
)

app.include_router(auth.router)
app.include_router(generations.router)
app.include_router(industry_brief_router)
app.include_router(event_bench_router)
app.include_router(preregistration_router)
app.include_router(game_sites_router)
app.include_router(sentiment_checker_router)
app.include_router(wireframe_router)
app.include_router(confirm_router)


@app.get("/health")
def health():
    return {"ok": True}


# Single-process local use: once `npm run build` has produced
# web/frontend/dist, serve it from this same FastAPI process instead of
# needing a separate Vite dev server running alongside it. Registered
# after the API routers above, so /auth/*, /generations/*, /health still
# take priority — Starlette matches routes in registration order.
# 캐시된 썸네일 전용 마운트 — web/frontend/dist(매 배포마다 CI에서 새로
# 빌드해 통째로 덮어씀)가 아니라 배포 rsync에서 제외되는 영속 디렉터리
# (web/backend/data/thumbnails/)에서 직접 서빙한다. 예전엔 dist 밑에
# 캐싱했었는데, 그러면 서버가 방금 캐싱한 썸네일이 다음 배포 때마다
# 사라지는 문제가 실제로 있었다(이터널 리턴/어둠의전설에서 확인).
THUMBNAIL_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/data/thumbnails", StaticFiles(directory=THUMBNAIL_DIR), name="thumbnails")
app.mount("/data/confirm-uploads", StaticFiles(directory=CONFIRM_UPLOAD_DIR), name="confirm-uploads")

_FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
# 브라우저가 매 방문마다 자동으로 조용히 요청하는 경로들 — dist에 실제
# 파일이 없어(favicon.ico 대신 favicon.svg만 있음) SPA 폴백을 타는 바람에
# "실제 페이지 방문"인 것처럼 접속 통계에 매번 같이 찍혔다(직접 확인).
_SPA_VISIT_LOG_IGNORE = {"favicon.ico", "robots.txt", "sitemap.xml"}
if _FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=_FRONTEND_DIST / "assets"), name="frontend-assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str, request: Request, db: Session = Depends(get_db)):
        # ../ 로 dist 밖의 파일(.env, DB 등)을 읽지 못하도록 실제 경로가
        # dist 안인지 확인한다.
        candidate = (_FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(_FRONTEND_DIST.resolve()):
            return FileResponse(candidate)
        # 로그인 없이 쓰는 시스템이라 실제 방문 통계는 로그인이 아니라
        # 여기서 잡는다 — index.html을 내려줄 때만(정적 파일 자체를
        # 서빙하는 위 분기 제외) 기록하면 리액트 라우터의 화면 내 탭
        # 전환(서버 요청이 없다)은 안 잡히고, 새 탭/새로고침/직접 URL
        # 접근 같은 진짜 접속만 잡힌다.
        if full_path not in _SPA_VISIT_LOG_IGNORE:
            db.add(SiteVisit(
                ip_address=request.client.host if request.client else "unknown",
                path=f"/{full_path}",
            ))
            db.commit()
        return FileResponse(_FRONTEND_DIST / "index.html")
