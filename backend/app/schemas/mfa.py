from typing import Literal

from pydantic import BaseModel, Field


class SetupRequest(BaseModel):
    password: str


class OTPRequest(BaseModel):
    otp: str = Field(pattern=r"^[0-9]{6}$")


class VerifyRequest(OTPRequest):
    challenge_token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    remember_device: bool = False


class SetupResponse(BaseModel):
    setup_key: str
    qr_code: str
    expires_at: int


class MFAStatus(BaseModel):
    status: Literal["not_enrolled", "pending", "confirmed"]


class ChallengeResponse(BaseModel):
    code: Literal["mfa_required"] = "mfa_required"
    requires_mfa: Literal[True] = True
    challenge_token: str
    expires_at: int
    can_remember_device: bool
