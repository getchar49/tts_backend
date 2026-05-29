import httpx
import asyncio
from typing import Optional, Dict, Any
from datetime import datetime, timezone
import logging
from app.models import TTSConvertRequest, TTSConvertResponse, TTSStatusResponse, TTSVoice, TTSCancelResponse
from app.core.config import settings

logger = logging.getLogger(__name__) 

class TTSService:
    """Service to handle external TTS API calls"""
    
    def __init__(self, base_url: Optional[str] = None):
        self.base_url = (base_url or settings.TTS_SERVICE_URL).rstrip("/")
        self.timeout = float(settings.TTS_SERVICE_TIMEOUT)
        self.download_timeout = float(settings.TTS_DOWNLOAD_TIMEOUT)
        
    async def convert_text_to_speech(self, request: TTSConvertRequest) -> TTSConvertResponse:
        """
        Submit a text-to-speech conversion request to the external service
        """
        url = f"{self.base_url}/v1/tts/jobs"
        
        # Prepare request data matching the external API format
        request_data = {
            "text": request.text,
            "voice_id": request.voice,
            "speed": request.speed,
            "num_step": request.num_steps,
            "guidance_scale": request.guidance_scale,
            "remove_long_sil": False # Default value, could be added to request model
        }
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(
                    url, 
                    json=request_data,
                    headers={"Content-Type": "application/json", "accept": "application/json"}
                )
                response.raise_for_status()
                
                data = response.json()
                logger.info(f"TTS convert response: {data}")
                
                # Transform response to our format
                return TTSConvertResponse(
                    task_id=data["job_id"],
                    status="submitted", # API returns 202 but no status field in body example
                    message="Job submitted successfully",
                    engine="zipvoice", 
                    status_url=data["status_url"]
                )
                
            except httpx.TimeoutException:
                raise Exception("TTS service timeout - the external service is not responding")
            except httpx.HTTPStatusError as e:
                raise Exception(f"TTS service error: {e.response.status_code} - {e.response.text}")
            except Exception as e:
                raise Exception(f"Failed to connect to TTS service: {str(e)}")
    
    async def cancel_job(self, task_id: str) -> TTSCancelResponse:
        """
        Cancel a TTS conversion task
        """
        url = f"{self.base_url}/v1/jobs/{task_id}"
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.delete(
                    url,
                    headers={"accept": "application/json"}
                )
                response.raise_for_status()
                
                data = response.json()
                
                return TTSCancelResponse(
                    job_id=data["job_id"],
                    status=data["status"],
                    message=data.get("message", "Job cancellation requested")
                )
                
            except httpx.TimeoutException:
                raise Exception("TTS service timeout - the external service is not responding")
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise Exception(f"TTS task not found: {task_id}")
                raise Exception(f"TTS service error: {e.response.status_code} - {e.response.text}")
            except Exception as e:
                raise Exception(f"Failed to cancel TTS job: {str(e)}")
    
    async def get_conversion_status(self, task_id: str) -> TTSStatusResponse:
        """
        Get the status of a TTS conversion task
        """
        url = f"{self.base_url}/v1/jobs/{task_id}"
        
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(
                    url,
                    headers={"accept": "application/json"}
                )
                response.raise_for_status()
                
                data = response.json()
                
                # Map external status to internal status
                external_status = data.get("status")
                internal_status = "processing"
                if external_status == "done":
                    internal_status = "completed"
                elif external_status == "failed":
                    internal_status = "failed"
                elif external_status == "cancelled":
                    internal_status = "cancelled"
                
                # Extract filename/url from result if available
                audio_url = data.get("audio_url")
                processing_time = None # Not provided in new API response example directly
                
                return TTSStatusResponse(
                    task_id=data["job_id"],
                    status=internal_status,
                    progress=int(data.get("progress", 0) * 100), # Assuming 0-1 range
                    message=data.get("message", internal_status),
                    engine="zipvoice",
                    result={"audio_url": audio_url},
                    audio_url=audio_url,
                    processing_time=processing_time,
                    error=data.get("error")
                )
                
            except httpx.TimeoutException:
                raise Exception("TTS service timeout - the external service is not responding")
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise Exception(f"TTS task not found: {task_id}")
                raise Exception(f"TTS service error: {e.response.status_code} - {e.response.text}")
            except Exception as e:
                raise Exception(f"Failed to get TTS status: {str(e)}")
    
    async def download_audio(self, task_id: str) -> bytes:
        """
        Download audio file from the external service
        """
        url = f"{self.base_url}/v1/jobs/{task_id}/audio"
        
        async with httpx.AsyncClient(timeout=self.download_timeout) as client:
            try:
                response = await client.get(url)
                response.raise_for_status()
                
                return response.content
                
            except httpx.TimeoutException:
                raise Exception("TTS download timeout - file download is taking too long")
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 404:
                    raise Exception(f"Audio file not found: {task_id}")
                raise Exception(f"TTS download error: {e.response.status_code}")
            except Exception as e:
                raise Exception(f"Failed to download audio: {str(e)}")
    
    def get_static_audio_url(self, filename: str) -> str:
        """
        Get the direct static URL for an audio file
        """
        return f"{self.base_url}/static/audio/{filename}"
    
    def _map_voice_data(self, voice_data: dict) -> dict:
        """
        Map external voice data to internal TTSVoice model
        """
        # Handle potential missing translations by providing defaults
        language = voice_data.get("language", "vi")
        language_vi = "Tiếng Việt" if language == "vi" else language
        
        gender = voice_data.get("gender", "unknown")
        gender_vi = "nữ" if gender == "female" else "nam" if gender == "male" else "không xác định"
        
        region = voice_data.get("region", "unknown")
        region_vi = region
        if region == "North": region_vi = "Miền Bắc"
        elif region == "South": region_vi = "Miền Nam"
        elif region == "Central": region_vi = "Miền Trung"

        return {
            "id": voice_data.get("id"),
            "name": voice_data.get("name"),
            "language": language,
            "gender": gender,
            "region": region,
            "name_vi": voice_data.get("name"), # Default to same name
            "language_vi": language_vi,
            "gender_vi": gender_vi,
            "region_vi": region_vi
        }

    async def get_voices(self) -> list[TTSVoice]:
        """
        Get available voices from the external TTS service
        """
        url = f"{self.base_url}/v1/voices"
        logger.info(f"Requesting voices from TTS service: {url}")

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.get(
                    url,
                    headers={"accept": "application/json"}
                )
                response.raise_for_status()
                
                data = response.json()
                
                # Convert to our voice model with simple mapping
                voices = []
                for voice_data in data.get("voices", []):
                    mapped_data = self._map_voice_data(voice_data)
                    voices.append(TTSVoice(**mapped_data))
                
                return voices
                
            except httpx.TimeoutException:
                raise Exception("TTS service timeout - the external service is not responding")
            except httpx.HTTPStatusError as e:
                raise Exception(f"TTS service error: {e.response.status_code} - {e.response.text}")
            except Exception as e:
                raise Exception(f"Failed to get TTS voices: {str(e)}")

    def extract_filename_from_audio_url(self, audio_url: str) -> Optional[str]:
        """
        Extract filename from audio_url like "/static/audio/tts_20250718_054343_4b55ce86_nu_bac.wav"
        """
        if not audio_url:
            return None
        
        # Remove leading slash and extract filename
        if audio_url.startswith("/static/audio/"):
            return audio_url.replace("/static/audio/", "")
        
        return None


# Global TTS service instance
tts_service = TTSService() 