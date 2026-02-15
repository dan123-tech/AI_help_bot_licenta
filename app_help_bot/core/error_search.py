"""
Error Search Engine - Finds errors in the codebase and suggests fixes.

When a user reports an error, this engine:
1. Searches the indexed codebase for the exact error string
2. Finds surrounding context (function, file, imports)
3. Identifies the root cause pattern
4. Provides the fix based on the actual implementation
"""
import logging
import re
from typing import List, Dict, Optional, Tuple
from core.indexer import CodebaseIndexer

logger = logging.getLogger("helpbot.error_search")

# Common FleetStream error patterns and their typical causes
KNOWN_ERROR_PATTERNS = {
    "401": {
        "description": "Authentication required - no valid session",
        "likely_files": ["src/lib/auth/session.js", "src/app/api/auth/"],
        "common_causes": [
            "Session cookie expired or missing",
            "requireSession() check failed",
            "Cookie not sent with request (missing credentials: 'include')",
        ],
    },
    "403": {
        "description": "Forbidden - insufficient permissions",
        "likely_files": ["src/lib/auth/session.js", "src/app/api/"],
        "common_causes": [
            "User is not admin (requireAdmin() failed)",
            "User has no company (requireCompany() failed)",
            "User trying to access another company's data",
        ],
    },
    "422": {
        "description": "Validation error - invalid input",
        "likely_files": ["src/app/api/"],
        "common_causes": [
            "Zod schema validation failed (safeParse())",
            "Missing required field in request body",
            "Invalid data type (e.g., string instead of number)",
        ],
    },
    "503": {
        "description": "Data source not configured",
        "likely_files": ["src/lib/data-source-manager.js", "src/lib/connectors/"],
        "common_causes": [
            "External data source (SQL Server/Firebase/etc.) not configured",
            "dataSourceNotConfiguredResponse() returned",
            "Credentials missing or invalid for external source",
        ],
    },
    "500": {
        "description": "Internal server error",
        "likely_files": ["src/app/api/", "src/lib/"],
        "common_causes": [
            "Database connection failed",
            "Prisma query error",
            "External service (AI verification) unreachable",
            "Unhandled exception in try-catch block",
        ],
    },
    "PRISMA": {
        "description": "Prisma ORM error",
        "likely_files": ["prisma/schema.prisma", "src/lib/db.js"],
        "common_causes": [
            "Schema mismatch - need to run migrations",
            "Unique constraint violation",
            "Foreign key constraint failed",
            "Record not found",
        ],
    },
    "ECONNREFUSED": {
        "description": "Connection refused - service unreachable",
        "likely_files": ["docker-compose.yml", "src/lib/connectors/"],
        "common_causes": [
            "Database container not running",
            "Wrong port or host configuration",
            "Docker network misconfiguration",
            "Service not yet ready (startup order)",
        ],
    },
}


class ErrorSearchEngine:
    """
    Searches for errors in the indexed codebase and provides
    contextual fix suggestions.
    """

    def __init__(self, indexer: CodebaseIndexer):
        self.indexer = indexer

    def analyze_error(self, error_text: str) -> Dict:
        """
        Comprehensive error analysis.
        Returns structured information about the error.
        """
        result = {
            "error_text": error_text,
            "known_pattern": None,
            "code_locations": [],
            "related_files": [],
            "suggested_causes": [],
            "quick_fixes": [],
        }

        # Check against known patterns
        for pattern_key, pattern_info in KNOWN_ERROR_PATTERNS.items():
            if pattern_key.lower() in error_text.lower():
                result["known_pattern"] = {
                    "key": pattern_key,
                    **pattern_info,
                }
                result["suggested_causes"] = pattern_info["common_causes"]
                # Find the likely files in the index
                for likely_file in pattern_info["likely_files"]:
                    matches = self.indexer.search_code(likely_file)
                    result["related_files"].extend(matches[:3])
                break

        # Search for the exact error in codebase
        code_locations = self.indexer.search_error(error_text)
        result["code_locations"] = code_locations

        # Extract key terms and search for them
        key_terms = self._extract_key_terms(error_text)
        for term in key_terms[:3]:
            additional = self.indexer.search_code(term)
            for item in additional:
                if item not in result["related_files"]:
                    result["related_files"].append(item)

        # Generate quick fixes based on findings
        result["quick_fixes"] = self._generate_quick_fixes(result)

        return result

    def _extract_key_terms(self, error_text: str) -> List[str]:
        """Extract meaningful search terms from an error message."""
        terms = []

        # Look for function names (camelCase or snake_case)
        func_matches = re.findall(r'\b([a-z][a-zA-Z0-9]+(?:[A-Z][a-zA-Z0-9]*)+)\b', error_text)
        terms.extend(func_matches)

        # Look for file paths
        path_matches = re.findall(r'[\w/\\.-]+\.(js|jsx|ts|tsx|json|prisma)', error_text)
        terms.extend(path_matches)

        # Look for quoted strings
        quoted = re.findall(r'["\']([^"\']+)["\']', error_text)
        terms.extend(quoted)

        # Look for HTTP status codes
        status_codes = re.findall(r'\b(4\d{2}|5\d{2})\b', error_text)
        terms.extend(status_codes)

        # Look for specific error class names
        error_classes = re.findall(r'\b(\w+Error)\b', error_text)
        terms.extend(error_classes)

        return list(set(terms))

    def _generate_quick_fixes(self, analysis: Dict) -> List[str]:
        """Generate quick fix suggestions based on analysis."""
        fixes = []

        if analysis.get("known_pattern"):
            pattern = analysis["known_pattern"]
            key = pattern["key"]

            if key == "401":
                fixes.extend([
                    "Ensure you're logged in and your session is valid",
                    "Check that fetch requests include `credentials: 'include'`",
                    "Try logging out and logging back in",
                    "Check if AUTH_SECRET env variable is set correctly",
                ])
            elif key == "403":
                fixes.extend([
                    "Verify the user has the correct role (admin vs member)",
                    "Check if the user is associated with a company",
                    "Review requireAdmin()/requireCompany() middleware",
                ])
            elif key == "422":
                fixes.extend([
                    "Check the request body matches the Zod schema",
                    "Look at the validation schema in the API route file",
                    "Ensure all required fields are provided",
                ])
            elif key == "503":
                fixes.extend([
                    "Check if the data source is configured in company settings",
                    "Verify connection credentials for the external data source",
                    "Ensure the external database (SQL Server/Firebase) is running",
                ])
            elif key == "ECONNREFUSED":
                fixes.extend([
                    "Ensure all Docker containers are running: `docker compose ps`",
                    "Check Docker network: `docker network ls`",
                    "Verify port mappings in docker-compose.yml",
                    "Wait for dependent services to be ready before connecting",
                ])
            elif key == "PRISMA":
                fixes.extend([
                    "Run `npx prisma migrate deploy` to apply pending migrations",
                    "Run `npx prisma generate` to regenerate the client",
                    "Check prisma/schema.prisma for schema errors",
                    "Verify DATABASE_URL in .env is correct",
                ])

        # Generic fixes based on code locations
        if analysis["code_locations"]:
            for loc in analysis["code_locations"][:3]:
                fixes.append(
                    f"Check `{loc['file']}` at line {loc.get('line', '?')}"
                )

        return fixes

    def format_analysis_for_display(self, analysis: Dict) -> str:
        """Format the analysis result as a readable string."""
        parts = [f"## Error Analysis: `{analysis['error_text'][:100]}`\n"]

        if analysis["known_pattern"]:
            p = analysis["known_pattern"]
            parts.append(f"**Known Pattern**: {p['key']} - {p['description']}\n")

        if analysis["suggested_causes"]:
            parts.append("### Possible Causes")
            for cause in analysis["suggested_causes"]:
                parts.append(f"- {cause}")
            parts.append("")

        if analysis["code_locations"]:
            parts.append(f"### Found in Code ({len(analysis['code_locations'])} locations)")
            for loc in analysis["code_locations"][:5]:
                parts.append(f"\n**{loc['file']}** (line {loc.get('line', '?')}):")
                parts.append(f"```\n{loc.get('context', loc.get('matched_line', 'N/A'))}\n```")
            parts.append("")

        if analysis["quick_fixes"]:
            parts.append("### Quick Fixes")
            for fix in analysis["quick_fixes"]:
                parts.append(f"- {fix}")

        return "\n".join(parts)
