from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from cryptography.fernet import Fernet


class Settings(BaseSettings):
    database_url: str
    secret_key: SecretStr = Field(min_length=32)
    mfa_encryption_key: SecretStr
    risk_statistical_max_points: int = Field(default=25, ge=0, le=100)
    risk_behavioral_ml_points: int = Field(default=15, ge=0, le=100)
    risk_contextual_ml_points: int = Field(default=10, ge=0, le=100)

    @field_validator("mfa_encryption_key")
    @classmethod
    def validate_mfa_encryption_key(cls, value: SecretStr) -> SecretStr:
        try:
            Fernet(value.get_secret_value())
        except (ValueError, TypeError):
            raise ValueError("MFA encryption key must be a valid Fernet key") from None
        return value

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("JWT signing key must not be blank")
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )


settings = Settings()
