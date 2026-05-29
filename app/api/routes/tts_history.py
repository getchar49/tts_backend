from typing import Any, List
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from beanie import PydanticObjectId

from app.api.deps import CurrentUser
from app.models import (
    TTSJobPublic,
    TTSJobsPublic,
    TTSJob,
    Message
)
from pydantic import BaseModel


class BulkDeleteRequest(BaseModel):
    job_ids: List[str]

router = APIRouter(prefix="/tts/history", tags=["tts-history"])


@router.get("/", response_model=TTSJobsPublic)
async def get_tts_history(
    current_user: CurrentUser,
    limit: int = Query(50, ge=1, le=100, description="Number of jobs to return"),
    skip: int = Query(0, ge=0, description="Number of jobs to skip")
) -> Any:
    """
    Get TTS conversion history for the current user.
    
    Returns the user's TTS conversion jobs in reverse chronological order.
    """
    try:
        # Calculate pagination details
        total_count = await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.is_deleted == False
        ).count()
        
        total_pages = (total_count + limit - 1) // limit
        current_page = (skip // limit) + 1
        
        # Get user's jobs, most recent first, excluding deleted
        jobs = await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.is_deleted == False
        ).sort(-TTSJob.created_at).skip(skip).limit(limit).to_list()
        
        # Convert to public format
        jobs_public = []
        for job in jobs:
            jobs_public.append(TTSJobPublic(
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
            ))
        
        return TTSJobsPublic(
            data=jobs_public, 
            count=len(jobs_public),
            total_count=total_count,
            total_pages=total_pages,
            current_page=current_page
        )
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get TTS history: {str(e)}")


@router.delete("/{job_id}", response_model=Message)
async def delete_tts_job(
    job_id: str,
    current_user: CurrentUser
) -> Any:
    """
    Delete a specific TTS job from history.
    """
    try:
        # Try to parse as UUID
        try:
            from uuid import UUID
            job_obj_id = UUID(job_id)
        except ValueError:
            # Fallback for legacy ObjectId if needed, or just fail
            try:
                job_obj_id = PydanticObjectId(job_id)
            except:
                raise HTTPException(status_code=400, detail="Invalid job ID format")
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid job ID format")
    
    try:
        job = await TTSJob.find_one(
            TTSJob.id == job_obj_id,
            TTSJob.user_id == current_user.id
        )
        
        if not job:
            raise HTTPException(status_code=404, detail="TTS job not found")
        
        # Soft delete
        job.is_deleted = True
        job.updated_at = datetime.now(timezone.utc)
        await job.save()
        
        return Message(message=f"TTS job {job_id} deleted successfully")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete TTS job: {str(e)}")


@router.delete("/bulk", response_model=Message)
async def delete_multiple_tts_jobs(
    current_user: CurrentUser,
    job_ids: List[str] = Query(..., description="List of job IDs to delete")
) -> Any:
    """
    Delete multiple TTS jobs from history.
    
    Usage: DELETE /api/v1/tts/history/bulk?job_ids=id1&job_ids=id2&job_ids=id3
    """
    if not job_ids:
        raise HTTPException(status_code=400, detail="No job IDs provided")
    
    if len(job_ids) > 50:
        raise HTTPException(status_code=400, detail="Cannot delete more than 50 jobs at once")
    
    deleted_count = 0
    failed_ids = []
    
    for job_id in job_ids:
        try:
            # Validate job ID format first (UUID or ObjectId)
            if not job_id:
                failed_ids.append(job_id)
                continue
                
            try:
                from uuid import UUID
                job_obj_id = UUID(job_id)
            except ValueError:
                # Try ObjectId
                if len(job_id) == 24:
                    try:
                         job_obj_id = PydanticObjectId(job_id)
                    except:
                         failed_ids.append(job_id)
                         continue
                else:
                    failed_ids.append(job_id)
                    continue
            
            # Find and delete the job
            job = await TTSJob.find_one(
                TTSJob.id == job_obj_id,
                TTSJob.user_id == current_user.id
            )
            
            if job:
                # Soft delete
                job.is_deleted = True
                job.updated_at = datetime.now(timezone.utc)
                await job.save()
                deleted_count += 1
            else:
                failed_ids.append(job_id)  # Job not found or doesn't belong to user
                
        except Exception as e:
            # Invalid job ID format or other error
            failed_ids.append(job_id)
    
    if failed_ids:
        return Message(
            message=f"Deleted {deleted_count} jobs successfully. Failed to delete {len(failed_ids)} jobs: {', '.join(failed_ids)}"
        )
    else:
        return Message(message=f"Successfully deleted {deleted_count} jobs")


@router.post("/bulk-delete", response_model=Message)
async def bulk_delete_tts_jobs_post(
    current_user: CurrentUser,
    request: BulkDeleteRequest
) -> Any:
    """
    Delete multiple TTS jobs from history (alternative endpoint using request body).
    
    Usage: POST /api/v1/tts/history/bulk-delete
    Body: {"job_ids": ["id1", "id2", "id3"]}
    """
    job_ids = request.job_ids
    
    if not job_ids:
        raise HTTPException(status_code=400, detail="No job IDs provided")
    
    if len(job_ids) > 50:
        raise HTTPException(status_code=400, detail="Cannot delete more than 50 jobs at once")
    
    deleted_count = 0
    failed_ids = []
    
    for job_id in job_ids:
        try:
            # Validate job ID format first
            if not job_id:
                failed_ids.append(job_id)
                continue
                
            try:
                from uuid import UUID
                job_obj_id = UUID(job_id.strip())
            except ValueError:
                # Try ObjectId
                if len(job_id.strip()) == 24:
                    try:
                        job_obj_id = PydanticObjectId(job_id.strip())
                    except:
                        failed_ids.append(job_id)
                        continue
                else:
                    failed_ids.append(job_id)
                    continue
            
            # Find and delete the job
            job = await TTSJob.find_one(
                TTSJob.id == job_obj_id,
                TTSJob.user_id == current_user.id
            )
            
            if job:
                # Soft delete
                job.is_deleted = True
                job.updated_at = datetime.now(timezone.utc)
                await job.save()
                deleted_count += 1
            else:
                failed_ids.append(job_id)  # Job not found or doesn't belong to user
                
        except Exception as e:
            # Invalid job ID format or other error
            failed_ids.append(job_id)
    
    if failed_ids:
        return Message(
            message=f"Deleted {deleted_count} jobs successfully. Failed to delete {len(failed_ids)} jobs: {', '.join(failed_ids)}"
        )
    else:
        return Message(message=f"Successfully deleted {deleted_count} jobs")


@router.delete("/clear", response_model=Message)
async def clear_all_history(
    current_user: CurrentUser,
    confirm: bool = Query(False, description="Set to true to confirm deletion of all history")
) -> Any:
    """
    Clear all TTS history for the current user.
    
    Usage: DELETE /api/v1/tts/history/clear?confirm=true
    
    **Warning: This action cannot be undone!**
    """
    if not confirm:
        raise HTTPException(
            status_code=400, 
            detail="This will delete ALL your TTS history permanently. Add '?confirm=true' to confirm."
        )
    
    try:
        # Count jobs before deletion (excluding already deleted)
        job_count = await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.is_deleted == False
        ).count()
        
        if job_count == 0:
            return Message(message="No TTS history found to clear")
        
        # Soft delete all jobs for this user
        # We iterate and save to trigger any pre/post save hooks if needed, 
        # but update_many is more efficient for bulk updates
        await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.is_deleted == False
        ).update({"$set": {"is_deleted": True, "updated_at": datetime.now(timezone.utc)}})
        
        return Message(message=f"Successfully cleared all TTS history ({job_count} jobs deleted)")
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to clear TTS history: {str(e)}")


@router.get("/count", response_model=dict)
async def get_history_count(current_user: CurrentUser) -> Any:
    """
    Get the total number of TTS jobs in user's history.
    """
    try:
        total_jobs = await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.is_deleted == False
        ).count()
        
        completed_jobs = await TTSJob.find(
            TTSJob.user_id == current_user.id,
            TTSJob.status == "completed",
            TTSJob.is_deleted == False
        ).count()
        
        return {
            "total_jobs": total_jobs,
            "completed_jobs": completed_jobs,
            "pending_jobs": total_jobs - completed_jobs
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get history count: {str(e)}") 