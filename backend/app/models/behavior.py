from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Integer, JSON, func
from sqlalchemy.dialects.postgresql import JSONB

from app.database import Base


class BehavioralProfile(Base):
    __tablename__ = "behavioral_profiles"
    __table_args__ = (
        CheckConstraint("sample_count BETWEEN 5 AND 10", name="ck_behavioral_profiles_sample_count"),
    )

    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sample_count = Column(Integer, nullable=False)
    feature_means = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    feature_stds = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class BehavioralSample(Base):
    __tablename__ = "behavioral_samples"
    __table_args__ = (
        CheckConstraint("sample_number BETWEEN 1 AND 10", name="ck_behavioral_samples_number"),
    )

    user_id = Column(
        Integer, ForeignKey("behavioral_profiles.user_id", ondelete="CASCADE"), primary_key=True,
    )
    sample_number = Column(Integer, primary_key=True)
    features = Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
