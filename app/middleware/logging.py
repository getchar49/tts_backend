import logging
import json
from typing import Callable
from fastapi import Request, Response
from fastapi.responses import JSONResponse
import time

logger = logging.getLogger(__name__)

async def log_request_middleware(request: Request, call_next: Callable) -> Response:
    """Middleware to log request payload and access token"""
    
    # Get request start time
    start_time = time.time()
    
    # Extract access token
    auth_header = request.headers.get("authorization", "")
    access_token = ""
    if auth_header.startswith("Bearer "):
        access_token = auth_header[7:]  # Remove "Bearer " prefix
    
    # Log request details
    log_data = {
        "method": request.method,
        "url": str(request.url),
        "path": request.url.path,
        "query_params": dict(request.query_params),
        "has_auth": bool(access_token),
        "auth_token_preview": access_token[:20] + "..." if access_token else None,
        "user_agent": request.headers.get("user-agent", ""),
        "client_ip": request.client.host if request.client else None,
    }
    
    # Log request body for POST/PUT/PATCH requests (excluding sensitive endpoints)
    if request.method in ["POST", "PUT", "PATCH"]:
        # Skip logging for password-related endpoints
        if not any(sensitive in request.url.path for sensitive in ["/password", "/login", "/token"]):
            try:
                body = await request.body()
                if body:
                    # Try to parse as JSON for logging
                    try:
                        body_json = json.loads(body.decode())
                        # Remove sensitive fields
                        if isinstance(body_json, dict):
                            sensitive_fields = ["password", "current_password", "new_password", "otp_code"]
                            for field in sensitive_fields:
                                if field in body_json:
                                    body_json[field] = "***REDACTED***"
                        log_data["request_body"] = body_json
                    except json.JSONDecodeError:
                        log_data["request_body"] = "Non-JSON body"
            except Exception as e:
                log_data["request_body_error"] = str(e)
    
    logger.info(f"Request: {json.dumps(log_data, default=str)}")
    
    # Process the request
    try:
        response = await call_next(request)
        
        # Calculate processing time
        process_time = time.time() - start_time
        
        # Log response details
        response_log = {
            "method": request.method,
            "url": str(request.url),
            "status_code": response.status_code,
            "process_time": f"{process_time:.3f}s",
        }
        
        logger.info(f"Response: {json.dumps(response_log, default=str)}")
        
        return response
        
    except Exception as e:
        # Log errors
        process_time = time.time() - start_time
        logger.error(f"Request failed: {request.method} {request.url} - Error: {str(e)} - Time: {process_time:.3f}s")
        raise