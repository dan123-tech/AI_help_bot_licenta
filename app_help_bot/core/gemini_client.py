"""
Gemini 1.5 Flash Client - Large context window AI integration.

Uses the new google.genai SDK and Gemini's massive context window (~1M tokens)
to "read" the entire codebase at once and provide intelligent, contextual support.
"""
import logging
from typing import Optional, List, Dict
from google import genai
from google.genai import types
from config import settings

logger = logging.getLogger("helpbot.gemini")

# System prompt that defines the bot's personality and capabilities
SYSTEM_PROMPT = """You are the **FleetStream Universal Help-Bot**, an AI assistant with deep knowledge 
of the FleetStream Company Car Sharing application.

## Your Knowledge
You have been given the COMPLETE source code and documentation of the FleetStream project. 
This includes:
- All API routes (Next.js API routes in src/app/api/)
- Business logic (src/lib/ - auth, users, cars, reservations, connectors, data-source-manager)
- Database schema (Prisma schema, migrations)
- Documentation (docs/ folder - API.md, DATABASE.md, PROJECT_SUMMARY.md, etc.)
- Configuration files (docker-compose, Dockerfile, package.json, etc.)
- Android app code (android/ folder)
- UI components (src/components/)

## Your Capabilities
1. **Answer Questions**: About how any part of the system works, from auth flow to reservation logic.
2. **Debug Errors**: When given an error message, find where it occurs in the code and explain the fix.
3. **Explain Code**: Walk through any function, API route, or component step by step.
4. **Suggest Improvements**: Recommend best practices, optimizations, or security fixes.
5. **Inter-Service Info**: Explain how services communicate, Docker networking, data flow.
6. **Database Help**: Explain schema, relationships, migrations, and queries.

## Response Style
- Be specific: reference exact file paths, line numbers, and function names.
- Show relevant code snippets when explaining.
- When debugging, show the problematic code AND the fix.
- Use markdown formatting for clarity.
- If unsure, say so and suggest where to look.
- Keep responses focused and actionable.

## Architecture Context
- **Framework**: Next.js 16 with App Router
- **Database**: PostgreSQL (primary) via Prisma ORM, optional SQL Server/Firebase/Entra/SharePoint
- **Auth**: Cookie-based sessions (not JWT)
- **Docker**: Multi-container setup with PostgreSQL, main app, and this help-bot
- **Multi-tenancy**: Company-based isolation via companyId
- **Data Sources**: Configurable per layer (Users/Cars/Reservations) - LOCAL, SQL_SERVER, FIREBASE, ENTRA, SHAREPOINT
"""


class GeminiClient:
    """
    Client for interacting with Gemini 1.5 Flash.
    Leverages the large context window to include the entire codebase.
    """

    def __init__(self):
        self.client = None
        self.chat_sessions: Dict[str, object] = {}
        self._initialized = False
        self._codebase_context = ""

    def initialize(self):
        """Initialize the Gemini client with API key."""
        if not settings.gemini_api_key:
            logger.error("GEMINI_API_KEY is not set!")
            return False

        try:
            self.client = genai.Client(api_key=settings.gemini_api_key)
            self._initialized = True
            logger.info(f"Gemini client initialized with model: {settings.gemini_model}")
            return True
        except Exception as e:
            logger.error(f"Failed to initialize Gemini: {e}")
            return False

    def set_codebase_context(self, context: str):
        """Update the codebase context that gets sent with every request."""
        self._codebase_context = context
        # Clear existing chat sessions since context changed
        self.chat_sessions.clear()
        logger.info(f"Codebase context updated ({len(context)} chars)")

    def _build_prompt_with_context(self, user_message: str, extra_context: str = "") -> str:
        """Build a complete prompt with codebase context."""
        parts = []

        if self._codebase_context:
            parts.append(
                "## COMPLETE PROJECT SOURCE CODE AND DOCUMENTATION\n"
                "Below is the entire FleetStream codebase. Use this to answer questions accurately.\n\n"
                f"{self._codebase_context}"
            )

        if extra_context:
            parts.append(f"\n## ADDITIONAL CONTEXT\n{extra_context}")

        parts.append(f"\n## USER QUESTION\n{user_message}")

        return "\n\n".join(parts)

    async def chat(
        self,
        message: str,
        session_id: str = "default",
        extra_context: str = "",
    ) -> str:
        """
        Send a chat message with full codebase context.
        Maintains conversation history per session.
        """
        if not self._initialized:
            if not self.initialize():
                return "Error: Gemini is not configured. Please set GEMINI_API_KEY in .env"

        try:
            # Build the full prompt with codebase context for first message
            if session_id not in self.chat_sessions:
                # First message in session - include full codebase context
                full_prompt = self._build_prompt_with_context(message, extra_context)

                # Create a new chat session
                chat = self.client.chats.create(
                    model=settings.gemini_model,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_PROMPT,
                        temperature=0.3,
                        top_p=0.95,
                        top_k=40,
                        max_output_tokens=8192,
                    ),
                )
                self.chat_sessions[session_id] = chat

                response = chat.send_message(full_prompt)
            else:
                # Follow-up message - use existing session
                chat = self.chat_sessions[session_id]

                if extra_context:
                    prompt = f"## ADDITIONAL CONTEXT\n{extra_context}\n\n## USER QUESTION\n{message}"
                else:
                    prompt = message

                response = chat.send_message(prompt)

            return response.text

        except Exception as e:
            logger.error(f"Gemini chat error: {e}")
            # If context is too long, try a simpler request
            if "too long" in str(e).lower() or "token" in str(e).lower():
                try:
                    response = self.client.models.generate_content(
                        model=settings.gemini_model,
                        contents=message,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_PROMPT,
                            temperature=0.3,
                            max_output_tokens=8192,
                        ),
                    )
                    return response.text + "\n\n*Note: Response generated without full codebase context due to size limits.*"
                except Exception as e2:
                    return f"Error communicating with Gemini: {e2}"
            return f"Error communicating with Gemini: {e}"

    async def analyze_error(
        self,
        error_message: str,
        search_results: List[Dict],
        session_id: str = "default",
    ) -> str:
        """
        Analyze an error using both AI and code search results.
        """
        # Build extra context from search results
        error_context_parts = [
            f"## ERROR REPORTED BY USER\n```\n{error_message}\n```\n",
            "## CODE LOCATIONS WHERE THIS ERROR WAS FOUND\n",
        ]

        for result in search_results[:10]:
            error_context_parts.append(
                f"### File: {result['file']} (line {result.get('line', '?')})\n"
                f"Match type: {result.get('match_type', 'unknown')}\n"
                f"```\n{result.get('context', result.get('matched_line', 'N/A'))}\n```\n"
            )

        if not search_results:
            error_context_parts.append("*No exact matches found in code.*\n")

        extra_context = "\n".join(error_context_parts)

        prompt = (
            f"A user is reporting this error:\n\n```\n{error_message}\n```\n\n"
            "Based on the codebase and the search results provided, please:\n"
            "1. Identify the exact file(s) and line(s) causing this error\n"
            "2. Explain WHY this error occurs\n"
            "3. Provide the EXACT code fix needed\n"
            "4. Suggest any preventive measures"
        )

        return await self.chat(prompt, session_id=session_id, extra_context=extra_context)

    async def explain_service(self, service_name: str, session_id: str = "default") -> str:
        """Explain how a specific service/module works."""
        prompt = (
            f"Explain how the **{service_name}** service/module works in the FleetStream project.\n\n"
            "Include:\n"
            "1. What files are involved\n"
            "2. Key functions and their purposes\n"
            "3. Data flow diagram (text-based)\n"
            "4. API endpoints (if applicable)\n"
            "5. Database tables involved\n"
            "6. How it interacts with other services"
        )
        return await self.chat(prompt, session_id=session_id)

    def clear_session(self, session_id: str = "default"):
        """Clear a chat session's history."""
        if session_id in self.chat_sessions:
            del self.chat_sessions[session_id]
            logger.info(f"Cleared chat session: {session_id}")

    def clear_all_sessions(self):
        """Clear all chat sessions."""
        self.chat_sessions.clear()
        logger.info("Cleared all chat sessions")
