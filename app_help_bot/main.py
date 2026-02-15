"""
FleetStream Universal Help-Bot - Main Application

A contextual AI assistant that indexes the entire FleetStream codebase,
answers questions, debugs errors, and communicates with other services.

Powered by Gemini 1.5 Flash with its 1M token context window.
"""
import os
import sys
import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

# Ensure app directory is in path
sys.path.insert(0, str(Path(__file__).parent))

from config import settings
from core.indexer import CodebaseIndexer
from core.gemini_client import GeminiClient
from core.error_search import ErrorSearchEngine
from core.service_router import ServiceRouter
from core.knowledge_base import get_knowledge_context
from routers import chat, search, health, actions

# ─── Logging ───────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s │ %(name)-25s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("helpbot")


# ─── Application State ────────────────────────────────────────
class AppState:
    """Global application state holding all core services."""
    indexer: CodebaseIndexer = None
    gemini: GeminiClient = None
    error_engine: ErrorSearchEngine = None
    router: ServiceRouter = None
    _reindex_task: asyncio.Task = None


app_state = AppState()


# ─── Background Reindex Task ──────────────────────────────────
async def periodic_reindex():
    """Periodically re-index the codebase to pick up changes."""
    while True:
        await asyncio.sleep(settings.index_refresh_interval)
        try:
            logger.info("Running periodic codebase reindex...")
            await app_state.indexer.index_codebase()
            # Update Gemini context
            if app_state.gemini and app_state.indexer.index.total_files > 0:
                context = (
                    get_knowledge_context()
                    + "\n\n"
                    + app_state.indexer.index.get_all_content_for_context()
                )
                app_state.gemini.set_codebase_context(context)
            logger.info("Periodic reindex complete.")
        except Exception as e:
            logger.error(f"Periodic reindex failed: {e}")


# ─── Lifespan ─────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown."""
    logger.info("=" * 60)
    logger.info("  FleetStream Universal Help-Bot Starting...")
    logger.info("=" * 60)

    # 1. Initialize the codebase indexer
    logger.info(f"Codebase path: {settings.codebase_path}")
    app_state.indexer = CodebaseIndexer(
        codebase_path=settings.codebase_path,
        max_files=settings.max_index_files,
    )

    # 2. Index the codebase
    await app_state.indexer.index_codebase()
    logger.info(f"Index ready: {app_state.indexer.index.get_summary()}")

    # 3. Initialize Gemini client
    app_state.gemini = GeminiClient()
    if settings.gemini_api_key:
        app_state.gemini.initialize()

        # Feed the indexed codebase + knowledge base into Gemini's context
        if app_state.indexer.index.total_files > 0:
            context = (
                get_knowledge_context()
                + "\n\n"
                + app_state.indexer.index.get_all_content_for_context()
            )
            app_state.gemini.set_codebase_context(context)
            logger.info(f"Gemini context loaded ({len(context)} chars)")
        else:
            logger.warning("No files indexed - Gemini will work without codebase context")
    else:
        logger.warning("GEMINI_API_KEY not set - AI features disabled")

    # 4. Initialize error search engine
    app_state.error_engine = ErrorSearchEngine(app_state.indexer)
    logger.info("Error search engine ready")

    # 5. Initialize service router
    app_state.router = ServiceRouter()
    logger.info("Service router ready")

    # 6. Start periodic reindex
    app_state._reindex_task = asyncio.create_task(periodic_reindex())

    logger.info("=" * 60)
    logger.info("  Help-Bot is READY!")
    logger.info(f"  UI: http://localhost:{settings.bot_port}")
    logger.info(f"  API: http://localhost:{settings.bot_port}/api/status")
    logger.info("=" * 60)

    yield  # Application runs here

    # Shutdown
    logger.info("Shutting down Help-Bot...")
    if app_state._reindex_task:
        app_state._reindex_task.cancel()
    if app_state.router:
        await app_state.router.close()
    logger.info("Goodbye!")


# ─── FastAPI App ───────────────────────────────────────────────
app = FastAPI(
    title="FleetStream Universal Help-Bot",
    description=(
        "AI-powered assistant that knows the entire FleetStream codebase. "
        "Ask questions, debug errors, and control services."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

# CORS - allow the main app to call the bot
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files and templates
static_dir = Path(__file__).parent / "static"
templates_dir = Path(__file__).parent / "templates"
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
templates = Jinja2Templates(directory=str(templates_dir))

# ─── Include Routers ──────────────────────────────────────────
app.include_router(health.router)
app.include_router(chat.router)
app.include_router(search.router)
app.include_router(actions.router)


# ─── Web UI ───────────────────────────────────────────────────
@app.get("/")
async def serve_ui(request: Request):
    """Serve the help bot web UI."""
    return templates.TemplateResponse("index.html", {
        "request": request,
        "bot_name": "FleetStream Help-Bot",
        "gemini_model": settings.gemini_model,
    })


# ─── Run ──────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.bot_host,
        port=settings.bot_port,
        reload=True,
        log_level=settings.log_level,
    )
