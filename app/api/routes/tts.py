from typing import Any
from beanie import PydanticObjectId

from fastapi import APIRouter, Depends, HTTPException

from app import crud
from app.api.deps import CurrentUser
from app.models import (
    Message,
    TTSTokenCreate,
    TTSTokenUpdate,
    TTSTokenPublic,
    TTSTokenListPublic,
    TTSTokensPublic,
    ServicePackagePublic,
    ServicePackagesPublic,
    TTSUsageStats,
    TTSVoicesResponse,
)
from app.services.tts_service import tts_service

router = APIRouter(prefix="/tts", tags=["tts"])


@router.get("/voices", response_model=TTSVoicesResponse)  
async def get_available_voices(current_user: CurrentUser) -> Any:
    """
    Get available voices from the TTS service.
    
    This is a convenience endpoint for users to check available voices
    when creating tokens or planning conversions.
    """
    try:
        voices = await tts_service.get_voices()
        
        return TTSVoicesResponse(
            data=voices,
            count=len(voices)
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get available voices: {str(e)}")


@router.get("/packages", response_model=ServicePackagesPublic)
async def get_service_packages(skip: int = 0, limit: int = 100) -> Any:
    """
    Get available service packages.
    """
    packages = await crud.get_service_packages(skip=skip, limit=limit)
    
    packages_public = [
        ServicePackagePublic(
            id=str(package.id),
            name=package.name,
            description=package.description,
            monthly_characters=package.monthly_characters,
            max_requests_per_minute=package.max_requests_per_minute,
            max_audio_length_seconds=package.max_audio_length_seconds,
            allowed_voice_types=package.allowed_voice_types,
            price_per_month=package.price_per_month,
            price_per_character=package.price_per_character,
            priority_processing=package.priority_processing,
            custom_voice_training=package.custom_voice_training,
            api_analytics=package.api_analytics,
        ) for package in packages
    ]

    return ServicePackagesPublic(data=packages_public, count=len(packages_public))


@router.get("/tokens", response_model=TTSTokensPublic)
async def get_my_tts_tokens(current_user: CurrentUser, skip: int = 0, limit: int = 100) -> Any:
    """
    Get current user's TTS tokens.
    """
    tokens = await crud.get_user_tts_tokens(user_id=current_user.id, skip=skip, limit=limit)
    
    tokens_public = []
    for token in tokens:
        package = await crud.get_service_package_by_id(package_id=token.service_package_id)
        package_name = package.name if package else "Unknown Package"
        
        tokens_public.append(TTSTokenListPublic(
            id=str(token.id),
            token_key=crud.mask_token(token.token_key),  # Masked for security
            name=token.name,
            description=token.description,
            service_package_name=package_name,
            characters_used_this_month=token.characters_used_this_month,
            is_active=token.is_active,
            last_used_at=token.last_used_at,
            expires_at=token.expires_at,
            created_at=token.created_at
        ))

    return TTSTokensPublic(data=tokens_public, count=len(tokens_public))


@router.post("/tokens", response_model=TTSTokenPublic)
async def create_tts_token(*, current_user: CurrentUser, token_in: TTSTokenCreate) -> Any:
    """
    Create a new TTS token.
    """
    try:
        token = await crud.create_tts_token(user_id=current_user.id, token_data=token_in)
        package = await crud.get_service_package_by_id(package_id=token.service_package_id)
        package_name = package.name if package else "Unknown Package"
        
        return TTSTokenPublic(
            id=str(token.id),
            token_key=token.token_key,  # Full token shown only on creation
            name=token.name,
            description=token.description,
            service_package_name=package_name,
            characters_used_this_month=token.characters_used_this_month,
            total_characters_used=token.total_characters_used,
            total_requests=token.total_requests,
            last_used_at=token.last_used_at,
            is_active=token.is_active,
            expires_at=token.expires_at,
            created_at=token.created_at
        )
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/tokens/{token_id}", response_model=TTSTokenPublic)
async def get_tts_token(token_id: str, current_user: CurrentUser) -> Any:
    """
    Get a specific TTS token.
    """
    try:
        token_obj_id = PydanticObjectId(token_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid token ID format")
    
    token = await crud.get_tts_token_by_id(token_id=token_obj_id, user_id=current_user.id)
    if not token:
        raise HTTPException(status_code=404, detail="Token not found")
    
    package = await crud.get_service_package_by_id(package_id=token.service_package_id)
    package_name = package.name if package else "Unknown Package"
    
    return TTSTokenPublic(
        id=str(token.id),
        token_key=crud.mask_token(token.token_key),  # Masked for security
        name=token.name,
        description=token.description,
        service_package_name=package_name,
        characters_used_this_month=token.characters_used_this_month,
        total_characters_used=token.total_characters_used,
        total_requests=token.total_requests,
        last_used_at=token.last_used_at,
        is_active=token.is_active,
        expires_at=token.expires_at,
        created_at=token.created_at
    )


@router.patch("/tokens/{token_id}", response_model=TTSTokenPublic)
async def update_tts_token(
    *, token_id: str, current_user: CurrentUser, token_in: TTSTokenUpdate
) -> Any:
    """
    Update a TTS token.
    """
    try:
        token_obj_id = PydanticObjectId(token_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid token ID format")
    
    token = await crud.get_tts_token_by_id(token_id=token_obj_id, user_id=current_user.id)
    if not token:
        raise HTTPException(status_code=404, detail="Token not found")
    
    token = await crud.update_tts_token(tts_token=token, token_data=token_in)
    package = await crud.get_service_package_by_id(package_id=token.service_package_id)
    package_name = package.name if package else "Unknown Package"
    
    return TTSTokenPublic(
        id=str(token.id),
        token_key=crud.mask_token(token.token_key),
        name=token.name,
        description=token.description,
        service_package_name=package_name,
        characters_used_this_month=token.characters_used_this_month,
        total_characters_used=token.total_characters_used,
        total_requests=token.total_requests,
        last_used_at=token.last_used_at,
        is_active=token.is_active,
        expires_at=token.expires_at,
        created_at=token.created_at
    )


@router.delete("/tokens/{token_id}", response_model=Message)
async def delete_tts_token(token_id: str, current_user: CurrentUser) -> Message:
    """
    Delete (deactivate) a TTS token.
    """
    try:
        token_obj_id = PydanticObjectId(token_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid token ID format")
    
    success = await crud.delete_tts_token(token_id=token_obj_id, user_id=current_user.id)
    if not success:
        raise HTTPException(status_code=404, detail="Token not found")
    
    return Message(message="Token deactivated successfully")


@router.get("/usage-stats", response_model=dict)
async def get_usage_statistics(current_user: CurrentUser) -> Any:
    """
    Get current user's TTS usage statistics.
    """
    stats = await crud.get_user_tts_usage_stats(user_id=current_user.id)
    return stats


@router.get("/tokens/{token_id}/usage-stats", response_model=dict)
async def get_token_usage_statistics(token_id: str, current_user: CurrentUser) -> Any:
    """
    Get usage statistics for a specific token.
    """
    try:
        token_obj_id = PydanticObjectId(token_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid token ID format")
    
    # Verify token belongs to user
    token = await crud.get_tts_token_by_id(token_id=token_obj_id, user_id=current_user.id)
    if not token:
        raise HTTPException(status_code=404, detail="Token not found")
    
    stats = await crud.get_user_tts_usage_stats(user_id=current_user.id, token_id=token_obj_id)
    return stats 