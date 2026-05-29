from typing import Any, Optional
from datetime import datetime, timedelta, timezone
from beanie import PydanticObjectId

from app.core.security import get_password_hash, verify_password
from app.models import Item, ItemCreate, User, UserCreate, UserUpdate, PendingUser, TTSToken, ServicePackage, TTSUsageLog, TTSTokenCreate, TTSTokenUpdate
from app.utils import generate_otp, hash_otp, get_otp_expiry


async def create_user(*, user_create: UserCreate) -> User:
    """Create a new user in MongoDB"""
    user_dict = user_create.model_dump()
    password = user_dict.pop("password")
    hashed_password = get_password_hash(password)
    
    db_user = User(**user_dict, hashed_password=hashed_password)
    await db_user.insert()
    return db_user


async def update_user(*, db_user: User, user_in: UserUpdate) -> User:
    """Update a user in MongoDB"""
    user_data = user_in.model_dump(exclude_unset=True)
    
    # Handle password hashing if password is being updated
    if "password" in user_data:
        password = user_data.pop("password")
        user_data["hashed_password"] = get_password_hash(password)
    
    # Update the user document
    for field, value in user_data.items():
        setattr(db_user, field, value)
    
    await db_user.save()
    return db_user


async def check_username_exists(*, username: Optional[str], exclude_user_id: Optional[PydanticObjectId] = None) -> bool:
    """Check if username already exists, optionally excluding a specific user"""
    # If username is None or empty, it doesn't exist (multiple users can have None username)
    if not username:
        return False
        
    if exclude_user_id:
        existing_user = await User.find_one(
            User.username == username,
            User.id != exclude_user_id
        )
    else:
        existing_user = await User.find_one(User.username == username)
    
    return existing_user is not None


async def check_email_exists(*, email: str, exclude_user_id: Optional[PydanticObjectId] = None) -> bool:
    """Check if email already exists, optionally excluding a specific user"""
    if exclude_user_id:
        existing_user = await User.find_one(
            User.email == email,
            User.id != exclude_user_id
        )
    else:
        existing_user = await User.find_one(User.email == email)
    
    return existing_user is not None


async def get_user_by_email(*, email: str) -> Optional[User]:
    """Get user by email from MongoDB"""
    return await User.find_one(User.email == email)


async def get_user_by_username(*, username: str) -> Optional[User]:
    """Get user by username from MongoDB"""
    # Don't search for None or empty usernames
    if not username:
        return None
    return await User.find_one(User.username == username)


async def get_user_by_id(*, user_id: PydanticObjectId) -> Optional[User]:
    """Get user by ID from MongoDB"""
    return await User.get(user_id)


async def authenticate(*, email: str, password: str) -> Optional[User]:
    """Authenticate user with email/username and password"""
    # Try to find user by email first
    db_user = await get_user_by_email(email=email)
    
    # If not found by email, try by username
    if not db_user:
        db_user = await get_user_by_username(username=email)
    
    if not db_user:
        return None
    if not verify_password(password, db_user.hashed_password):
        return None
    return db_user


async def create_item(*, item_in: ItemCreate, owner_id: PydanticObjectId) -> Item:
    """Create a new item in MongoDB"""
    item_dict = item_in.model_dump()
    db_item = Item(**item_dict, owner_id=owner_id)
    await db_item.insert()
    return db_item


async def get_items_by_owner(*, owner_id: PydanticObjectId, skip: int = 0, limit: int = 100) -> list[Item]:
    """Get items owned by a specific user"""
    return await Item.find(Item.owner_id == owner_id).skip(skip).limit(limit).to_list()


async def get_item_by_id(*, item_id: PydanticObjectId) -> Optional[Item]:
    """Get item by ID from MongoDB"""
    return await Item.get(item_id)


async def update_item(*, db_item: Item, item_in: ItemCreate) -> Item:
    """Update an item in MongoDB"""
    item_data = item_in.model_dump(exclude_unset=True)
    
    for field, value in item_data.items():
        setattr(db_item, field, value)
    
    await db_item.save()
    return db_item


async def delete_item(*, item_id: PydanticObjectId) -> bool:
    """Delete an item from MongoDB"""
    db_item = await Item.get(item_id)
    if db_item:
        await db_item.delete()
        return True
    return False


async def get_users(*, skip: int = 0, limit: int = 100) -> list[User]:
    """Get all users with pagination"""
    return await User.find().skip(skip).limit(limit).to_list()


async def get_users_count() -> int:
    """Get total count of users"""
    return await User.count()


async def get_items_count(*, owner_id: Optional[PydanticObjectId] = None) -> int:
    """Get total count of items, optionally filtered by owner"""
    if owner_id:
        return await Item.find(Item.owner_id == owner_id).count()
    return await Item.count()


async def delete_user(*, user_id: PydanticObjectId) -> bool:
    """Delete a user and all their items from MongoDB"""
    # First delete all items owned by the user
    await Item.find(Item.owner_id == user_id).delete()
    
    # Then delete the user
    db_user = await User.get(user_id)
    if db_user:
        await db_user.delete()
        return True
    return False


# Pending User and OTP CRUD functions
async def create_pending_user(*, email: str, username: Optional[str], password: str, full_name: Optional[str]) -> tuple[PendingUser, str]:
    """Create a pending user with OTP"""
    from app.core.config import settings
    
    hashed_password = get_password_hash(password)
    otp_code = generate_otp()
    hashed_otp = hash_otp(otp_code)
    
    # Store plain OTP only in development for testing
    otp_plain = otp_code if settings.ENVIRONMENT == "local" else None
    
    pending_user = PendingUser(
        email=email,
        username=username,
        full_name=full_name,
        hashed_password=hashed_password,
        otp_code=hashed_otp,
        otp_plain=otp_plain,
        otp_expires_at=get_otp_expiry(),
        attempts=0
    )
    
    await pending_user.insert()
    return pending_user, otp_code


async def get_pending_user_by_email(*, email: str) -> Optional[PendingUser]:
    """Get pending user by email"""
    return await PendingUser.find_one(PendingUser.email == email)


async def get_pending_user_by_username(*, username: str) -> Optional[PendingUser]:
    """Get pending user by username"""
    # Don't search for None or empty usernames
    if not username:
        return None
    return await PendingUser.find_one(PendingUser.username == username)


async def check_pending_username_exists(*, username: Optional[str]) -> bool:
    """Check if username already exists in pending users"""
    # If username is None or empty, it doesn't exist (multiple users can have None username)
    if not username:
        return False
        
    existing_pending = await PendingUser.find_one(PendingUser.username == username)
    return existing_pending is not None


async def update_pending_user_otp(*, pending_user: PendingUser) -> str:
    """Generate new OTP for pending user"""
    from app.core.config import settings
    
    otp_code = generate_otp()
    hashed_otp = hash_otp(otp_code)
    
    pending_user.otp_code = hashed_otp
    pending_user.otp_plain = otp_code if settings.ENVIRONMENT == "local" else None  # Store plain OTP in dev
    pending_user.otp_expires_at = get_otp_expiry()
    pending_user.attempts = 0  # Reset attempts when new OTP is generated
    
    await pending_user.save()
    return otp_code


async def verify_pending_user_otp(*, pending_user: PendingUser, provided_otp: str) -> bool:
    """Verify OTP and increment attempts"""
    from app.utils import verify_otp, is_otp_expired
    
    # Check if OTP has expired
    if is_otp_expired(pending_user.otp_expires_at):
        return False
    
    # Check if max attempts exceeded
    if pending_user.attempts >= pending_user.max_attempts:
        return False
    
    # Verify OTP
    is_valid = verify_otp(provided_otp, pending_user.otp_code)
    
    # Increment attempts regardless of success/failure
    pending_user.attempts += 1
    await pending_user.save()
    
    return is_valid


async def activate_pending_user(*, pending_user: PendingUser) -> User:
    """Convert pending user to active user and delete pending record"""
    # Create active user
    user = User(
        email=pending_user.email,
        username=pending_user.username,
        full_name=pending_user.full_name,
        hashed_password=pending_user.hashed_password,
        is_active=True,
        is_superuser=False
    )
    
    await user.insert()
    
    # Delete pending user
    await pending_user.delete()
    
    return user


async def delete_pending_user(*, email: str) -> bool:
    """Delete pending user by email"""
    pending_user = await get_pending_user_by_email(email=email)
    if pending_user:
        await pending_user.delete()
        return True
    return False


async def cleanup_expired_pending_users() -> int:
    """Clean up expired pending users and return count of deleted users"""
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=7)  # Users older than 7 days
    expired_users = await PendingUser.find(PendingUser.created_at < cutoff_date).to_list()
    
    count = len(expired_users)
    if count > 0:
        await PendingUser.find(PendingUser.created_at < cutoff_date).delete()
    
    return count


# TTS Token and Service Package CRUD functions
import secrets
import string

def generate_tts_token() -> str:
    """Generate a secure TTS token with prefix"""
    # Generate a random string of 32 characters
    chars = string.ascii_letters + string.digits
    token_suffix = ''.join(secrets.choice(chars) for _ in range(32))
    return f"tts_{token_suffix}"


def mask_token(token: str) -> str:
    """Mask token for display in lists: tts_abcd****xyz"""
    if len(token) <= 8:
        return token
    return f"{token[:8]}****{token[-3:]}"


async def create_service_package(*, name: str, description: Optional[str], **kwargs) -> ServicePackage:
    """Create a new service package"""
    package = ServicePackage(
        name=name,
        description=description,
        **kwargs
    )
    await package.insert()
    return package


async def get_service_packages(*, skip: int = 0, limit: int = 100, active_only: bool = True) -> list[ServicePackage]:
    """Get service packages with pagination"""
    query = ServicePackage.find()
    if active_only:
        query = query.find(ServicePackage.is_active == True)
    
    return await query.skip(skip).limit(limit).to_list()


async def get_service_package_by_id(*, package_id: PydanticObjectId) -> Optional[ServicePackage]:
    """Get service package by ID"""
    return await ServicePackage.get(package_id)


async def create_tts_token(*, user_id: PydanticObjectId, token_data: TTSTokenCreate) -> TTSToken:
    """Create a new TTS token for user"""
    try:
        package_id = PydanticObjectId(token_data.service_package_id)
    except Exception:
        raise ValueError("Invalid service package ID")
    
    # Verify service package exists
    package = await get_service_package_by_id(package_id=package_id)
    if not package or not package.is_active:
        raise ValueError("Service package not found or inactive")
    
    # Generate unique token
    token_key = generate_tts_token()
    
    # Ensure token is unique (very unlikely collision, but safety first)
    while await TTSToken.find_one(TTSToken.token_key == token_key):
        token_key = generate_tts_token()
    
    tts_token = TTSToken(
        user_id=user_id,
        token_key=token_key,
        name=token_data.name,
        description=token_data.description,
        service_package_id=package_id,
        expires_at=token_data.expires_at
    )
    
    await tts_token.insert()
    return tts_token


async def get_user_tts_tokens(*, user_id: PydanticObjectId, skip: int = 0, limit: int = 100, active_only: bool = True) -> list[TTSToken]:
    """Get TTS tokens for a user"""
    query = TTSToken.find(TTSToken.user_id == user_id)
    if active_only:
        query = query.find(TTSToken.is_active == True)
    
    return await query.skip(skip).limit(limit).to_list()


async def get_tts_token_by_id(*, token_id: PydanticObjectId, user_id: Optional[PydanticObjectId] = None) -> Optional[TTSToken]:
    """Get TTS token by ID, optionally filtered by user"""
    query = TTSToken.find(TTSToken.id == token_id)
    if user_id:
        query = query.find(TTSToken.user_id == user_id)
    
    return await query.first_or_none()


async def get_tts_token_by_key(*, token_key: str) -> Optional[TTSToken]:
    """Get TTS token by token key (for API validation)"""
    return await TTSToken.find_one(TTSToken.token_key == token_key, TTSToken.is_active == True)


async def update_tts_token(*, tts_token: TTSToken, token_data: TTSTokenUpdate) -> TTSToken:
    """Update TTS token"""
    update_data = token_data.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        setattr(tts_token, field, value)
    
    tts_token.updated_at = datetime.now(timezone.utc)
    await tts_token.save()
    return tts_token


async def delete_tts_token(*, token_id: PydanticObjectId, user_id: PydanticObjectId) -> bool:
    """Delete TTS token (soft delete by setting inactive)"""
    tts_token = await get_tts_token_by_id(token_id=token_id, user_id=user_id)
    if not tts_token:
        return False
    
    tts_token.is_active = False
    tts_token.updated_at = datetime.now(timezone.utc)
    await tts_token.save()
    return True


async def validate_tts_token_and_usage(*, token_key: str, character_count: int) -> tuple[Optional[TTSToken], Optional[ServicePackage], str]:
    """
    Validate TTS token and check usage limits
    Returns: (token, package, error_message)
    """
    # Get token
    token = await get_tts_token_by_key(token_key=token_key)
    if not token:
        return None, None, "Invalid or inactive token"
    
    # Check expiration
    if token.expires_at:
        current_time = datetime.now(timezone.utc)
        expires_at = token.expires_at
        
        # If expires_at is naive (no timezone), assume it's UTC
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        
        if current_time > expires_at:
            return None, None, "Token has expired"
    
    # Get service package
    package = await get_service_package_by_id(package_id=token.service_package_id)
    if not package or not package.is_active:
        return None, None, "Service package not found or inactive"
    
    # Check monthly character limit
    if token.characters_used_this_month + character_count > package.monthly_characters:
        remaining = package.monthly_characters - token.characters_used_this_month
        return token, package, f"Character limit exceeded. Remaining: {remaining}"
    
    return token, package, ""  # Valid


async def log_tts_usage(*, token: TTSToken, package: ServicePackage, **usage_data) -> TTSUsageLog:
    """Log TTS usage and update token statistics"""
    # Create usage log
    usage_log = TTSUsageLog(
        user_id=token.user_id,
        token_id=token.id,
        service_package_id=package.id,
        **usage_data
    )
    await usage_log.insert()
    
    # Update token usage statistics
    character_count = usage_data.get('character_count', 0)
    token.characters_used_this_month += character_count
    token.total_characters_used += character_count
    token.total_requests += 1
    token.last_used_at = datetime.now(timezone.utc)
    token.updated_at = datetime.now(timezone.utc)
    await token.save()
    
    return usage_log


async def get_user_tts_usage_stats(*, user_id: PydanticObjectId, token_id: Optional[PydanticObjectId] = None) -> dict:
    """Get usage statistics for user or specific token"""
    query = TTSToken.find(TTSToken.user_id == user_id, TTSToken.is_active == True)
    if token_id:
        query = query.find(TTSToken.id == token_id)
    
    tokens = await query.to_list()
    
    stats = {
        "total_tokens": len(tokens),
        "total_characters_used": sum(t.total_characters_used for t in tokens),
        "total_requests": sum(t.total_requests for t in tokens),
        "current_month_characters": sum(t.characters_used_this_month for t in tokens),
        "tokens_detail": []
    }
    
    for token in tokens:
        package = await get_service_package_by_id(package_id=token.service_package_id)
        if package:
            usage_percentage = (token.characters_used_this_month / package.monthly_characters) * 100
            remaining = package.monthly_characters - token.characters_used_this_month
            
            stats["tokens_detail"].append({
                "token_id": str(token.id),
                "token_name": token.name,
                "package_name": package.name,
                "characters_used": token.characters_used_this_month,
                "character_limit": package.monthly_characters,
                "usage_percentage": round(usage_percentage, 2),
                "remaining_characters": remaining,
                "last_used": token.last_used_at
            })
    
    return stats


async def reset_monthly_usage() -> int:
    """Reset monthly usage counters (run via cron job monthly)"""
    result = await TTSToken.find(TTSToken.is_active == True).update_many(
        {"$set": {"characters_used_this_month": 0}}
    )
    return result.modified_count if result else 0
