from typing import Any
from datetime import datetime, timezone
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from beanie import PydanticObjectId

from app import crud
from app.api.deps import CurrentUser
from app.models import (
    TTSConvertRequest,
    TTSConvertResponse,
    TTSStatusResponse,
    TTSCancelResponse,
    TTSJobPublic,
    TTSJob,
    Message
)
from app.services.tts_service import tts_service
from app.core.config import settings

router = APIRouter(prefix="/tts", tags=["tts-conversion"])


@router.post("/convert", response_model=TTSConvertResponse)
async def convert_text_to_speech(
    *, 
    current_user: CurrentUser,
    request: Request,
    tts_request: TTSConvertRequest
) -> Any:
    """
    Convert text to speech using the external TTS service with quota management.
    
    **Authentication:**
    - Uses standard Authorization: Bearer JWT token for user authentication
    - Automatically uses the user's active TTS token, or specify token_id in request body
    
    **Rate Limits:**
    - Character limits apply per month based on your service package
    - Request rate limits based on package tier
    
    **Usage:**
    1. Create a TTS token via `/api/v1/tts/tokens`
    2. Use your JWT token in Authorization header
    3. Submit text for conversion (optionally specify token_id in request body)
    4. Check status via `/api/v1/tts/status/{task_id}`
    5. Download audio via `/api/v1/tts/download/{filename}`
    """
    start_time = time.time()
    character_count = len(tts_request.text)
    
    # Get client IP for tracking
    client_ip = request.client.host if request.client else None
    
    try:
        # Get user's TTS token to use
        if tts_request.token_id:
            try:
                token_obj_id = PydanticObjectId(tts_request.token_id)
                token = await crud.get_tts_token_by_id(token_id=token_obj_id, user_id=current_user.id)
                if not token:
                    raise HTTPException(status_code=404, detail="TTS token not found")
            except Exception:
                raise HTTPException(status_code=400, detail="Invalid token ID format")
        else:
            # Get user's most recent active token
            tokens = await crud.get_user_tts_tokens(user_id=current_user.id, limit=1, active_only=True)
            if not tokens:
                raise HTTPException(
                    status_code=400, 
                    detail="No active TTS tokens found. Please create a TTS token first via /api/v1/tts/tokens"
                )
            token = tokens[0]
        
        # Validate token and check usage limits
        _, package, error_msg = await crud.validate_tts_token_and_usage(
            token_key=token.token_key,
            character_count=character_count
        )
        
        if error_msg:
            raise HTTPException(
                status_code=400,
                detail=f"Token validation failed: {error_msg}"
            )
        
        # Check if the text length exceeds maximum allowed
        if character_count > settings.TTS_MAXIMUM_CHARACTER:  # Max from model validation
            raise HTTPException(
                status_code=400,
                detail=f"Text too long. Maximum {settings.TTS_MAXIMUM_CHARACTER} characters allowed."
            )
        
        # Submit the conversion request to external service
        external_response = await tts_service.convert_text_to_speech(tts_request)
        
        # Create a local job record to track this conversion
        tts_job = TTSJob(
            user_id=current_user.id,
            external_task_id=external_response.task_id,
            text=tts_request.text,
            voice=tts_request.voice,
            engine=tts_request.engine,
            rate=tts_request.rate,
            audio_type=tts_request.audio_type,
            bit_rate=tts_request.bit_rate,
            add_automatic_breaks=tts_request.add_automatic_breaks,
            comma_break=tts_request.comma_break,
            sentence_break=tts_request.sentence_break,
            paragraph_break=tts_request.paragraph_break,
            speed=tts_request.speed,
            guidance_scale=tts_request.guidance_scale,
            num_steps=tts_request.num_steps,
            status=external_response.status,
            message=external_response.message,
            character_count=character_count,
            ip_address=client_ip
        )
        
        await tts_job.insert()
        
        # Log successful usage (will update token statistics)
        processing_time_ms = int((time.time() - start_time) * 1000)
        await crud.log_tts_usage(
            token=token,
            package=package,
            text_content=tts_request.text,
            character_count=character_count,
            voice_type=tts_request.voice,
            language="vi-VN",  # Assuming Vietnamese based on your examples
            audio_duration_seconds=0,  # Will update when completed
            audio_format=tts_request.audio_type,
            audio_size_bytes=0,  # Will update when completed
            processing_time_ms=processing_time_ms,
            success=True,
            ip_address=client_ip
        )
        
        # Return response with our own status URL
        return TTSConvertResponse(
            task_id=str(tts_job.id),
            status=external_response.status,
            message=external_response.message,
            status_url=f"/api/v1/tts/status/{str(tts_job.id)}"
        )
        
    except HTTPException:
        raise
    except Exception as e:
        # Log failed usage if we have token info
        if 'token' in locals() and 'package' in locals():
            processing_time_ms = int((time.time() - start_time) * 1000)
            await crud.log_tts_usage(
                token=token,
                package=package,
                text_content=tts_request.text,
                character_count=character_count,
                voice_type=tts_request.voice,
                language="vi-VN",
                audio_duration_seconds=0,
                audio_format=tts_request.audio_type,
                audio_size_bytes=0,
                processing_time_ms=processing_time_ms,
                success=False,
                error_message=str(e),
                ip_address=client_ip
            )
        
        raise HTTPException(status_code=500, detail=f"TTS conversion failed: {str(e)}")


@router.get("/status/{task_id}", response_model=TTSStatusResponse)
async def get_conversion_status(
    task_id: str,
    current_user: CurrentUser
) -> Any:
    """
    Get the status of a TTS conversion task.
    Requires the task to belong to the authenticated user.
    Accepts either internal UUID (preferred) or external task ID (legacy).
    """
    try:
        tts_job = None
        
        # Try to find by UUID (internal ID)
        try:
            # Check if it's a valid UUID string
            from uuid import UUID
            uuid_obj = UUID(task_id)
            tts_job = await TTSJob.find_one(
                TTSJob.id == uuid_obj,
                TTSJob.user_id == current_user.id
            )
        except ValueError:
            pass
            
        # If not found by UUID, try external_task_id
        if not tts_job:
            tts_job = await TTSJob.find_one(
                TTSJob.external_task_id == task_id,
                TTSJob.user_id == current_user.id
            )
        
        if not tts_job:
            raise HTTPException(status_code=404, detail="TTS task not found or access denied")
        
        # Use external_task_id to get status from service
        external_status = await tts_service.get_conversion_status(tts_job.external_task_id)
        
        # Update our local job record
        tts_job.status = external_status.status
        tts_job.progress = external_status.progress
        tts_job.message = external_status.message
        tts_job.updated_at = datetime.now(timezone.utc)
        
        if external_status.audio_url:
            tts_job.audio_url = external_status.audio_url
            tts_job.audio_filename = tts_service.extract_filename_from_audio_url(external_status.audio_url)
        elif external_status.result and external_status.result.get("filename"):
            # Handle new result structure
            filename = external_status.result["filename"]
            tts_job.audio_filename = filename
            tts_job.audio_url = f"/static/audio/{filename}"
        
        if external_status.processing_time:
            tts_job.processing_time = external_status.processing_time
            
        if external_status.error:
            tts_job.error = external_status.error
            
        if external_status.status == "completed":
            tts_job.completed_at = datetime.now(timezone.utc)
        
        await tts_job.save()
        
        # Return status with internal ID
        external_status.task_id = str(tts_job.id)
        if external_status.audio_url and "/download/" not in external_status.audio_url:
             # Replace external audio URL with our internal download URL
             # Assuming filename matches external task ID for direct download
             # But we should point to our download endpoint with internal ID
             external_status.audio_url = f"/api/v1/tts/download/{str(tts_job.id)}"
        
        return external_status
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get TTS status: {str(e)}")


@router.get("/download/{job_id}")
async def download_audio_file(
    job_id: str,
    current_user: CurrentUser
) -> Any:
    """
    Download an audio file. 
    Accepts internal Job ID (UUID).
    """
    try:
        tts_job = None
        
        # Try to find by UUID
        try:
            from uuid import UUID
            uuid_obj = UUID(job_id)
            tts_job = await TTSJob.find_one(
                TTSJob.id == uuid_obj,
                TTSJob.user_id == current_user.id
            )
        except ValueError:
            # Not a valid UUID
            raise HTTPException(status_code=400, detail="Invalid Job ID format (must be UUID)")
            
        if not tts_job:
            raise HTTPException(status_code=404, detail="Audio file/job not found or access denied")
        
        # Use external_task_id to download from service
        if not tts_job.external_task_id:
            raise HTTPException(status_code=404, detail="External audio reference missing")
            
        audio_content = await tts_service.download_audio(tts_job.external_task_id)
        
        # Determine content type and filename
        audio_type = getattr(tts_job, "audio_type", "wav") or "wav"
        download_filename = f"{job_id}.{audio_type}"
             
        content_type = "audio/wav"
        if audio_type == "mp3":
            content_type = "audio/mpeg"
        elif audio_type == "ogg":
            content_type = "audio/ogg"
        
        # Return the audio file as a streaming response
        return StreamingResponse(
            iter([audio_content]),
            media_type=content_type,
            headers={
                "Content-Disposition": f"attachment; filename=\"{download_filename}\"",
                "Content-Length": str(len(audio_content))
            }
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download audio: {str(e)}")


@router.post("/job/{job_id}/cancel", response_model=TTSCancelResponse)
async def cancel_tts_job(
    job_id: str,
    current_user: CurrentUser
) -> Any:
    """
    Cancel a running TTS job.
    """
    try:
        tts_job = None
        
        # Try to find by UUID
        try:
            from uuid import UUID
            uuid_obj = UUID(job_id)
            tts_job = await TTSJob.find_one(
                TTSJob.id == uuid_obj,
                TTSJob.user_id == current_user.id
            )
        except ValueError:
            pass
            
        # If not found by UUID, try external_task_id
        if not tts_job:
            tts_job = await TTSJob.find_one(
                TTSJob.external_task_id == job_id,
                TTSJob.user_id == current_user.id
            )
            
        if not tts_job:
            raise HTTPException(status_code=404, detail="TTS job not found or access denied")
            
        # Check if job is already in a terminal state
        if tts_job.status in ["completed", "failed", "cancelled"]:
             return TTSCancelResponse(
                job_id=str(tts_job.id),
                status=tts_job.status,
                message=f"Job is already {tts_job.status}"
            )
        
        # Call external service to cancel
        cancel_response = await tts_service.cancel_job(tts_job.external_task_id)
        
        # Update local job status
        tts_job.status = cancel_response.status
        tts_job.updated_at = datetime.now(timezone.utc)
        await tts_job.save()
        
        return TTSCancelResponse(
            job_id=str(tts_job.id),
            status=cancel_response.status,
            message=cancel_response.message
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to cancel TTS job: {str(e)}")


@router.get("/job/{job_id}", response_model=TTSJobPublic)
async def get_tts_job_by_id(
    job_id: str,
    current_user: CurrentUser
) -> Any:
    """
    Get a specific TTS job by ID (requires user ownership).
    """
    try:
        job_obj_id = PydanticObjectId(job_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid job ID format")
    
    try:
        job = await TTSJob.find_one(
            TTSJob.id == job_obj_id,
            TTSJob.user_id == current_user.id
        )
        
        if not job:
            raise HTTPException(status_code=404, detail="TTS job not found")
        
        return TTSJobPublic(
            id=str(job.id),
            external_task_id=job.external_task_id,
            text=job.text,
            voice=job.voice,
            status=job.status,
            progress=job.progress,
            message=job.message,
            audio_url=job.audio_url,
            audio_filename=job.audio_filename,
            audio_type=job.audio_type,
            processing_time=job.processing_time,
            error=job.error,
            character_count=job.character_count,
            created_at=job.created_at,
            updated_at=job.updated_at,
            completed_at=job.completed_at
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get TTS job: {str(e)}")


@router.get("/static-url/{filename}")
async def get_static_audio_url(
    filename: str,
    current_user: CurrentUser
) -> Any:
    """
    Get the direct static URL for an audio file (requires user ownership).
    """
    try:
        # Check if the user has access to this file
        tts_job = await TTSJob.find_one(
            TTSJob.audio_filename == filename,
            TTSJob.user_id == current_user.id
        )
        
        if not tts_job:
            raise HTTPException(status_code=404, detail="Audio file not found or access denied")
        
        static_url = tts_service.get_static_audio_url(filename)
        
        return {
            "filename": filename,
            "static_url": static_url,
            "message": "Direct access URL (may require external network access)"
        }
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get static URL: {str(e)}") 