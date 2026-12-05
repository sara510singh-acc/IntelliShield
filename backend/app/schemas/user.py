from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.behavior import BehavioralAssessment, KeystrokeFeatures
from app.security import BCRYPT_MAX_PASSWORD_BYTES


class UserCreate(BaseModel):
    full_name: str
    email: EmailStr
    password: str = Field(min_length=8, max_length=BCRYPT_MAX_PASSWORD_BYTES)

    @field_validator("password")
    @classmethod
    def validate_password_size(cls, password: str) -> str:
        try:
            size = len(password.encode("utf-8"))
        except UnicodeEncodeError:
            raise ValueError("Password must contain valid Unicode") from None
        if size > BCRYPT_MAX_PASSWORD_BYTES:
            raise ValueError("Password must be at most 72 UTF-8 bytes")
        return password


class UserRegister(UserCreate):
    pass


class UserLogin(BaseModel):
    email: EmailStr
    password: str
    device_id: str | None = None
    user_agent: str | None = None
    ip_address: str | None = None
    keystroke_features: KeystrokeFeatures | None = None
    remember_device_token: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{43}$")


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: EmailStr


class LoginResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    access_token: str
    token_type: str = "bearer"
    risk_score: int
    risk_level: str
    requires_mfa: bool
    user: UserResponse
    behavior: BehavioralAssessment
    mfa_verified: bool = False
    remember_device_token: str | None = None
