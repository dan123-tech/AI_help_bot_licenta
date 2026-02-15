"""
Actions Router - Inter-service communication endpoints.

Allows the help bot to act as a router, triggering actions
in other FleetStream services via Docker DNS.
"""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, Dict

logger = logging.getLogger("helpbot.routers.actions")
router = APIRouter(prefix="/api/actions", tags=["Service Actions"])


class ActionRequest(BaseModel):
    """Request to execute an action on a service."""
    service_id: str = Field(..., description="Service identifier (e.g., 'main-app', 'database')")
    action: str = Field(..., description="Action to execute (e.g., 'check-health', 'list-cars')")
    params: Optional[Dict] = Field(default=None, description="Optional parameters for the action")


class ProxyRequest(BaseModel):
    """Raw proxy request to any service endpoint."""
    service_id: str = Field(..., description="Service identifier")
    path: str = Field(..., description="API path (e.g., '/api/cars')")
    method: str = Field(default="GET", description="HTTP method")
    body: Optional[Dict] = Field(default=None, description="Request body")
    headers: Optional[Dict] = Field(default=None, description="Custom headers")


@router.get("/services")
async def list_services():
    """
    List all registered services and their available actions.
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    return {
        "services": app_state.router.list_services(),
    }


@router.get("/services/{service_id}")
async def get_service_info(service_id: str):
    """
    Get detailed information about a specific service.
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    info = app_state.router.get_service_info(service_id)
    if not info:
        raise HTTPException(status_code=404, detail=f"Service '{service_id}' not found")

    return info


@router.get("/services/{service_id}/health")
async def check_service_health(service_id: str):
    """
    Check the health of a specific service.
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    result = await app_state.router.check_service_health(service_id)
    return result


@router.get("/health/all")
async def check_all_services():
    """
    Check the health of ALL registered services.
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    results = await app_state.router.check_all_services()
    healthy = sum(1 for r in results if r.get("status") == "healthy")

    return {
        "total_services": len(results),
        "healthy": healthy,
        "unhealthy": len(results) - healthy,
        "services": results,
    }


@router.post("/execute")
async def execute_action(request: ActionRequest):
    """
    Execute a named action on a specific service.
    Example: {"service_id": "main-app", "action": "check-health"}
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    result = await app_state.router.execute_action(
        service_id=request.service_id,
        action_name=request.action,
        params=request.params,
    )

    if "error" in result:
        return {"status": "error", **result}

    return {"status": "success", **result}


@router.post("/proxy")
async def proxy_request(request: ProxyRequest):
    """
    Proxy a raw request to any registered service.
    Useful for ad-hoc queries not covered by named actions.
    """
    from main import app_state

    if not app_state.router:
        raise HTTPException(status_code=503, detail="Service router not initialized")

    result = await app_state.router.proxy_request(
        service_id=request.service_id,
        path=request.path,
        method=request.method,
        body=request.body,
        headers=request.headers,
    )

    return result
