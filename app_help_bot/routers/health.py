"""
Health Router - Health checks and system status endpoints.
"""
import time
import logging
from fastapi import APIRouter
from config import settings

logger = logging.getLogger("helpbot.routers.health")
router = APIRouter(tags=["Health"])

# Bot start time for uptime calculation
START_TIME = time.time()


@router.get("/health")
async def health_check():
    """Basic health check endpoint."""
    from main import app_state

    return {
        "status": "healthy",
        "service": "FleetStream Universal Help-Bot",
        "uptime_seconds": int(time.time() - START_TIME),
        "gemini_initialized": app_state.gemini is not None and app_state.gemini._initialized,
        "codebase_indexed": app_state.indexer is not None and app_state.indexer.index.total_files > 0,
        "indexed_files": app_state.indexer.index.total_files if app_state.indexer else 0,
    }


@router.get("/api/status")
async def full_status():
    """Detailed system status including all connected services."""
    from main import app_state

    status = {
        "bot": {
            "status": "running",
            "uptime_seconds": int(time.time() - START_TIME),
            "version": "1.0.0",
        },
        "gemini": {
            "initialized": app_state.gemini is not None and app_state.gemini._initialized,
            "model": settings.gemini_model,
            "active_sessions": len(app_state.gemini.chat_sessions) if app_state.gemini else 0,
        },
        "codebase_index": {
            "indexed": app_state.indexer is not None and app_state.indexer.index.total_files > 0,
            "total_files": app_state.indexer.index.total_files if app_state.indexer else 0,
            "total_size_kb": round(app_state.indexer.index.total_size / 1024, 1) if app_state.indexer else 0,
            "docs_count": len(app_state.indexer.index.docs) if app_state.indexer else 0,
            "api_routes_count": len(app_state.indexer.index.api_routes) if app_state.indexer else 0,
            "lib_modules_count": len(app_state.indexer.index.lib_modules) if app_state.indexer else 0,
            "error_patterns_count": len(app_state.indexer.index.error_patterns) if app_state.indexer else 0,
            "codebase_path": settings.codebase_path,
        },
        "services": [],
    }

    # Check connected services
    if app_state.router:
        try:
            service_statuses = await app_state.router.check_all_services()
            status["services"] = service_statuses
        except Exception as e:
            status["services_error"] = str(e)

    return status


@router.post("/api/reindex")
async def trigger_reindex():
    """Manually trigger a codebase reindex."""
    from main import app_state

    if not app_state.indexer:
        return {"error": "Indexer not initialized"}

    try:
        await app_state.indexer.index_codebase()

        # Update Gemini context with new index
        if app_state.gemini and app_state.indexer.index.total_files > 0:
            from core.knowledge_base import get_knowledge_context
            context = (
                get_knowledge_context()
                + "\n\n"
                + app_state.indexer.index.get_all_content_for_context()
            )
            app_state.gemini.set_codebase_context(context)

        return {
            "message": "Reindex complete",
            "summary": app_state.indexer.index.get_summary(),
        }
    except Exception as e:
        return {"error": str(e)}
