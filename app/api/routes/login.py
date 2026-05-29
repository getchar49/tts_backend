from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.security import OAuth2PasswordRequestForm

from app import crud
from app.api.deps import CurrentUser, get_current_active_superuser
from app.core import security
from app.core.config import settings
from app.core.security import get_password_hash
from app.models import Message, NewPassword, Token, UserLogin, UserPublic, PendingUserPublic
from app.utils import (
    generate_password_reset_token,
    generate_reset_password_email,
    send_email,
    verify_password_reset_token,
)

router = APIRouter(tags=["login"])


@router.post("/login")
async def login(login_data: UserLogin) -> Token:
    """
    Simple login with username and password
    
    Returns an access token that should be used in the Authorization header:
    Authorization: Bearer <your_token_here>
    
    For Swagger UI: Click 'Authorize' and paste the access_token (without 'Bearer' prefix)
    """
    user = await crud.authenticate(
        email=login_data.username, password=login_data.password
    )
    if not user:
        # Check if there's a pending user with this email/username
        pending_user = await crud.get_pending_user_by_email(email=login_data.username)
        if pending_user:
            # Verify password for pending user
            from app.core.security import verify_password
            if verify_password(login_data.password, pending_user.hashed_password):
                raise HTTPException(
                    status_code=403,
                    detail="Account pending email verification. Please check your email for the verification code and complete the signup process."
                )
        
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return Token(
        access_token=security.create_access_token(
            str(user.id), expires_delta=access_token_expires
        )
    )


@router.post("/login/access-token")
async def login_access_token(
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()]
) -> Token:
    """
    OAuth2 compatible token login (legacy compatibility)
    
    Use /login endpoint instead for simpler JSON-based authentication
    """
    user = await crud.authenticate(
        email=form_data.username, password=form_data.password
    )
    if not user:
        # Check if there's a pending user with this email/username
        pending_user = await crud.get_pending_user_by_email(email=form_data.username)
        if pending_user:
            # Verify password for pending user
            from app.core.security import verify_password
            if verify_password(form_data.password, pending_user.hashed_password):
                raise HTTPException(
                    status_code=403,
                    detail="Account pending email verification. Please check your email for the verification code and complete the signup process."
                )
        
        raise HTTPException(status_code=400, detail="Incorrect username or password")
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return Token(
        access_token=security.create_access_token(
            str(user.id), expires_delta=access_token_expires
        )
    )


@router.get("/test-token", response_model=UserPublic)
def test_token(current_user: CurrentUser) -> Any:
    """
    Test your access token
    
    Steps to test:
    1. Use /login to get an access token
    2. Click 'Authorize' button above
    3. Paste the access_token value (without 'Bearer' prefix)
    4. Try this endpoint
    """
    return UserPublic(
        id=str(current_user.id),
        email=current_user.email,
        username=current_user.username,
        is_active=current_user.is_active,
        is_superuser=current_user.is_superuser,
        full_name=current_user.full_name
    )


@router.post("/password-recovery/{email}")
async def recover_password(email: str) -> Message:
    """
    Password Recovery
    """
    user = await crud.get_user_by_email(email=email)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="The user with this email does not exist in the system.",
        )
    password_reset_token = generate_password_reset_token(email=email)
    email_data = generate_reset_password_email(
        email_to=user.email, email=email, token=password_reset_token
    )
    send_email(
        email_to=user.email,
        subject=email_data.subject,
        html_content=email_data.html_content,
    )
    return Message(message="Password recovery email sent")


@router.post("/reset-password/")
async def reset_password(body: NewPassword) -> Message:
    """
    Reset password
    """
    email = verify_password_reset_token(token=body.token)
    if not email:
        raise HTTPException(status_code=400, detail="Invalid token")
    user = await crud.get_user_by_email(email=email)
    if not user:
        raise HTTPException(
            status_code=404,
            detail="The user with this email does not exist in the system.",
        )
    elif not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    hashed_password = get_password_hash(password=body.new_password)
    user.hashed_password = hashed_password
    await user.save()
    return Message(message="Password updated successfully")


@router.post(
    "/password-recovery-html-content/{email}",
    dependencies=[Depends(get_current_active_superuser)],
    response_class=HTMLResponse,
)
async def recover_password_html_content(email: str) -> Any:
    """
    HTML Content for Password Recovery
    """
    user = await crud.get_user_by_email(email=email)

    if not user:
        raise HTTPException(
            status_code=404,
            detail="The user with this username does not exist in the system.",
        )
    password_reset_token = generate_password_reset_token(email=email)
    email_data = generate_reset_password_email(
        email_to=user.email, email=email, token=password_reset_token
    )

    return HTMLResponse(
        content=email_data.html_content, headers={"subject:": email_data.subject}
    )
