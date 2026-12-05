from sqlalchemy import (
    BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer,
    JSON, String, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB

from app.database import Base


class AuthEvent(Base):
    __tablename__ = "auth_events"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('success', 'failed', 'blocked', 'mfa_required')",
            name="ck_auth_events_outcome",
        ),
        CheckConstraint(
            "risk_score BETWEEN 0 AND 100", name="ck_auth_events_risk_score",
        ),
        CheckConstraint(
            "risk_level IN ('low', 'medium', 'high')", name="ck_auth_events_risk_level",
        ),
        Index(
            "ix_auth_events_recent_failures", "user_id", "created_at",
            postgresql_where=text("outcome = 'failed'"),
            sqlite_where=text("outcome = 'failed'"),
        ),
    )

    id = Column(BigInteger().with_variant(Integer(), "sqlite"), primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    outcome = Column(String(16), nullable=False)
    context = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    risk_score = Column(Integer)
    risk_level = Column(String(8))
    reason_codes = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
