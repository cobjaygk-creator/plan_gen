"""Backend settings, loaded from environment (.env at repo root, same file
the CLI pipeline already uses for ANTHROPIC_API_KEY)."""
import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(REPO_ROOT / ".env")

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BACKEND_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

# 컨펌 코멘트에 첨부하는 이미지(스샷) 저장 경로.
CONFIRM_UPLOAD_DIR = DATA_DIR / "confirm_uploads"
CONFIRM_UPLOAD_DIR.mkdir(exist_ok=True)

# Deployment jobs can point the isolated benchmark collector at a separate
# SQLite file. Local use keeps the original database path unchanged.
DATABASE_URL = os.environ.get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'plan_gen.db'}")

# event_bench/game_sites write their archives under this root. A CI job that
# commits its own collection results back to git (the GitHub Pages workflow)
# must point this at a directory the job owns — otherwise its commit tracks
# the same path local dev writes to, and a later `git pull` silently
# overwrites a developer's locally-accumulated archive with the CI's leaner
# one (confirmed: this actually happened — a local 231-event event_bench
# archive was overwritten down to 166 after pulling the workflow's first
# commit). Local use keeps the original shared "data" directory unchanged.
BENCHMARK_DATA_DIR = Path(os.environ.get("BENCHMARK_DATA_DIR", str(DATA_DIR)))
BENCHMARK_DATA_DIR.mkdir(parents=True, exist_ok=True)

# Signs the session cookie (itsdangerous) — a real deployment must set this
# in .env; the fallback is only for local dev and is not a secret anyone
# should rely on.
SESSION_SECRET_KEY = os.environ.get("SESSION_SECRET_KEY", "dev-only-insecure-secret-change-me")
SESSION_COOKIE_NAME = "plan_gen_session"
# deps.py가 매 요청마다 세션을 다시 써서 이 시계를 밀어주는 슬라이딩
# 방식이라, 꾸준히 쓰는 한 사실상 로그아웃되지 않는다 — 이 값은 정말
# 오래 손을 놓은 세션만 걸러내는 바깥쪽 한도.
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 90  # 90 days

# 가입 메일 인증 / 컨펌 알림 — 개인 Gmail 계정의 SMTP(앱 비밀번호)로 보낸다.
# 회사 메일(Microsoft 365)은 관리자 권한이 없어 SMTP/Graph API를 열 수 없고,
# Resend 등 외부 발송 서비스는 도메인 인증 없이는 임의 수신자에게 보낼 수
# 없어 막혔다(2026-12 확인) — 둘 다 불가능해 개인 Gmail SMTP로 대체했다.
# GMAIL_SMTP_USER/GMAIL_SMTP_APP_PASSWORD가 없으면(로컬 개발 기본값) 실제
# 발송 대신 링크를 로그로만 남긴다(다른 설정들과 같은 원칙).
GMAIL_SMTP_USER = os.environ.get("GMAIL_SMTP_USER", "")
GMAIL_SMTP_APP_PASSWORD = os.environ.get("GMAIL_SMTP_APP_PASSWORD", "")
MAIL_FROM = os.environ.get("MAIL_FROM", GMAIL_SMTP_USER)
# 메일 수신함에 보이는 보낸사람 표시 이름 — 발송 주소(MAIL_FROM) 자체는
# 그대로 유지한 채 이름만 바꾼다(Gmail SMTP는 인증 계정의 주소를 그대로
# 써야 해서, 바꿀 수 있는 건 이름뿐이다).
MAIL_FROM_NAME = os.environ.get("MAIL_FROM_NAME", "컨펌요청")

# 테스트 기간에는 실제 수신자 대신 이 주소로만 보내고, 원래 수신자가 누구였는지
# 제목/본문에 표시한다 — 여러 명에게 실제로 다 보낼 수 없을 때 한 사람이 전부
# 확인하기 위한 용도. 비워두면(기본값) 평소대로 실제 수신자에게 보낸다.
MAIL_TEST_REDIRECT_TO = os.environ.get("MAIL_TEST_REDIRECT_TO", "")

# 메일 본문의 "바로가기" 링크를 조립할 때 쓰는 프런트엔드 주소. 메일 발송은
# (digest처럼) HTTP 요청 맥락 없이 백그라운드에서도 일어나 request.base_url을
# 쓸 수 없어 별도 환경변수로 둔다.
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:8000").rstrip("/")

# 자율 가입을 허용할 메일 도메인 — 그 외 도메인은 /auth/register가 거부한다.
SIGNUP_EMAIL_DOMAIN = os.environ.get("SIGNUP_EMAIL_DOMAIN", "actoz.com")

# 도메인만으로는 부족해서(같은 회사 메일이라도 팀 외부 인원이 가입할 수
# 있었다) 실제 팀원 메일만 가입을 허용하는 화이트리스트를 추가로 둔다.
# 빈 값(기본값)이면 이 제한을 적용하지 않는다 — 로컬 개발/테스트 환경에서
# 임의 메일로 회원가입 테스트를 계속할 수 있어야 하기 때문. 운영 서버의
# .env에만 실제 팀원 목록을 넣는다.
SIGNUP_ALLOWED_EMAILS = {
    e.strip().lower() for e in os.environ.get("SIGNUP_ALLOWED_EMAILS", "").split(",") if e.strip()
}

# 업계동향/타사 이벤트/타사 사이트는 로그인 없이 공개 열람할 수 있게 열었다
# (get_current_user_optional 참고). 새로고침 등 실제 비용(LLM 호출)이 드는
# 작업은 여전히 로그인을 요구하지만 이 계정으로 제한하지는 않는다 — 팀
# 계정 전체가 함께 쓰는 기존 방식 그대로다. 이 값은 프런트엔드가 "기획서
# 생성/생성 이력/민심 체크기 메뉴를 보여줄지"를 판단하는 데만 쓰인다
# (web/frontend/src/auth/adminEmail.ts에 같은 값을 따로 둔다 — 백엔드
# 설정을 프런트가 직접 import할 수 없어서 부득이하게 두 곳에 둔다).
# 쉼표로 여러 관리자를 등록할 수 있다(예: "stkim@actoz.com,admin") — admin처럼
# 이메일 형식이 아닌 순수 아이디도 그대로 들어간다(로그인 자체가 이미
# 이메일 형식을 강제하지 않는다, routers/auth.py의 LoginRequest 참고).
ADMIN_EMAILS = {e.strip() for e in os.environ.get("ADMIN_EMAILS", "stkim@actoz.com,admin").split(",") if e.strip()}

# 자동 수집/분류 스케줄러(업계동향 매일 07시, 타사 이벤트·사이트 하루 3번)를
# 실제 운영 서버에서만 켠다 — 그동안 이 구분이 아예 없어서, 개발용으로
# 로컬에서 서버를 띄우기만 해도 운영과 똑같이 실제 사이트를 긁고 LLM을
# 호출하고 있었다(의도한 적 없는 비용·트래픽). 로컬은 기본값(미설정)이면
# 항상 꺼져 있고, 운영 서버의 .env에 APP_ENV=production을 명시적으로 넣어야
# 켜진다 — "로컬은 절대 수집 안 함"을 설정을 깜빡해도 지켜지는 쪽(안전한
# 기본값)으로, "운영은 계속 돈다"를 한 줄 추가로 지켜지는 쪽(명시적 설정)
# 으로 나눠 가져간 것이다.
APP_ENV = os.environ.get("APP_ENV", "local")


def is_auto_refresh_enabled(app_env: str) -> bool:
    return app_env == "production"


AUTO_REFRESH_ENABLED = is_auto_refresh_enabled(APP_ENV)
