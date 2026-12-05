from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.sql import func

from app.database import Base


class UserDevice(Base):
    __tablename__ = "user_devices"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "device_id",
            name="unique_user_device",
        ),
    )

    id = Column(
        BigInteger().with_variant(Integer(), "sqlite"),
        primary_key=True,
        autoincrement=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    device_id = Column(String(255), nullable=False)

    device_name = Column(String(255), nullable=True)

    user_agent = Column(Text, nullable=True)

    last_ip_address = Column(String(45), nullable=True)

    is_trusted = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default=false(),
    )

    first_seen_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    last_seen_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    trusted_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    trust_token_digest = Column(String(64), nullable=True)
