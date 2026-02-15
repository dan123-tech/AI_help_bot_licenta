"""
Search Router - Error search and code search endpoints.

Allows users to search for errors, find code, and get
AI-powered fix suggestions.
"""
import logging
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List

logger = logging.getLogger("helpbot.routers.search")
router = APIRouter(prefix="/api/search", tags=["Search"])


class ErrorSearchRequest(BaseModel):
    """Error search request."""
    error_text: str = Field(..., min_length=1, max_length=5000, description="The error message to search for")
    session_id: str = Field(default="default", description="Chat session for AI analysis")
    include_ai_analysis: bool = Field(default=True, description="Whether to include Gemini AI analysis")


class CodeSearchRequest(BaseModel):
    """Code search request."""
    query: str = Field(..., min_length=1, max_length=1000, description="Search query")


class ErrorSearchResponse(BaseModel):
    """Error search result."""
    error_text: str
    known_pattern: Optional[dict] = None
    code_locations: list = []
    suggested_causes: list = []
    quick_fixes: list = []
    ai_analysis: Optional[str] = None
    formatted_report: str = ""


class CodeSearchResponse(BaseModel):
    """Code search result."""
    query: str
    results: list = []
    total_results: int = 0


@router.post("/error", response_model=ErrorSearchResponse)
async def search_error(request: ErrorSearchRequest):
    """
    Search for an error in the codebase and get fix suggestions.

    1. Searches indexed code for the error string
    2. Matches against known error patterns
    3. Optionally runs Gemini AI analysis for detailed explanation
    """
    from main import app_state

    if not app_state.error_engine:
        raise HTTPException(status_code=503, detail="Error search engine not initialized")

    try:
        # Run the error analysis
        analysis = app_state.error_engine.analyze_error(request.error_text)
        formatted = app_state.error_engine.format_analysis_for_display(analysis)

        # Get AI analysis if requested
        ai_analysis = None
        if request.include_ai_analysis and app_state.gemini:
            ai_analysis = await app_state.gemini.analyze_error(
                error_message=request.error_text,
                search_results=analysis["code_locations"],
                session_id=request.session_id,
            )

        return ErrorSearchResponse(
            error_text=request.error_text,
            known_pattern=analysis.get("known_pattern"),
            code_locations=analysis["code_locations"][:10],
            suggested_causes=analysis["suggested_causes"],
            quick_fixes=analysis["quick_fixes"],
            ai_analysis=ai_analysis,
            formatted_report=formatted,
        )
    except Exception as e:
        logger.error(f"Error search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/code", response_model=CodeSearchResponse)
async def search_code(request: CodeSearchRequest):
    """
    Search the codebase for files, functions, or code patterns.
    """
    from main import app_state

    if not app_state.indexer:
        raise HTTPException(status_code=503, detail="Codebase indexer not initialized")

    try:
        results = app_state.indexer.search_code(request.query)
        return CodeSearchResponse(
            query=request.query,
            results=results,
            total_results=len(results),
        )
    except Exception as e:
        logger.error(f"Code search failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/file/{file_path:path}")
async def get_file_content(file_path: str):
    """
    Get the content of a specific indexed file.
    """
    from main import app_state

    if not app_state.indexer:
        raise HTTPException(status_code=503, detail="Codebase indexer not initialized")

    content = app_state.indexer.get_file_content(file_path)
    if content is None:
        raise HTTPException(status_code=404, detail=f"File not found: {file_path}")

    return {"file": file_path, "content": content}


@router.get("/structure")
async def get_project_structure():
    """
    Get the indexed project structure as a tree.
    """
    from main import app_state

    if not app_state.indexer:
        raise HTTPException(status_code=503, detail="Codebase indexer not initialized")

    tree = app_state.indexer.format_structure_tree()
    summary = app_state.indexer.index.get_summary()

    return {
        "tree": tree,
        "summary": summary,
        "total_files": app_state.indexer.index.total_files,
        "total_size_kb": app_state.indexer.index.total_size / 1024,
    }
