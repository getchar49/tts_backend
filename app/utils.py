import logging
import secrets
import hashlib
import smtplib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path
from typing import Any, Optional

import emails  # type: ignore
import jwt
from jinja2 import Template
from jwt.exceptions import InvalidTokenError

from app.core import security
from app.core.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class EmailData:
    html_content: str
    subject: str


def render_email_template(*, template_name: str, context: dict[str, Any]) -> str:
    template_str = (
        Path(__file__).parent / "email-templates" / "build" / template_name
    ).read_text()
    html_content = Template(template_str).render(context)
    return html_content


def send_email(
    *,
    email_to: str,
    subject: str = "",
    html_content: str = "",
) -> None:
    assert settings.emails_enabled, "no provided configuration for email variables"
    
    try:
        # Use the emails library approach (preferred)
        message = emails.Message(
            subject=subject,
            html=html_content,
            mail_from=(settings.EMAILS_FROM_NAME, settings.EMAILS_FROM_EMAIL),
        )
        smtp_options = {"host": settings.SMTP_HOST, "port": settings.SMTP_PORT}
        if settings.SMTP_TLS:
            smtp_options["tls"] = True
        elif settings.SMTP_SSL:
            smtp_options["ssl"] = True
        if settings.SMTP_USER:
            smtp_options["user"] = settings.SMTP_USER
        if settings.SMTP_PASSWORD:
            smtp_options["password"] = settings.SMTP_PASSWORD
        response = message.send(to=email_to, smtp=smtp_options)
        logger.info(f"send email result: {response}")
        
    except Exception as e:
        logger.warning(f"Failed to send email using emails library: {e}")
        # Fallback to direct SMTP approach for custom servers
        send_email_smtp_fallback(
            email_to=email_to,
            subject=subject,
            html_content=html_content
        )


def send_email_smtp_fallback(
    *,
    email_to: str,
    subject: str = "",
    html_content: str = "",
) -> None:
    """Fallback SMTP email sending using smtplib directly (compatible with custom SMTP servers)"""
    try:
        # Create message
        message = MIMEMultipart()
        message["From"] = settings.EMAILS_FROM_EMAIL
        message["To"] = email_to
        message["Subject"] = subject
        message.attach(MIMEText(html_content, "html"))

        # Connect to SMTP server
        smtp_server = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT)
        
        # Start TLS if enabled
        if settings.SMTP_TLS:
            smtp_server.starttls()
        
        # Login if credentials provided
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            smtp_server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        
        # Send email
        smtp_server.sendmail(settings.EMAILS_FROM_EMAIL, email_to, message.as_string())
        smtp_server.quit()
        
        logger.info(f"Email sent successfully to {email_to} using SMTP fallback")
        
    except Exception as e:
        logger.error(f"Failed to send email using SMTP fallback: {e}")
        raise Exception(f"Email sending failed: {str(e)}")


def generate_test_email(email_to: str) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = f"{project_name} - Test email"
    html_content = render_email_template(
        template_name="test_email.html",
        context={"project_name": settings.PROJECT_NAME, "email": email_to},
    )
    return EmailData(html_content=html_content, subject=subject)


def generate_reset_password_email(email_to: str, email: str, token: str) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = f"{project_name} - Password recovery for user {email}"
    link = f"{settings.FRONTEND_HOST}/reset-password?token={token}"
    html_content = render_email_template(
        template_name="reset_password.html",
        context={
            "project_name": settings.PROJECT_NAME,
            "username": email,
            "email": email_to,
            "valid_hours": settings.EMAIL_RESET_TOKEN_EXPIRE_HOURS,
            "link": link,
        },
    )
    return EmailData(html_content=html_content, subject=subject)


def generate_new_account_email(
    email_to: str, username: str, password: str
) -> EmailData:
    project_name = settings.PROJECT_NAME
    subject = f"{project_name} - New account for user {username}"
    html_content = render_email_template(
        template_name="new_account.html",
        context={
            "project_name": settings.PROJECT_NAME,
            "username": username,
            "password": password,
            "email": email_to,
            "link": settings.FRONTEND_HOST,
        },
    )
    return EmailData(html_content=html_content, subject=subject)


def generate_password_reset_token(email: str) -> str:
    delta = timedelta(hours=settings.EMAIL_RESET_TOKEN_EXPIRE_HOURS)
    now = datetime.now(timezone.utc)
    expires = now + delta
    exp = expires.timestamp()
    encoded_jwt = jwt.encode(
        {"exp": exp, "nbf": now, "sub": email},
        settings.SECRET_KEY,
        algorithm=security.ALGORITHM,
    )
    return encoded_jwt


def verify_password_reset_token(token: str) -> str | None:
    try:
        decoded_token = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[security.ALGORITHM]
        )
        return str(decoded_token["sub"])
    except InvalidTokenError:
        return None


# OTP Utility Functions
def generate_otp(length: int = None) -> str:
    """Generate a random OTP code"""
    if length is None:
        length = settings.OTP_LENGTH
    
    # Generate random digits
    otp = ''.join(secrets.choice('0123456789') for _ in range(length))
    return otp


def hash_otp(otp: str) -> str:
    """Hash OTP for secure storage"""
    return hashlib.sha256(f"{otp}{settings.SECRET_KEY}".encode()).hexdigest()


def verify_otp(provided_otp: str, stored_hash: str) -> bool:
    """Verify OTP against stored hash"""
    provided_hash = hash_otp(provided_otp)
    return provided_hash == stored_hash


def get_otp_expiry() -> datetime:
    """Get OTP expiration datetime"""
    return datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRE_MINUTES)


def is_otp_expired(expires_at: datetime) -> bool:
    """Check if OTP has expired"""
    current_time = datetime.now(timezone.utc)
    
    # If expires_at is naive (no timezone), assume it's UTC
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    
    return current_time > expires_at


def generate_otp_email(email_to: str, otp_code: str, username: Optional[str] = None) -> EmailData:
    """Generate OTP verification email"""
    project_name = settings.PROJECT_NAME
    display_name = username or email_to
    subject = f"{project_name} - Email Verification Code"
    
    html_content = render_email_template(
        template_name="otp_verification.html",
        context={
            "project_name": settings.PROJECT_NAME,
            "username": display_name,
            "otp_code": otp_code,
            "email": email_to,
            "expire_minutes": settings.OTP_EXPIRE_MINUTES,
            "link": settings.FRONTEND_HOST,
        },
    )
    return EmailData(html_content=html_content, subject=subject)
