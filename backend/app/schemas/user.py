import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, field_validator
from app.models.user import UserRole


class UserCreate(BaseModel):
    """Public sign-up. Deliberately has no `role`: it always creates an interviewer."""
    email: EmailStr
    full_name: str
    password: str
    company: str | None = None

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class CandidateCreate(BaseModel):
    """Simplified registration for candidates (created by interviewer or via invite)."""
    email: EmailStr
    full_name: str
    password: str


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class CandidateLogin(BaseModel):
    """Candidates log in with email + session access token (no password)."""
    email: EmailStr
    access_token: str   # the session invite token


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole
    user_id: str
    full_name: str


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    company: str | None
    is_active: bool
    created_at: datetime
    oauth_provider: str | None = None
    profile_picture: str | None = None
    has_password: bool = True

    model_config = {"from_attributes": True}


class ProfileUpdate(BaseModel):
    full_name: str | None = None
    company: str | None = None

    @field_validator("full_name")
    @classmethod
    def not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("Name can't be empty")
        return v.strip() if v else v


class PasswordChange(BaseModel):
    current_password: str | None = None   # not required for OAuth-only accounts setting a first password
    new_password: str

    @field_validator("new_password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v
