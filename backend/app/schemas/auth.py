from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import password_problem

from .common import ORM


def _pw(v: str) -> str:
    if problem := password_problem(v):
        raise ValueError(problem)
    return v


class RegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str
    business_name: str = Field(min_length=2, max_length=160)

    _v = field_validator("password")(_pw)

    @field_validator("full_name", "business_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Please enter at least 2 characters.")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class EmailIn(BaseModel):
    email: EmailStr


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ResetPasswordIn(TokenIn):
    password: str
    _v = field_validator("password")(_pw)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str
    _v = field_validator("new_password")(_pw)


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=160)
    phone: str | None = Field(default=None, max_length=32)


class UserOut(ORM):
    id: str
    email: str
    full_name: str
    phone: str | None
    is_super_admin: bool
    email_verified: bool
    created_at: datetime
    deletion_requested_at: datetime | None


class SessionOut(ORM):
    id: str
    created_at: datetime
    user_agent: str | None
    ip_address: str | None
    current: bool = False


class BootstrapAdminIn(BaseModel):
    token: str
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str
    _v = field_validator("password")(_pw)
