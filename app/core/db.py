from motor.motor_asyncio import AsyncIOMotorClient
from beanie import init_beanie
import asyncio

from app.core.config import settings
from app.models import User, UserCreate
from app import crud

# MongoDB client
motor_client: AsyncIOMotorClient = None


async def connect_to_mongo():
    """Create database connection"""
    global motor_client
    motor_client = AsyncIOMotorClient(settings.MONGODB_URL)


async def close_mongo_connection():
    """Close database connection"""
    global motor_client
    if motor_client:
        motor_client.close()


async def init_db() -> None:
    """Initialize database with Beanie and create superuser if needed"""
    # Import all models here to ensure they are registered with Beanie
    from app.models import User, Item, PendingUser, TTSToken, ServicePackage, TTSUsageLog, TTSJob
    
    # Initialize Beanie with the database
    await init_beanie(
        database=motor_client[settings.MONGODB_DB_NAME], 
        document_models=[User, Item, PendingUser, TTSToken, ServicePackage, TTSUsageLog, TTSJob]
    )
    
    # Handle migration: Add username field to existing users
    await migrate_users_add_username()
    
    # Create superuser if doesn't exist
    user = await User.find_one(User.email == settings.FIRST_SUPERUSER)
    if not user:
        user_in = UserCreate(
            email=settings.FIRST_SUPERUSER,
            username="admin",  # Default username for superuser
            password=settings.FIRST_SUPERUSER_PASSWORD,
            is_superuser=True,
        )
        await crud.create_user(user_create=user_in)
    
    # Initialize default service packages
    await init_default_service_packages()


async def migrate_users_add_username() -> None:
    """Migration: Add username field to existing users who don't have it"""
    try:
        # Find users without username field using raw MongoDB query
        users_collection = motor_client[settings.MONGODB_DB_NAME]["users"]
        
        # Find documents that don't have username field
        users_without_username = await users_collection.find({"username": {"$exists": False}}).to_list(None)
        
        if users_without_username:
            print(f"Found {len(users_without_username)} users without username field. Migrating...")
            
            for user_doc in users_without_username:
                # Generate username from email (take part before @)
                email = user_doc.get("email", "")
                base_username = email.split("@")[0] if "@" in email else "user"
                
                # Ensure username is unique
                username = base_username
                counter = 1
                while await users_collection.find_one({"username": username}):
                    username = f"{base_username}{counter}"
                    counter += 1
                
                # Update the document with username
                await users_collection.update_one(
                    {"_id": user_doc["_id"]},
                    {"$set": {"username": username}}
                )
                print(f"Migrated user {email} -> username: {username}")
            
            print("Migration completed successfully!")
        else:
            print("No users need migration - all users have username field")
            
    except Exception as e:
        print(f"Migration warning: {e}")
        # Continue anyway - this is just a migration helper


async def init_default_service_packages() -> None:
    """Initialize default service packages if they don't exist"""
    from app.models import ServicePackage
    
    # Check if packages already exist
    existing_packages = await ServicePackage.find().to_list()
    if existing_packages:
        return  # Packages already initialized
    
    # Default service packages
    packages = [
        {
            "name": "Free",
            "description": "Basic TTS service for personal use",
            "monthly_characters": 10000,
            "max_requests_per_minute": 10,
            "max_audio_length_seconds": 300,
            "allowed_voice_types": ["standard"],
            "price_per_month": 0.0,
            "price_per_character": 0.0,
            "priority_processing": False,
            "custom_voice_training": False,
            "api_analytics": False,
        },
        {
            "name": "Starter",
            "description": "Enhanced TTS for small projects and businesses",
            "monthly_characters": 100000,
            "max_requests_per_minute": 30,
            "max_audio_length_seconds": 600,
            "allowed_voice_types": ["standard", "neural"],
            "price_per_month": 19.99,
            "price_per_character": 0.0001,
            "priority_processing": False,
            "custom_voice_training": False,
            "api_analytics": True,
        },
        {
            "name": "Professional",
            "description": "Advanced TTS with premium voices and priority processing",
            "monthly_characters": 500000,
            "max_requests_per_minute": 100,
            "max_audio_length_seconds": 1800,
            "allowed_voice_types": ["standard", "neural", "premium"],
            "price_per_month": 99.99,
            "price_per_character": 0.00008,
            "priority_processing": True,
            "custom_voice_training": True,
            "api_analytics": True,
        },
        {
            "name": "Enterprise",
            "description": "Enterprise-grade TTS with unlimited features",
            "monthly_characters": 2000000,
            "max_requests_per_minute": 500,
            "max_audio_length_seconds": 3600,
            "allowed_voice_types": ["standard", "neural", "premium", "custom"],
            "price_per_month": 299.99,
            "price_per_character": 0.00005,
            "priority_processing": True,
            "custom_voice_training": True,
            "api_analytics": True,
        }
    ]
    
    # Create packages
    for package_data in packages:
        package = ServicePackage(**package_data)
        await package.insert()
        print(f"Created service package: {package.name}")
    
    print("Default service packages initialized successfully!")


def get_database():
    """Get database instance"""
    return motor_client[settings.MONGODB_DB_NAME]
