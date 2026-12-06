from sqlalchemy import BigInteger, CheckConstraint, Column, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.dialects.postgresql import JSONB

from app.database import Base


class MFAEnrollment(Base):
    __tablename__ = "mfa_enrollments"

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    secret_ciphertext = Column(Text, nullable=False)
    expires_at = Column(BigInteger, nullable=False)
    confirmed_at = Column(BigInteger)
    last_used_step = Column(BigInteger)
    failed_attempts = Column(Integer, nullable=False, default=0, server_default="0")
    failures_until = Column(BigInteger, nullable=False, default=0, server_default="0")


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"
    __table_args__ = (
        CheckConstraint("attempts BETWEEN 0 AND 5", name="ck_auth_challenges_attempts"),
        CheckConstraint("risk_score BETWEEN 50 AND 74", name="ck_auth_challenges_risk_score"),
    )

    token_digest = Column(String(64), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    expires_at = Column(BigInteger, nullable=False, index=True)
    consumed_at = Column(BigInteger)
    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    device_id = Column(String(255))
    user_agent = Column(Text)
    ip_address = Column(String(45))
    risk_score = Column(Integer, nullable=False)
    context = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
