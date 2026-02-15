"""
Chat Router - Main conversational endpoint for the help bot.

Handles user messages, routes them through the Gemini client
with full codebase context, and returns intelligent responses.
"""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional

logger = logging.getLogger("helpbot.routers.chat")
router = APIRouter(prefix="/api/chat", tags=["Chat"])


class ChatRequest(BaseModel):
    """Chat message from user."""
    message: str = Field(..., min_length=1, max_length=10000, description="User's message")
    session_id: str = Field(default="default", description="Chat session ID for conversation history")


class ChatResponse(BaseModel):
    """Chat response from bot."""
    response: str
    session_id: str
    sources_used: list = []


class ExplainRequest(BaseModel):
    """Request to explain a specific service/module."""
    service_name: str = Field(..., description="Name of the service to explain (e.g., 'auth', 'reservations', 'data-source')")
    session_id: str = Field(default="default")


@router.post("/message", response_model=ChatResponse)
async def send_message(request: ChatRequest):
    """
    Send a message to the help bot.
    The bot uses the full indexed codebase + Gemini to respond.
    """
    from main import app_state

    if not app_state.gemini:
        raise HTTPException(status_code=503, detail="Gemini client not initialized")

    try:
        response = await app_state.gemini.chat(
            message=request.message,
            session_id=request.session_id,
        )

        return ChatResponse(
            response=response,
            session_id=request.session_id,
            sources_used=["codebase_index", "gemini_1.5_flash"],
        )
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/explain", response_model=ChatResponse)
async def explain_service(request: ExplainRequest):
    """
    Get a detailed explanation of a specific service/module.
    """
    from main import app_state

    if not app_state.gemini:
        raise HTTPException(status_code=503, detail="Gemini client not initialized")

    try:
        response = await app_state.gemini.explain_service(
            service_name=request.service_name,
            session_id=request.session_id,
        )

        return ChatResponse(
            response=response,
            session_id=request.session_id,
            sources_used=["codebase_index", "gemini_1.5_flash"],
        )
    except Exception as e:
        logger.error(f"Explain error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/session/{session_id}")
async def clear_session(session_id: str):
    """Clear a chat session's conversation history."""
    from main import app_state

    if app_state.gemini:
        app_state.gemini.clear_session(session_id)
    return {"message": f"Session '{session_id}' cleared"}


@router.delete("/sessions")
async def clear_all_sessions():
    """Clear all chat sessions."""
    from main import app_state

    if app_state.gemini:
        app_state.gemini.clear_all_sessions()
    return {"message": "All sessions cleared"}
