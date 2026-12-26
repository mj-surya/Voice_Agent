from datetime import datetime
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator

from .common import normalize_phone

INDUSTRIES = ["Healthcare", "Real estate", "Education", "E-commerce & retail", "Financial services", "Hospitality & food",
              "Automotive", "Travel", "Professional services", "Logistics", "Technology", "Other"]
_TZ = available_timezones()


class WorkspaceProfile(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    industry: str | None = None
    business_email: EmailStr | None = None
    contact_number: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    timezone: str | None = None
    website: HttpUrl | None = None
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("industry")
    @classmethod
    def _industry(cls, v):
        if v is not None and v not in INDUSTRIES:
            raise ValueError("Choose an industry from the list.")
        return v

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v):
        if v is not None and v not in _TZ:
            raise ValueError("Choose a valid time zone.")
        return v

    @field_validator("contact_number")
    @classmethod
    def _phone(cls, v):
        return normalize_phone(v) if v else v

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        return v.upper() if v else v


class WorkspaceCreate(WorkspaceProfile):
    name: str = Field(min_length=2, max_length=160)


class InviteIn(BaseModel):
    email: EmailStr
    role: str


class RoleChange(BaseModel):
    role: str


class OnboardingUpdate(BaseModel):
    complete_step: str | None = None
    dismissed: bool | None = None


class SelectPlanIn(BaseModel):
    plan_code: str
    billing_cycle: str = Field(pattern="^(monthly|yearly)$")


class InvitationOut(BaseModel):
    id: str
    email: str
    role: str
    created_at: datetime
    expires_at: datetime
