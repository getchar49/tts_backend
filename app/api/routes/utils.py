from typing import Any

from fastapi import APIRouter, Depends
from pydantic.networks import EmailStr

from app.api.deps import get_current_active_superuser
from app.core.config import settings
from app.models import Message
from app.utils import generate_test_email, send_email

router = APIRouter(prefix="/utils", tags=["utils"])


@router.post(
    "/test-email/",
    dependencies=[Depends(get_current_active_superuser)],
    status_code=201,
)
def test_email(email_to: EmailStr) -> Message:
    """
    Test emails.
    """
    email_data = generate_test_email(email_to=email_to)
    send_email(
        email_to=email_to,
        subject=email_data.subject,
        html_content=email_data.html_content,
    )
    return Message(message="Test email sent")


@router.get("/health-check/")
async def health_check() -> bool:
    return True


@router.get("/debug/settings")
async def debug_settings() -> Any:
    """
    Debug endpoint to show current environment settings.
    Only available in local environment for security.
    """
    if settings.ENVIRONMENT != "local":
        return {"error": "Debug endpoint only available in local environment"}
    
    return {
        "ENVIRONMENT": settings.ENVIRONMENT,
        "SEND_EMAILS_IN_DEVELOPMENT": settings.SEND_EMAILS_IN_DEVELOPMENT,
        "emails_enabled": settings.emails_enabled,
        "should_send_emails": settings.should_send_emails,
        "OTP_ENABLED": settings.OTP_ENABLED,
        "OTP_EXPIRE_MINUTES": settings.OTP_EXPIRE_MINUTES,
        "PROJECT_NAME": settings.PROJECT_NAME,
        "SMTP_HOST": settings.SMTP_HOST if settings.SMTP_HOST else "Not set",
        "EMAILS_FROM_EMAIL": str(settings.EMAILS_FROM_EMAIL) if settings.EMAILS_FROM_EMAIL else "Not set",
        "env_file_location": ".env",
        "note": "If ENVIRONMENT is not 'local', check your .env file and restart the application"
    }
