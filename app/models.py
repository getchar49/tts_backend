from uuid import UUID, uuid4
from typing import Optional, List
from datetime import datetime, timezone
from pydantic import BaseModel, EmailStr, Field
from beanie import Document, PydanticObjectId
from pymongo import IndexModel

from app.core.config import settings
# Shared properties
class UserBase(BaseModel):
    email: EmailStr = Field(max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    is_active: bool = True
    is_superuser: bool = False
    full_name: Optional[str] = Field(default=None, max_length=255)


# Properties to receive via API on creation
class UserCreate(BaseModel):
    email: EmailStr = Field(max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=40)
    is_active: bool = True
    is_superuser: bool = False
    full_name: Optional[str] = Field(default=None, max_length=255)


class UserRegister(BaseModel):
    email: EmailStr = Field(max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=40)
    full_name: Optional[str] = Field(default=None, max_length=255)


# Properties to receive via API on update, all are optional
class UserUpdate(BaseModel):
    email: Optional[EmailStr] = Field(default=None, max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    password: Optional[str] = Field(default=None, min_length=8, max_length=40)
    is_active: Optional[bool] = None
    is_superuser: Optional[bool] = None
    full_name: Optional[str] = Field(default=None, max_length=255)


class UserUpdateMe(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)


class UpdatePassword(BaseModel):
    current_password: str = Field(min_length=8, max_length=40)
    new_password: str = Field(min_length=8, max_length=40)


# Simple login model
class UserLogin(BaseModel):
    username: str = Field(min_length=1, max_length=255, description="Can be email or username")
    password: str = Field(min_length=1, max_length=40)


# Database model for MongoDB
class User(Document):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    is_active: bool = True
    is_superuser: bool = False
    full_name: Optional[str] = Field(default=None, max_length=255)
    hashed_password: str

    class Settings:
        name = "users"
        indexes = [
            "email",
            IndexModel([("username", 1)], unique=True, sparse=True, name="username_unique_sparse"),  # Sparse index allows multiple None values
        ]


# Properties to return via API, id as string for JSON serialization
class UserPublic(BaseModel):
    id: str
    email: EmailStr
    username: Optional[str]
    is_active: bool
    is_superuser: bool
    full_name: Optional[str]


class UsersPublic(BaseModel):
    data: List[UserPublic]
    count: int


# Shared properties for items
class ItemBase(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=255)


# Properties to receive on item creation
class ItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=255)


# Properties to receive on item update
class ItemUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=255)


# Database model for MongoDB
class Item(Document):
    title: str = Field(min_length=1, max_length=255)
    description: Optional[str] = Field(default=None, max_length=255)
    owner_id: PydanticObjectId = Field(index=True)

    class Settings:
        name = "items"
        indexes = [
            "owner_id",
        ]


# Properties to return via API, ids as strings for JSON serialization
class ItemPublic(BaseModel):
    id: str
    title: str
    description: Optional[str]
    owner_id: str


class ItemsPublic(BaseModel):
    data: List[ItemPublic]
    count: int


# Generic message
class Message(BaseModel):
    message: str


# JSON payload containing access token
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# Contents of JWT token
class TokenPayload(BaseModel):
    sub: Optional[str] = None


class NewPassword(BaseModel):
    token: str
    new_password: str = Field(min_length=8, max_length=40)


# Pending User models for email verification
class PendingUser(Document):
    email: EmailStr = Field(unique=True, index=True, max_length=255)
    username: Optional[str] = Field(default=None, min_length=3, max_length=50)
    full_name: Optional[str] = Field(default=None, max_length=255)
    hashed_password: str
    otp_code: str  # Hashed OTP for security
    otp_plain: Optional[str] = Field(default=None)  # Plain OTP for development testing only
    otp_expires_at: datetime
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    attempts: int = 0  # Track failed OTP attempts
    max_attempts: int = 5  # Maximum OTP attempts before blocking

    class Settings:
        name = "pending_users"
        indexes = [
            "email",
            IndexModel([("username", 1)], unique=True, sparse=True, name="pending_username_unique_sparse"),
            IndexModel([("otp_expires_at", 1)], expireAfterSeconds=0),  # TTL index for auto-cleanup
            IndexModel([("created_at", 1)], expireAfterSeconds=604800),  # 7 days TTL for pending users
        ]


# API Models for OTP operations
class SendOTPRequest(BaseModel):
    email: EmailStr = Field(max_length=255)


class VerifyOTPRequest(BaseModel):
    email: EmailStr = Field(max_length=255)
    otp_code: str = Field(min_length=4, max_length=8)


class OTPResponse(BaseModel):
    message: str
    otp_code: Optional[str] = None  # Only returned in development mode
    expires_in_minutes: Optional[int] = None


class PendingUserPublic(BaseModel):
    email: EmailStr
    username: Optional[str]
    full_name: Optional[str]
    created_at: datetime
    is_pending: bool = True


# TTS Service Models
class ServicePackage(Document):
    """Service package definitions (Free, Premium, Enterprise, etc.)"""
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    
    # Limits and features
    monthly_characters: int = Field(ge=0)  # Character limit per month
    max_requests_per_minute: int = Field(ge=1, default=60)
    max_audio_length_seconds: int = Field(ge=1, default=300)  # 5 minutes
    allowed_voice_types: List[str] = Field(default_factory=list)  # ["standard", "neural", "premium"]
    
    # Pricing
    price_per_month: float = Field(ge=0, default=0.0)
    price_per_character: float = Field(ge=0, default=0.0)
    
    # Features
    priority_processing: bool = Field(default=False)
    custom_voice_training: bool = Field(default=False)
    api_analytics: bool = Field(default=False)
    
    # Status
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "service_packages"
        indexes = ["name", "is_active"]


class TTSToken(Document):
    """TTS service tokens for API access"""
    user_id: PydanticObjectId = Field(index=True)
    token_key: str = Field(unique=True, index=True, min_length=32, max_length=64)  # The actual token
    name: str = Field(min_length=1, max_length=100)  # User-friendly name
    description: Optional[str] = Field(default=None, max_length=500)
    
    # Service configuration
    service_package_id: PydanticObjectId = Field(index=True)
    
    # Usage tracking
    characters_used_this_month: int = Field(ge=0, default=0)
    total_characters_used: int = Field(ge=0, default=0)
    total_requests: int = Field(ge=0, default=0)
    last_used_at: Optional[datetime] = Field(default=None)
    
    # Token settings
    is_active: bool = Field(default=True)
    expires_at: Optional[datetime] = Field(default=None)  # Optional expiration
    
    # Metadata
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "tts_tokens"
        indexes = [
            "user_id",
            "token_key",
            "service_package_id",
            "is_active",
            IndexModel([("user_id", 1), ("is_active", 1)]),
        ]


class TTSUsageLog(Document):
    """Track TTS API usage for analytics and billing"""
    user_id: PydanticObjectId = Field(index=True)
    token_id: PydanticObjectId = Field(index=True)
    service_package_id: PydanticObjectId = Field(index=True)
    
    # Request details
    text_content: str = Field(max_length=settings.TTS_MAXIMUM_CHARACTER)  # Store for debugging/support
    character_count: int = Field(ge=0)
    voice_type: str = Field(max_length=50)
    language: str = Field(max_length=10, default="en-US")
    
    # Response details
    audio_duration_seconds: float = Field(ge=0)
    audio_format: str = Field(max_length=20, default="mp3")
    audio_size_bytes: int = Field(ge=0)
    
    # Performance metrics
    processing_time_ms: int = Field(ge=0)
    success: bool = Field(default=True)
    error_message: Optional[str] = Field(default=None, max_length=1000)
    
    # Request metadata
    ip_address: Optional[str] = Field(default=None, max_length=45)
    user_agent: Optional[str] = Field(default=None, max_length=500)
    
    # Timestamps
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    class Settings:
        name = "tts_usage_logs"
        indexes = [
            "user_id",
            "token_id", 
            "service_package_id",
            "created_at",
            "success",
            IndexModel([("user_id", 1), ("created_at", -1)]),
            IndexModel([("token_id", 1), ("created_at", -1)]),
            IndexModel([("created_at", 1)], expireAfterSeconds=2592000),  # 30 days TTL
        ]


# API Models for TTS Token Management
class TTSTokenCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    service_package_id: str  # PydanticObjectId as string
    expires_at: Optional[datetime] = Field(default=None)


class TTSTokenUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = Field(default=None)
    expires_at: Optional[datetime] = Field(default=None)


class TTSTokenPublic(BaseModel):
    id: str
    token_key: str  # Show full token only on creation
    name: str
    description: Optional[str]
    service_package_name: str
    characters_used_this_month: int
    total_characters_used: int
    total_requests: int
    last_used_at: Optional[datetime]
    is_active: bool
    expires_at: Optional[datetime]
    created_at: datetime


class TTSTokenListPublic(BaseModel):
    id: str
    token_key: str  # Masked: "tts_abcd****xyz"
    name: str
    description: Optional[str]
    service_package_name: str
    characters_used_this_month: int
    is_active: bool
    last_used_at: Optional[datetime]
    expires_at: Optional[datetime]
    created_at: datetime


class TTSTokensPublic(BaseModel):
    data: List[TTSTokenListPublic]
    count: int


class ServicePackagePublic(BaseModel):
    id: str
    name: str
    description: Optional[str]
    monthly_characters: int
    max_requests_per_minute: int
    max_audio_length_seconds: int
    allowed_voice_types: List[str]
    price_per_month: float
    price_per_character: float
    priority_processing: bool
    custom_voice_training: bool
    api_analytics: bool


class ServicePackagesPublic(BaseModel):
    data: List[ServicePackagePublic]
    count: int


class TTSUsageStats(BaseModel):
    current_month_characters: int
    current_month_requests: int
    total_characters: int
    total_requests: int
    package_limit: int
    usage_percentage: float
    remaining_characters: int


# TTS Voice Models
class TTSVoice(BaseModel):
    """Voice model for TTS service"""
    voice_id: str = Field(alias="id", description="Unique voice identifier")
    name: str = Field(description="Human-readable voice name")
    language: str = Field(description="Voice language")
    gender: str = Field(description="Voice gender (male/female)")
    region: str = Field(description="Geographic region")
    # Optional Vietnamese translations (can be derived if missing)
    name_vi: Optional[str] = Field(default=None, description="Vietnamese voice name")
    language_vi: Optional[str] = Field(default=None, description="Language in Vietnamese")
    gender_vi: Optional[str] = Field(default=None, description="Gender in Vietnamese")
    region_vi: Optional[str] = Field(default=None, description="Region in Vietnamese")


class TTSVoicesResponse(BaseModel):
    """Response model for available voices"""
    data: List[TTSVoice]
    count: int


# TTS Conversion API Models (for external TTS service integration)
class TTSConvertRequest(BaseModel):
    """Request model for TTS conversion"""
    text: str = Field(min_length=1, max_length=settings.TTS_MAXIMUM_CHARACTER, description="Text to convert to speech")
    voice: str = Field(default="zipvoice1", description="Voice type (e.g., zipvoice1)")
    engine: str = Field(default="auto", description="TTS engine (auto, zipvoice)")
    rate: float = Field(default=1.0, ge=0.1, le=3.0, description="Speech rate multiplier")
    bit_rate: int = Field(default=16, description="Audio bit rate")
    add_automatic_breaks: bool = Field(default=True, description="Add automatic breaks")
    comma_break: float = Field(default=0.5, ge=0.0, le=5.0, description="Pause duration for commas (seconds)")
    sentence_break: float = Field(default=0.5, ge=0.0, le=5.0, description="Pause duration for sentences (seconds)")
    paragraph_break: float = Field(default=0.5, ge=0.0, le=5.0, description="Pause duration for paragraphs (seconds)")
    speed: float = Field(default=1.0, ge=0.1, le=3.0, description="Speech speed")
    guidance_scale: float = Field(default=1.0, ge=0.1, le=10.0, description="Guidance scale")
    num_steps: int = Field(default=16, ge=1, le=100, description="Number of steps")
    audio_type: str = Field(default="wav", description="Audio format (wav, mp3)")
    token_id: Optional[str] = Field(default=None, description="TTS token ID to use (uses most recent active token if not specified)")


class TTSConvertResponse(BaseModel):
    """Response model for TTS conversion submission"""
    task_id: str = Field(description="Unique task identifier")
    status: str = Field(description="Task status (submitted, processing, completed, failed, cancelled)")
    message: str = Field(description="Status message")
    engine: str = Field(default="auto", description="TTS engine used")
    status_url: str = Field(description="URL to check task status")


class TTSCancelResponse(BaseModel):
    """Response model for TTS conversion cancellation"""
    job_id: str = Field(description="Unique job identifier")
    status: str = Field(description="Task status")
    message: str = Field(description="Cancellation message")


class TTSStatusResponse(BaseModel):
    """Response model for TTS conversion status"""
    task_id: str = Field(description="Unique task identifier")
    status: str = Field(description="Task status (submitted, processing, completed, failed, cancelled)")
    progress: int = Field(ge=0, le=100, description="Completion percentage")
    message: str = Field(description="Status message")
    engine: str = Field(default="auto", description="TTS engine used")
    result: Optional[dict] = Field(default=None, description="Result details when completed")
    audio_url: Optional[str] = Field(default=None, description="URL to download audio file")
    processing_time: Optional[float] = Field(default=None, description="Processing time in seconds")
    error: Optional[str] = Field(default=None, description="Error message if failed")


# Database model to track TTS jobs in our system
class TTSJob(Document):
    """Track TTS conversion jobs"""
    id: UUID = Field(default_factory=uuid4, alias="_id")
    user_id: PydanticObjectId = Field(index=True)
    external_task_id: str = Field(unique=True, index=True, description="Task ID from external TTS service")
    
    # Request details
    text: str = Field(max_length=settings.TTS_MAXIMUM_CHARACTER)
    voice: str
    engine: str
    rate: float
    audio_type: str
    bit_rate: int
    add_automatic_breaks: bool
    comma_break: float
    sentence_break: float
    paragraph_break: float
    speed: float
    guidance_scale: float
    num_steps: int
    
    # Status tracking
    status: str = Field(default="submitted", description="submitted, processing, completed, failed, cancelled")
    progress: int = Field(default=0, ge=0, le=100)
    message: str = Field(default="")
    
    # Results
    audio_url: Optional[str] = Field(default=None)
    audio_filename: Optional[str] = Field(default=None)
    processing_time: Optional[float] = Field(default=None)
    error: Optional[str] = Field(default=None)
    
    # Metadata
    character_count: int = Field(ge=0)
    ip_address: Optional[str] = Field(default=None, max_length=45)
    
    # Timestamps
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = Field(default=None)
    is_deleted: bool = Field(default=False, description="Soft delete flag")

    class Settings:
        name = "tts_jobs"
        indexes = [
            "user_id",
            "external_task_id",
            "status",
            "created_at",
            "is_deleted",
            IndexModel([("user_id", 1), ("created_at", -1)]),
            IndexModel([("status", 1), ("created_at", -1)]),
            IndexModel([("created_at", 1)], expireAfterSeconds=2592000),  # 30 days TTL
        ]


class TTSJobPublic(BaseModel):
    """Public response model for TTS jobs"""
    id: str
    external_task_id: str
    text: str
    voice: str
    status: str
    progress: int
    message: str
    audio_url: Optional[str]
    audio_filename: Optional[str]
    audio_type: Optional[str]
    processing_time: Optional[float]
    error: Optional[str]
    character_count: int
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]


class TTSJobsPublic(BaseModel):
    """Public response model for multiple TTS jobs"""
    data: List[TTSJobPublic]
    count: int
    total_count: int
    total_pages: int
    current_page: int


# Enhanced TTS History Models
class TTSHistoryFilter(BaseModel):
    """Filter model for TTS history queries"""
    status: Optional[str] = Field(default=None, description="Filter by status: submitted, processing, completed, failed, cancelled")
    voice: Optional[str] = Field(default=None, description="Filter by voice type")
    audio_type: Optional[str] = Field(default=None, description="Filter by audio format")
    text_search: Optional[str] = Field(default=None, min_length=1, max_length=100, description="Search in text content")
    date_from: Optional[datetime] = Field(default=None, description="Filter jobs from this date")
    date_to: Optional[datetime] = Field(default=None, description="Filter jobs until this date")
    sort_by: str = Field(default="created_at", description="Sort field: created_at, updated_at, character_count, processing_time")
    sort_order: str = Field(default="desc", description="Sort order: asc, desc")


class TTSBulkDeleteRequest(BaseModel):
    """Request model for bulk delete operations"""
    job_ids: List[str] = Field(min_items=1, max_items=50, description="List of job IDs to delete")


class TTSBulkDeleteResponse(BaseModel):
    """Response model for bulk delete operations"""
    deleted_count: int = Field(description="Number of jobs successfully deleted")
    failed_ids: List[str] = Field(description="Job IDs that failed to delete")
    message: str = Field(description="Operation summary message")


class TTSJobResubmitRequest(BaseModel):
    """Request model for resubmitting failed jobs"""
    job_id: str = Field(description="ID of the job to resubmit")
    update_params: Optional[TTSConvertRequest] = Field(default=None, description="Optional: update conversion parameters")


class TTSHistoryStats(BaseModel):
    """Statistics model for TTS history"""
    total_jobs: int = Field(description="Total number of jobs")
    completed_jobs: int = Field(description="Number of completed jobs")
    failed_jobs: int = Field(description="Number of failed jobs")
    processing_jobs: int = Field(description="Number of jobs currently processing")
    total_characters: int = Field(description="Total characters processed")
    total_audio_duration: float = Field(description="Total audio duration in seconds")
    average_processing_time: float = Field(description="Average processing time in seconds")
    most_used_voice: Optional[str] = Field(description="Most frequently used voice")
    success_rate: float = Field(description="Success rate percentage")
    period_start: datetime = Field(description="Statistics period start date")
    period_end: datetime = Field(description="Statistics period end date")


class TTSExportRequest(BaseModel):
    """Request model for exporting TTS history"""
    format: str = Field(default="json", description="Export format: json, csv")
    include_text: bool = Field(default=True, description="Include full text content")
    filter: Optional[TTSHistoryFilter] = Field(default=None, description="Optional filter for export")


class TTSJobSummary(BaseModel):
    """Summary model for TTS jobs (lighter version for lists)"""
    id: str
    external_task_id: str
    text_preview: str = Field(description="First 100 characters of text")
    voice: str
    status: str
    progress: int
    character_count: int
    audio_filename: Optional[str]
    created_at: datetime
    completed_at: Optional[datetime]


class TTSHistoryResponse(BaseModel):
    """Enhanced response model for TTS history with metadata"""
    data: List[TTSJobSummary]
    count: int
    total_pages: int
    current_page: int
    has_next: bool
    has_previous: bool
    filter_applied: Optional[TTSHistoryFilter]
