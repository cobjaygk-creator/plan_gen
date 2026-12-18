"""Admin-only account creation — 자율 가입(routers/auth.py의 /auth/register)이
생긴 뒤에도, 메일 인증 절차 없이 바로 쓸 수 있는 계정이 필요할 때(최초
관리자 등) 쓰는 스크립트. is_verified=True로 만들어 메일 인증 단계를
건너뛴다 — 안 그러면 로그인 자체가 막힌다(routers/auth.py의 login 참고).

Usage:
    .venv\\Scripts\\python.exe web/backend/create_user.py <email> <password> <name> [--role member|reviewer] [--job-type planner|designer]

컨펌 시스템의 팀장/마스터 계정은 --role reviewer로 만든다(기본값은 member).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.database import Base, SessionLocal, engine
from app.models import User
from app.security import hash_password


def create_user(email: str, password: str, name: str, role: str = "member", job_type: str = "planner") -> None:
    email = email.strip().lower()  # login()의 소문자 비교와 맞춘다 — "Admin"으로 만들고 "admin"으로 못 들어오는 일이 없게
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == email).first():
            print(f"이미 존재하는 계정입니다: {email}")
            sys.exit(1)
        user = User(
            email=email, password_hash=hash_password(password), name=name, is_verified=True,
            role=role, default_job_type=job_type,
        )
        db.add(user)
        db.commit()
        print(f"계정 생성 완료: {email} ({name}, role={role}, job_type={job_type})")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("email")
    parser.add_argument("password")
    parser.add_argument("name")
    parser.add_argument("--role", choices=["member", "reviewer"], default="member")
    parser.add_argument("--job-type", choices=["planner", "designer"], default="planner")
    args = parser.parse_args()
    create_user(args.email, args.password, args.name, role=args.role, job_type=args.job_type)
