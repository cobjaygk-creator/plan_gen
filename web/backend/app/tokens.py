"""가입 메일 인증 토큰 생성/해시 — 비밀번호(security.py, bcrypt)와는 다른
성격이라 분리한다. 이 토큰은 사람이 외우는 비밀번호가 아니라 32바이트
무작위 값이라 이미 엔트로피가 충분해서, 느린 비밀번호용 해시(bcrypt)가
주는 "무차별 대입 지연" 이점이 필요 없다 — 빠른 sha256 해시로 DB 유출 시
원문 토큰만 못 꺼내게 막는 정도면 된다."""
import hashlib
import secrets


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
