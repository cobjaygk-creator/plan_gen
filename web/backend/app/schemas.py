from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    # 일반 가입자는 실제 이메일이지만, 관리자 계정은 메일 인증 절차 없이
    # create_user.py로 "admin"처럼 순수 아이디로 만들 수 있다 — 그래서
    # 가입(RegisterRequest)과 달리 여기는 이메일 형식을 강제하지 않는다.
    email: str = Field(min_length=1)
    password: str = Field(min_length=1)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, description="최소 8자")
    name: str = Field(min_length=1, max_length=100)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class MessageOut(BaseModel):
    message: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    created_at: datetime


class AccessLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    ip_address: str
    occurred_at: datetime


class SiteVisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ip_address: str
    path: str
    occurred_at: datetime


class GenerationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    month: str
    source_filename: str
    status: str
    current_step: int
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
