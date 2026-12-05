from datetime import datetime, timedelta, timezone

import jwt
import bcrypt

from app.config import settings

BCRYPT_MAX_PASSWORD_BYTES = 72


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, hashed_password: str) -> bool:
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(encoded) <= BCRYPT_MAX_PASSWORD_BYTES and bcrypt.checkpw(
        encoded, hashed_password.encode("utf-8"),
    )


def create_access_token(
    user_id: int,
    email: str,
    risk_score: int,
    risk_level: str,
) -> str:
    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "email": email,
        "risk_score": risk_score,
        "risk_level": risk_level,
        "iat": now,
        "exp": now + timedelta(minutes=30),
    }

    return jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm="HS256",
    )

def verify_access_token(token: str) -> dict:
    return jwt.decode(
        token,
        settings.secret_key.get_secret_value(),
        algorithms=["HS256"],
    )
