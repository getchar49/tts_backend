from typing import Any
from beanie import PydanticObjectId

from fastapi import APIRouter, Depends, HTTPException

from app import crud
from app.api.deps import (
    CurrentUser,
    get_current_active_superuser,
)
from app.core.config import settings
from app.core.security import get_password_hash, verify_password
from app.models import (
    Message,
    UpdatePassword,
    User,
    UserCreate,
    UserPublic,
    UserRegister,
    UsersPublic,
    UserUpdate,
    UserUpdateMe,
    PendingUser,
    SendOTPRequest,
    VerifyOTPRequest,
    OTPResponse,
    PendingUserPublic,
)
from app.utils import generate_new_account_email, send_email, generate_otp_email

router = APIRouter(prefix="/users", tags=["users"])


@router.get(
    "/",
    dependencies=[Depends(get_current_active_superuser)],
    response_model=UsersPublic,
)
async def read_users(skip: int = 0, limit: int = 100) -> Any:
    """
    Retrieve users.
    """
    count = await crud.get_users_count()
    users = await crud.get_users(skip=skip, limit=limit)
    
    # Convert to UserPublic format
    users_public = [
        UserPublic(
            id=str(user.id),
            email=user.email,
            username=user.username,
            is_active=user.is_active,
            is_superuser=user.is_superuser,
            full_name=user.full_name
        ) for user in users
    ]

    return UsersPublic(data=users_public, count=count)


@router.post(
    "/", dependencies=[Depends(get_current_active_superuser)], response_model=UserPublic
)
async def create_user(*, user_in: UserCreate) -> Any:
    """
    Create new user.
    """
    # Check if email already exists
    if await crud.check_email_exists(email=user_in.email):
        raise HTTPException(
            status_code=409,
            detail="The user with this email already exists in the system",
        )
    
    # Check if username already exists (only if username is provided)
    if user_in.username and await crud.check_username_exists(username=user_in.username):
        raise HTTPException(
            status_code=409,
            detail="The user with this username already exists in the system",
        )

    user = await crud.create_user(user_create=user_in)
    if settings.emails_enabled and user_in.email:
        # Use email as username if username is not provided for email purposes
        display_username = user_in.username or user_in.email
        email_data = generate_new_account_email(
            email_to=user_in.email, username=display_username, password=user_in.password
        )
        send_email(
            email_to=user_in.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
    
    return UserPublic(
        id=str(user.id),
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        full_name=user.full_name
    )


@router.patch("/me", response_model=UserPublic)
async def update_user_me(
    *, user_in: UserUpdateMe, current_user: CurrentUser
) -> Any:
    """
    Update own user.
    """
    if user_in.username:
        if await crud.check_username_exists(username=user_in.username, exclude_user_id=current_user.id):
            raise HTTPException(
                status_code=409, detail="User with this username already exists"
            )
    
    # Update user fields
    user_data = user_in.model_dump(exclude_unset=True)
    for field, value in user_data.items():
        setattr(current_user, field, value)
    
    await current_user.save()
    
    return UserPublic(
        id=str(current_user.id),
        email=current_user.email,
        username=current_user.username,
        is_active=current_user.is_active,
        is_superuser=current_user.is_superuser,
        full_name=current_user.full_name
    )


@router.patch("/me/password", response_model=Message)
async def update_password_me(
    *, body: UpdatePassword, current_user: CurrentUser
) -> Any:
    """
    Update own password.
    """
    if not verify_password(body.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect password")
    if body.current_password == body.new_password:
        raise HTTPException(
            status_code=400, detail="New password cannot be the same as the current one"
        )
    hashed_password = get_password_hash(body.new_password)
    current_user.hashed_password = hashed_password
    await current_user.save()
    return Message(message="Password updated successfully")


@router.get("/me", response_model=UserPublic)
def read_user_me(current_user: CurrentUser) -> Any:
    """
    Get current user.
    """
    return UserPublic(
        id=str(current_user.id),
        email=current_user.email,
        username=current_user.username,
        is_active=current_user.is_active,
        is_superuser=current_user.is_superuser,
        full_name=current_user.full_name
    )


@router.delete("/me", response_model=Message)
async def delete_user_me(current_user: CurrentUser) -> Any:
    """
    Delete own user.
    """
    if current_user.is_superuser:
        raise HTTPException(
            status_code=403, detail="Super users are not allowed to delete themselves"
        )
    await current_user.delete()
    return Message(message="User deleted successfully")


@router.post("/signup", response_model=OTPResponse)
async def register_user(user_in: UserRegister) -> Any:
    """
    Create new pending user and send OTP for email verification.
    """
    # Check if email already exists in active users
    if await crud.check_email_exists(email=user_in.email):
        raise HTTPException(
            status_code=409,
            detail="The user with this email already exists in the system",
        )
    
    # Check if username already exists in active users (only if username is provided)
    if user_in.username and await crud.check_username_exists(username=user_in.username):
        raise HTTPException(
            status_code=409,
            detail="The user with this username already exists in the system",
        )
    
    # Check if username already exists in pending users (only if username is provided)
    if user_in.username and await crud.check_pending_username_exists(username=user_in.username):
        raise HTTPException(
            status_code=409,
            detail="The user with this username already has a pending account. Please verify that account or use a different username.",
        )
    
    # Check if there's already a pending user with this email
    existing_pending = await crud.get_pending_user_by_email(email=user_in.email)
    if existing_pending:
        # Don't allow overwriting existing pending registration
        raise HTTPException(
            status_code=409,
            detail="A pending account with this email already exists. Please verify your email with the OTP sent earlier, or use the resend-otp endpoint to get a new verification code.",
        )
    
    # Create pending user with OTP
    pending_user, otp_code = await crud.create_pending_user(
        email=user_in.email,
        username=user_in.username,
        password=user_in.password,
        full_name=user_in.full_name
    )
    
    # Send OTP email or provide appropriate message based on environment
    if settings.should_send_emails:
        # Send OTP via email (production)
        email_data = generate_otp_email(
            email_to=user_in.email,
            otp_code=otp_code,
            username=user_in.username or user_in.email
        )
        send_email(
            email_to=user_in.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
        return OTPResponse(
            message="Account created! Please check your email for the verification code.",
            expires_in_minutes=settings.OTP_EXPIRE_MINUTES
        )
    else:
        # Development mode - OTP available via separate endpoint
        return OTPResponse(
            message="Account created! Use GET /api/v1/users/dev/otp/{email} to retrieve the verification code for testing.",
            expires_in_minutes=settings.OTP_EXPIRE_MINUTES
        )


@router.post("/verify-otp", response_model=UserPublic)
async def verify_otp(verify_request: VerifyOTPRequest) -> Any:
    """
    Verify OTP and activate pending user account.
    """
    # Get pending user
    pending_user = await crud.get_pending_user_by_email(email=verify_request.email)
    if not pending_user:
        raise HTTPException(
            status_code=404,
            detail="No pending account found for this email address",
        )
    
    # Verify OTP
    is_valid = await crud.verify_pending_user_otp(
        pending_user=pending_user,
        provided_otp=verify_request.otp_code
    )
    
    if not is_valid:
        # Check why verification failed
        from app.utils import is_otp_expired
        
        if is_otp_expired(pending_user.otp_expires_at):
            raise HTTPException(
                status_code=400,
                detail="OTP has expired. Please request a new verification code.",
            )
        elif pending_user.attempts >= pending_user.max_attempts:
            raise HTTPException(
                status_code=400,
                detail="Too many failed attempts. Please request a new verification code.",
            )
        else:
            remaining_attempts = pending_user.max_attempts - pending_user.attempts
            raise HTTPException(
                status_code=400,
                detail=f"Invalid OTP code. {remaining_attempts} attempts remaining.",
            )
    
    # Activate user
    user = await crud.activate_pending_user(pending_user=pending_user)
    
    return UserPublic(
        id=str(user.id),
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        full_name=user.full_name
    )


@router.post("/resend-otp", response_model=OTPResponse)
async def resend_otp(request: SendOTPRequest) -> Any:
    """
    Resend OTP to pending user email.
    """
    # Get pending user
    pending_user = await crud.get_pending_user_by_email(email=request.email)
    if not pending_user:
        raise HTTPException(
            status_code=404,
            detail="No pending account found for this email address",
        )
    
    # Generate new OTP
    otp_code = await crud.update_pending_user_otp(pending_user=pending_user)
    
    # Send OTP email or provide appropriate message based on environment
    if settings.should_send_emails:
        # Send OTP via email (production)
        email_data = generate_otp_email(
            email_to=request.email,
            otp_code=otp_code,
            username=pending_user.username or request.email
        )
        send_email(
            email_to=request.email,
            subject=email_data.subject,
            html_content=email_data.html_content,
        )
        return OTPResponse(
            message="New verification code sent to your email.",
            expires_in_minutes=settings.OTP_EXPIRE_MINUTES
        )
    else:
        # Development mode - OTP available via separate endpoint
        return OTPResponse(
            message="New verification code generated. Use GET /api/v1/users/dev/otp/{email} to retrieve it for testing.",
            expires_in_minutes=settings.OTP_EXPIRE_MINUTES
        )


@router.get("/pending/{email}", response_model=PendingUserPublic)
async def get_pending_user_status(email: str) -> Any:
    """
    Get pending user account status.
    """
    pending_user = await crud.get_pending_user_by_email(email=email)
    if not pending_user:
        raise HTTPException(
            status_code=404,
            detail="No pending account found for this email address",
        )
    
    return PendingUserPublic(
        email=pending_user.email,
        username=pending_user.username,
        full_name=pending_user.full_name,
        created_at=pending_user.created_at,
        is_pending=True
    )


@router.get("/dev/otp/{email}")
async def get_otp_for_development(email: str) -> Any:
    """
    Get OTP for development testing (development environment only).
    This endpoint should NEVER be available in production!
    """
    # Security check: Only allow in development environment
    if settings.ENVIRONMENT != "local":
        raise HTTPException(
            status_code=404,
            detail="Endpoint not found"  # Hide the endpoint existence in production
        )
    
    # Get pending user
    pending_user = await crud.get_pending_user_by_email(email=email)
    if not pending_user:
        raise HTTPException(
            status_code=404,
            detail="No pending account found for this email address",
        )
    
    # Check if OTP has expired
    from app.utils import is_otp_expired
    if is_otp_expired(pending_user.otp_expires_at):
        raise HTTPException(
            status_code=400,
            detail="OTP has expired. Please request a new verification code.",
        )
    
    return {
        "email": email,
        "otp_code": pending_user.otp_plain,
        "expires_at": pending_user.otp_expires_at,
        "attempts_used": pending_user.attempts,
        "max_attempts": pending_user.max_attempts,
        "environment": settings.ENVIRONMENT,
        "warning": "This endpoint is for development testing only!"
    }


@router.post(
    "/cleanup-pending",
    dependencies=[Depends(get_current_active_superuser)],
    response_model=Message,
)
async def cleanup_expired_pending_users() -> Message:
    """
    Clean up expired pending users (admin only).
    """
    count = await crud.cleanup_expired_pending_users()
    return Message(message=f"Cleaned up {count} expired pending users")


@router.get("/{user_id}", response_model=UserPublic)
async def read_user_by_id(
    user_id: str, current_user: CurrentUser
) -> Any:
    """
    Get a specific user by id.
    """
    try:
        user_obj_id = PydanticObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID format")
    
    user = await crud.get_user_by_id(user_id=user_obj_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    if user.id == current_user.id:
        return UserPublic(
            id=str(user.id),
            email=user.email,
            username=user.username,
            is_active=user.is_active,
            is_superuser=user.is_superuser,
            full_name=user.full_name
        )
    
    if not current_user.is_superuser:
        raise HTTPException(
            status_code=403,
            detail="The user doesn't have enough privileges",
        )
    
    return UserPublic(
        id=str(user.id),
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        full_name=user.full_name
    )


@router.patch(
    "/{user_id}",
    dependencies=[Depends(get_current_active_superuser)],
    response_model=UserPublic,
)
async def update_user(
    *,
    user_id: str,
    user_in: UserUpdate,
) -> Any:
    """
    Update a user.
    """
    try:
        user_obj_id = PydanticObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID format")

    db_user = await crud.get_user_by_id(user_id=user_obj_id)
    if not db_user:
        raise HTTPException(
            status_code=404,
            detail="The user with this id does not exist in the system",
        )
    
    if user_in.email:
        if await crud.check_email_exists(email=user_in.email, exclude_user_id=user_obj_id):
            raise HTTPException(
                status_code=409,
                detail="User with this email already exists",
            )

    if user_in.username:
        if await crud.check_username_exists(username=user_in.username, exclude_user_id=user_obj_id):
            raise HTTPException(
                status_code=409,
                detail="User with this username already exists",
            )
    
    user = await crud.update_user(db_user=db_user, user_in=user_in)
    
    return UserPublic(
        id=str(user.id),
        email=user.email,
        username=user.username,
        is_active=user.is_active,
        is_superuser=user.is_superuser,
        full_name=user.full_name
    )


@router.delete(
    "/{user_id}",
    dependencies=[Depends(get_current_active_superuser)],
    response_model=Message,
)
async def delete_user(
    user_id: str, current_user: CurrentUser
) -> Message:
    """
    Delete a user.
    """
    try:
        user_obj_id = PydanticObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid user ID format")
    
    if user_obj_id == current_user.id:
        raise HTTPException(
            status_code=403, detail="Super users are not allowed to delete themselves"
        )
    
    user = await crud.get_user_by_id(user_id=user_obj_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    await crud.delete_user(user_id=user_obj_id)
    return Message(message="User deleted successfully")
