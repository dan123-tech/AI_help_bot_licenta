"""
Service Router - Inter-App Communication via Docker DNS.

Acts as a proxy/router that can trigger actions in other services
using internal Docker DNS names. This allows the help bot to:
- Check service health
- Query API endpoints
- Trigger admin actions
- Monitor system status
"""
import logging
import httpx
import asyncio
from typing import Dict, Optional, Any, List
from config import settings

logger = logging.getLogger("helpbot.router")

# Default timeout for service calls
DEFAULT_TIMEOUT = 15.0


class ServiceDefinition:
    """Defines a known service and its available actions."""

    def __init__(
        self,
        name: str,
        base_url: str,
        description: str,
        health_endpoint: str = "/",
        actions: Optional[Dict[str, Dict]] = None,
    ):
        self.name = name
        self.base_url = base_url
        self.description = description
        self.health_endpoint = health_endpoint
        self.actions = actions or {}


# Registry of all known services in the FleetStream ecosystem
# Docker DNS names match the service names in docker-compose.integration.yml
SERVICE_REGISTRY: Dict[str, ServiceDefinition] = {
    "main-app": ServiceDefinition(
        name="FleetStream Main App",
        base_url=settings.main_app_url,  # http://app:3000 in Docker
        description="The main Next.js application handling all FleetStream business logic",
        health_endpoint="/api/auth/session",
        actions={
            "check-health": {
                "method": "GET",
                "path": "/api/auth/session",
                "description": "Check if the main app is responding",
            },
            "get-api-spec": {
                "method": "GET",
                "path": "/api/openapi",
                "description": "Get the OpenAPI specification",
            },
            "list-cars": {
                "method": "GET",
                "path": "/api/cars",
                "description": "List all cars (requires auth)",
            },
            "list-reservations": {
                "method": "GET",
                "path": "/api/reservations",
                "description": "List all reservations (requires auth)",
            },
            "list-users": {
                "method": "GET",
                "path": "/api/users",
                "description": "List all users (requires auth)",
            },
            "check-helpbot-proxy": {
                "method": "GET",
                "path": "/api/ai-helpbot/chat",
                "description": "Check if the AI help-bot proxy route is working",
            },
        },
    ),
    "database": ServiceDefinition(
        name="FleetStream PostgreSQL",
        base_url=f"http://{settings.main_db_host}:{settings.main_db_port}",
        description="Primary PostgreSQL database (postgres:16-alpine)",
        health_endpoint="/",
        actions={
            "check-status": {
                "method": "TCP",
                "host": settings.main_db_host,  # "db" in Docker
                "port": settings.main_db_port,
                "description": "Check if PostgreSQL is accepting connections",
            },
        },
    ),
    "sqlserver": ServiceDefinition(
        name="SQL Server (External Data)",
        base_url="http://fleetstream-sqlserver:1433",
        description="SQL Server 2022 for external data source connectors (optional)",
        health_endpoint="/",
        actions={
            "check-status": {
                "method": "TCP",
                "host": "fleetstream-sqlserver",
                "port": 1433,
                "description": "Check if SQL Server is accepting connections",
            },
        },
    ),
    "ai-verification": ServiceDefinition(
        name="AI Verification Service",
        base_url="http://host.docker.internal:8080",
        description="AI service for driving licence verification",
        health_endpoint="/health",
        actions={
            "check-health": {
                "method": "GET",
                "path": "/health",
                "description": "Check if AI verification service is running",
            },
        },
    ),
}


class ServiceRouter:
    """
    Routes requests to other services in the Docker network.
    Acts as a central hub for inter-service communication.
    """

    def __init__(self):
        self.client = httpx.AsyncClient(timeout=DEFAULT_TIMEOUT)
        self.services = SERVICE_REGISTRY

    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()

    async def check_service_health(self, service_id: str) -> Dict[str, Any]:
        """
        Check the health of a specific service.
        """
        if service_id not in self.services:
            return {
                "service": service_id,
                "status": "unknown",
                "error": f"Unknown service: {service_id}. Known services: {list(self.services.keys())}",
            }

        service = self.services[service_id]
        result = {
            "service": service.name,
            "service_id": service_id,
            "url": service.base_url,
            "description": service.description,
        }

        # Check if it's a TCP check (database) or HTTP check
        health_action = service.actions.get("check-status") or service.actions.get("check-health")

        if health_action and health_action.get("method") == "TCP":
            result.update(await self._check_tcp(
                health_action["host"],
                health_action["port"],
            ))
        else:
            result.update(await self._check_http(
                service.base_url + service.health_endpoint
            ))

        return result

    async def check_all_services(self) -> List[Dict[str, Any]]:
        """Check health of all registered services."""
        tasks = [
            self.check_service_health(service_id)
            for service_id in self.services
        ]
        return await asyncio.gather(*tasks)

    async def execute_action(
        self,
        service_id: str,
        action_name: str,
        params: Optional[Dict] = None,
        headers: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Execute a named action on a service.
        """
        if service_id not in self.services:
            return {"error": f"Unknown service: {service_id}"}

        service = self.services[service_id]
        if action_name not in service.actions:
            return {
                "error": f"Unknown action '{action_name}' for {service.name}. "
                f"Available: {list(service.actions.keys())}",
            }

        action = service.actions[action_name]
        method = action.get("method", "GET")

        if method == "TCP":
            return await self._check_tcp(action["host"], action["port"])

        url = service.base_url + action["path"]
        return await self._make_request(method, url, params, headers)

    async def proxy_request(
        self,
        service_id: str,
        path: str,
        method: str = "GET",
        body: Optional[Dict] = None,
        headers: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """
        Proxy a raw request to any service.
        Used for ad-hoc queries that aren't predefined actions.
        """
        if service_id not in self.services:
            return {"error": f"Unknown service: {service_id}"}

        service = self.services[service_id]
        url = service.base_url + path
        return await self._make_request(method, url, body, headers)

    async def _check_http(self, url: str) -> Dict[str, Any]:
        """Check if an HTTP endpoint is reachable."""
        try:
            response = await self.client.get(url)
            return {
                "status": "healthy" if response.status_code < 500 else "unhealthy",
                "http_status": response.status_code,
                "response_time_ms": response.elapsed.total_seconds() * 1000,
            }
        except httpx.ConnectError:
            return {"status": "unreachable", "error": "Connection refused"}
        except httpx.TimeoutException:
            return {"status": "timeout", "error": "Request timed out"}
        except Exception as e:
            return {"status": "error", "error": str(e)}

    async def _check_tcp(self, host: str, port: int) -> Dict[str, Any]:
        """Check if a TCP port is open (for databases)."""
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port),
                timeout=5.0,
            )
            writer.close()
            await writer.wait_closed()
            return {"status": "healthy", "message": f"TCP port {port} is open"}
        except asyncio.TimeoutError:
            return {"status": "timeout", "error": f"TCP connection to {host}:{port} timed out"}
        except ConnectionRefusedError:
            return {"status": "unreachable", "error": f"Connection to {host}:{port} refused"}
        except OSError as e:
            return {"status": "unreachable", "error": str(e)}

    async def _make_request(
        self,
        method: str,
        url: str,
        data: Optional[Dict] = None,
        headers: Optional[Dict] = None,
    ) -> Dict[str, Any]:
        """Make an HTTP request to a service."""
        try:
            request_kwargs = {"headers": headers or {}}
            if method.upper() in ("POST", "PUT", "PATCH") and data:
                request_kwargs["json"] = data
            elif data:
                request_kwargs["params"] = data

            response = await self.client.request(method, url, **request_kwargs)

            result = {
                "status_code": response.status_code,
                "response_time_ms": response.elapsed.total_seconds() * 1000,
            }

            # Try to parse JSON response
            try:
                result["data"] = response.json()
            except Exception:
                result["data"] = response.text[:2000]

            return result

        except httpx.ConnectError:
            return {"error": "Service unreachable (connection refused)"}
        except httpx.TimeoutException:
            return {"error": "Request timed out"}
        except Exception as e:
            return {"error": str(e)}

    def list_services(self) -> List[Dict[str, Any]]:
        """List all registered services and their available actions."""
        result = []
        for service_id, service in self.services.items():
            result.append({
                "id": service_id,
                "name": service.name,
                "url": service.base_url,
                "description": service.description,
                "actions": {
                    name: action["description"]
                    for name, action in service.actions.items()
                },
            })
        return result

    def get_service_info(self, service_id: str) -> Optional[Dict[str, Any]]:
        """Get detailed info about a specific service."""
        if service_id not in self.services:
            return None

        service = self.services[service_id]
        return {
            "id": service_id,
            "name": service.name,
            "url": service.base_url,
            "description": service.description,
            "actions": service.actions,
        }
