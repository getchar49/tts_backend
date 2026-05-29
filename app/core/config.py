import secrets
import warnings
from typing import Annotated, Any, Literal, Optional

from pydantic import (
    AnyUrl,
    BeforeValidator,
    EmailStr,
    HttpUrl,
    computed_field,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing_extensions import Self


def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",")]
    elif isinstance(v, list | str):
        return v
    raise ValueError(v)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use .env file in project root
        env_file=".env",
        env_ignore_empty=True,
        extra="ignore",
    )
    API_V1_STR: str = "/api/v1"
    SECRET_KEY: str = secrets.token_urlsafe(32)
    # 60 minutes * 24 hours * 8 days = 8 days
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    FRONTEND_HOST: str = "http://localhost:5173"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"

    BACKEND_CORS_ORIGINS: Annotated[
        list[AnyUrl] | str, BeforeValidator(parse_cors)
    ] = []

    @computed_field  # type: ignore[prop-decorator]
    @property
    def all_cors_origins(self) -> list[str]:
        cors_origins = []
        if isinstance(self.BACKEND_CORS_ORIGINS, list):
            cors_origins = [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS]
        elif isinstance(self.BACKEND_CORS_ORIGINS, str):
            cors_origins = [self.BACKEND_CORS_ORIGINS.rstrip("/")]
        
        return cors_origins + [self.FRONTEND_HOST]

    PROJECT_NAME: str
    SENTRY_DSN: HttpUrl | None = None
    
    # MongoDB configuration
    MONGODB_URL: str = "mongodb://localhost:27017"
    MONGODB_DB_NAME: str = "tts"

    # TTS Service Configuration
    TTS_SERVICE_URL: str
    TTS_SERVICE_TIMEOUT: int
    TTS_DOWNLOAD_TIMEOUT: int

    SMTP_TLS: bool = True
    SMTP_SSL: bool = False
    SMTP_PORT: int = 587
    SMTP_HOST: str | None = None
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAILS_FROM_EMAIL: EmailStr | None = None
    EMAILS_FROM_NAME: str | None = None
    
    # Legacy SMTP settings for compatibility
    SENDER_EMAIL: str | None = None
    SENDER_PASSWORD: str | None = None

    @model_validator(mode="after")
    def _set_default_emails_from(self) -> Self:
        if not self.EMAILS_FROM_NAME:
            self.EMAILS_FROM_NAME = self.PROJECT_NAME
        
        # Handle legacy SMTP settings for compatibility
        if self.SENDER_EMAIL and not self.EMAILS_FROM_EMAIL:
            self.EMAILS_FROM_EMAIL = self.SENDER_EMAIL
        if self.SENDER_EMAIL and not self.SMTP_USER:
            self.SMTP_USER = self.SENDER_EMAIL
        if self.SENDER_PASSWORD and not self.SMTP_PASSWORD:
            self.SMTP_PASSWORD = self.SENDER_PASSWORD
            
        return self

    EMAIL_RESET_TOKEN_EXPIRE_HOURS: int = 48

    @computed_field  # type: ignore[prop-decorator]
    @property
    def emails_enabled(self) -> bool:
        return bool(self.SMTP_HOST and self.EMAILS_FROM_EMAIL)

    # OTP and Email Verification Settings
    OTP_ENABLED: bool = True  # Enable/disable OTP system
    OTP_EXPIRE_MINUTES: int = 10  # OTP expiration time in minutes
    OTP_LENGTH: int = 6  # Length of OTP code
    PENDING_USER_EXPIRE_DAYS: int = 7  # Days before pending users are deleted
    TTS_MAXIMUM_CHARACTER: int = 10000
    
    # Environment-based email sending  
    SEND_EMAILS_IN_DEVELOPMENT: bool = False  # If False in dev, return OTP in API response
    TEST: Optional[str] = None  # For compatibility with their TEST environment variable
    
    @computed_field  # type: ignore[prop-decorator]
    @property
    def should_send_emails(self) -> bool:
        """Determine if emails should actually be sent based on environment and settings"""
        return self.emails_enabled and (
            self.ENVIRONMENT != "local" or self.SEND_EMAILS_IN_DEVELOPMENT
        )

    EMAIL_TEST_USER: EmailStr = "test@example.com"
    FIRST_SUPERUSER: EmailStr
    FIRST_SUPERUSER_PASSWORD: str

    def _check_default_secret(self, var_name: str, value: str | None) -> None:
        if value == "changethis":
            message = (
                f'The value of {var_name} is "changethis", '
                "for security, please change it, at least for deployments."
            )
            if self.ENVIRONMENT == "local":
                warnings.warn(message, stacklevel=1)
            else:
                raise ValueError(message)

    @model_validator(mode="after")
    def _enforce_non_default_secrets(self) -> Self:
        self._check_default_secret("SECRET_KEY", self.SECRET_KEY)
        self._check_default_secret(
            "FIRST_SUPERUSER_PASSWORD", self.FIRST_SUPERUSER_PASSWORD
        )

        return self


settings = Settings()  # type: ignore
