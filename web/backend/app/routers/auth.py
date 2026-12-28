import secrets
from datetime import timedelta

from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..config import SIGNUP_ALLOWED_EMAILS, SIGNUP_EMAIL_DOMAIN
from ..database import get_db
from ..deps import get_current_user, require_admin
from ..mail import MailError, send_password_reset_email, send_verification_email
from ..models import AccessLog, EmailVerificationToken, PasswordResetToken, SiteVisit, User, _utcnow
from ..schemas import (
    AccessLogOut, ChangePasswordRequest, ForgotPasswordRequest, LoginRequest, MessageOut, PasswordResetOut,
    RegisterRequest, ResendVerificationRequest, ResetPasswordRequest, SiteVisitOut, UserOut,
)
from ..security import hash_password, verify_password
from ..tokens import generate_token, hash_token

router = APIRouter(prefix="/auth", tags=["auth"])

# 혼동하기 쉬운 문자(0/O, 1/l/I)는 빼서 관리자가 전화나 메신저로 불러줘도
# 헷갈리지 않게 한다.
_RANDOM_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzACDEFGHJKLMNPQRSTUVWXYZ23456789"


def _generate_random_password(length: int = 10) -> str:
    return "".join(secrets.choice(_RANDOM_PASSWORD_ALPHABET) for _ in range(length))

_ACCESS_LOG_LIMIT = 200
_VERIFY_TOKEN_TTL = timedelta(hours=24)
_RESET_TOKEN_TTL = timedelta(hours=1)
_RESEND_COOLDOWN = timedelta(seconds=60)


def _issue_verification_token(db: Session, user: User) -> str:
    token = generate_token()
    db.add(EmailVerificationToken(
        user_id=user.id, token_hash=hash_token(token), expires_at=_utcnow() + _VERIFY_TOKEN_TTL,
    ))
    db.commit()
    return token


def _verify_url(request: Request, token: str) -> str:
    return str(request.base_url) + f"auth/verify?token={token}"


def _issue_password_reset_token(db: Session, user: User) -> str:
    token = generate_token()
    db.add(PasswordResetToken(
        user_id=user.id, token_hash=hash_token(token), expires_at=_utcnow() + _RESET_TOKEN_TTL,
    ))
    db.commit()
    return token


def _reset_password_url(request: Request, token: str) -> str:
    # /auth/verify와 달리 이건 백엔드 엔드포인트가 아니라 프런트 화면이라
    # "auth/" 접두사를 붙이지 않는다 — SPA 캐치올이 index.html을 내려주고
    # 리액트 라우터가 쿼리의 token을 읽어 폼을 그린다.
    return str(request.base_url) + f"reset-password?token={token}"


@router.post("/register", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    email = body.email.lower()
    if not email.endswith(f"@{SIGNUP_EMAIL_DOMAIN}"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{SIGNUP_EMAIL_DOMAIN} 메일 주소만 가입할 수 있습니다.")
    if SIGNUP_ALLOWED_EMAILS and email not in SIGNUP_ALLOWED_EMAILS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "가입이 허용된 팀원 메일이 아닙니다.")
    if db.query(User).filter(User.email == email).first() is not None:
        # 내부 직원 전용 도구라 이메일 존재 여부를 굳이 숨기지 않는다(로그인의
        # "계정 유무를 안 밝힌다" 방침과는 다른 판단 — 가입 흐름에서는 "이미
        # 있다"를 바로 알려주는 쪽이 사용자에게 훨씬 도움이 된다).
        raise HTTPException(status.HTTP_409_CONFLICT, "이미 가입된 이메일입니다. 로그인해 주세요.")

    user = User(
        email=email, password_hash=hash_password(body.password), name=body.name, is_verified=False,
        default_job_type=body.default_job_type,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = _issue_verification_token(db, user)
    try:
        send_verification_email(email, _verify_url(request, token))
    except MailError:
        # 계정은 이미 만들어졌다 — 굳이 롤백하지 않는다(메일 서비스 장애일
        # 뿐, 가입 자체가 틀린 게 아니다). 재발송으로 복구할 수 있다고 알린다.
        return MessageOut(message="계정은 생성됐지만 인증 메일 발송에 실패했습니다. 잠시 후 재발송을 시도해 주세요.")
    return MessageOut(message=f"{email}로 인증 메일을 보냈습니다. 메일함을 확인해 주세요.")


@router.get("/verify")
def verify_email(token: str, db: Session = Depends(get_db)):
    record = db.query(EmailVerificationToken).filter(EmailVerificationToken.token_hash == hash_token(token)).first()
    if record is None:
        return RedirectResponse("/verify-result?ok=0&reason=invalid")
    if record.used_at is not None:
        return RedirectResponse("/verify-result?ok=0&reason=used")
    if record.expires_at < _utcnow():
        return RedirectResponse(f"/verify-result?ok=0&reason=expired")

    record.used_at = _utcnow()
    user = db.get(User, record.user_id)
    user.is_verified = True
    db.commit()
    return RedirectResponse("/verify-result?ok=1")


@router.post("/resend-verification", response_model=MessageOut)
def resend_verification(body: ResendVerificationRequest, request: Request, db: Session = Depends(get_db)):
    # 가입 여부를 추측하는 용도로 악용되지 않게, 실제로 뭘 했든 항상 같은
    # 응답을 돌려준다(register와 달리 이 엔드포인트는 반복 호출될 수 있어서
    # 노출 위험이 더 크다고 보고 다르게 다룬다).
    generic = MessageOut(message="입력하신 메일이 가입되어 있고 아직 인증 전이라면, 인증 메일을 다시 보냈습니다.")
    email = body.email.lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None or user.is_verified:
        return generic

    last = (
        db.query(EmailVerificationToken)
        .filter(EmailVerificationToken.user_id == user.id)
        .order_by(EmailVerificationToken.created_at.desc())
        .first()
    )
    if last is not None and _utcnow() - last.created_at < _RESEND_COOLDOWN:
        return generic  # 너무 잦은 재발송 요청은 조용히 무시

    token = _issue_verification_token(db, user)
    try:
        send_verification_email(email, _verify_url(request, token))
    except MailError:
        pass  # 발송 실패도 같은 메시지로 — 사용자는 잠시 후 다시 누르면 된다
    return generic


@router.post("/login", response_model=UserOut)
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    identifier = body.email.strip().lower()  # 이메일이든 admin 같은 순수 아이디든 소문자로 맞춰 비교
    user = db.query(User).filter(User.email == identifier).first()
    if user is None or not verify_password(body.password, user.password_hash):
        # same message for "no such account" and "wrong password" — don't
        # leak which one it was
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "이메일 또는 비밀번호가 올바르지 않습니다.")
    if not user.is_verified:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "메일 인증을 완료해야 로그인할 수 있습니다.")
    request.session["user_id"] = user.id
    db.add(AccessLog(
        user_id=user.id, email=user.email,
        ip_address=request.client.host if request.client else "unknown",
    ))
    db.commit()
    return user


@router.get("/access-logs", response_model=list[AccessLogOut])
def list_access_logs(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.scalars(
        select(AccessLog).order_by(AccessLog.occurred_at.desc()).limit(_ACCESS_LOG_LIMIT)
    ).all()


@router.get("/site-visits", response_model=list[SiteVisitOut])
def list_site_visits(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """로그인 없이 이용되는 시스템의 실제 접속 통계 — main.py의 SPA
    캐치올 라우트가 기록해둔 방문(IP·시간·경로)을 최신순으로 보여준다."""
    return db.scalars(
        select(SiteVisit).order_by(SiteVisit.occurred_at.desc()).limit(_ACCESS_LOG_LIMIT)
    ).all()


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/users", response_model=list[UserOut])
def list_users(user: User = Depends(require_admin), db: Session = Depends(get_db)):
    """회원관리 화면의 가입 회원 목록 — 이메일/이름/역할/인증여부/가입일."""
    return db.scalars(select(User).order_by(User.created_at.desc())).all()


@router.post("/users/{user_id}/reset-password", response_model=PasswordResetOut)
def reset_user_password(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """관리자가 회원의 비밀번호를 난수로 초기화한다 — 새 비밀번호는 이
    응답으로만 1회 전달되고 저장되지 않으니, 관리자가 본인에게 직접
    전달해야 한다."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "존재하지 않는 회원입니다.")
    new_password = _generate_random_password()
    target.password_hash = hash_password(new_password)
    db.commit()
    return PasswordResetOut(password=new_password)


@router.post("/forgot-password", response_model=MessageOut)
def forgot_password(body: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """resend_verification과 같은 원칙 — 계정 존재 여부를 알려주지 않게
    항상 같은 메시지를 돌려준다. admin/team처럼 실제 메일함이 없는 계정은
    메일을 못 보내니 조용히 아무것도 안 하고 넘어간다(그런 계정은
    회원관리 화면에서 관리자가 초기화해야 한다)."""
    generic = MessageOut(message="입력하신 메일로 가입된 계정이 있다면, 비밀번호 재설정 메일을 보냈습니다.")
    email = body.email.lower()
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        return generic

    last = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.user_id == user.id)
        .order_by(PasswordResetToken.created_at.desc())
        .first()
    )
    if last is not None and _utcnow() - last.created_at < _RESEND_COOLDOWN:
        return generic  # 너무 잦은 요청은 조용히 무시

    token = _issue_password_reset_token(db, user)
    try:
        send_password_reset_email(user.email, _reset_password_url(request, token))
    except MailError:
        pass  # 발송 실패도 같은 메시지로 — 사용자는 잠시 후 다시 누르면 된다
    return generic


@router.post("/reset-password", response_model=MessageOut)
def reset_password(body: ResetPasswordRequest, db: Session = Depends(get_db)):
    record = db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == hash_token(body.token)).first()
    if record is None or record.used_at is not None or record.expires_at < _utcnow():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "유효하지 않거나 만료된 링크입니다. 다시 요청해 주세요.")

    user = db.get(User, record.user_id)
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "유효하지 않거나 만료된 링크입니다. 다시 요청해 주세요.")

    record.used_at = _utcnow()
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return MessageOut(message="비밀번호가 변경됐습니다. 새 비밀번호로 로그인해 주세요.")


@router.post("/change-password", response_model=MessageOut)
def change_password(
    body: ChangePasswordRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    """마이페이지에서 본인이 직접 바꾸는 경로 — 세션만으로는 부족하고
    반드시 현재 비밀번호를 알아야 바꿀 수 있게 해서, 로그인된 채로 자리를
    비운 PC를 남이 만져도 비밀번호를 가로채지 못하게 한다."""
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "현재 비밀번호가 올바르지 않습니다.")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    return MessageOut(message="비밀번호가 변경됐습니다.")
