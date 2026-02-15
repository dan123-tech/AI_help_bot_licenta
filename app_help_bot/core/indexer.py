"""
Codebase Indexer - Reads and indexes the entire project codebase.

Scans /docs, /src, /prisma, /scripts, and config files to build
a comprehensive knowledge base for the help bot.
"""
import os
import time
import logging
import asyncio
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field

logger = logging.getLogger("helpbot.indexer")

# File extensions we care about
CODE_EXTENSIONS = {
    ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
    ".py", ".java", ".kt", ".kts",
    ".json", ".yml", ".yaml", ".toml",
    ".prisma", ".sql", ".graphql",
    ".md", ".mdx", ".txt", ".env.example",
    ".sh", ".bat", ".ps1",
    ".css", ".scss", ".html",
    ".dockerfile",
}

# Directories to skip
SKIP_DIRS = {
    "node_modules", ".next", ".git", "__pycache__",
    "dist", "build", ".cache", ".turbo",
    "coverage", ".nyc_output", "vendor",
    ".gradle", ".idea", ".vscode",
}

# Priority directories (indexed first, always included)
PRIORITY_DIRS = ["docs", "src/lib", "src/app/api", "prisma", "src/components"]

# Config files at root level
ROOT_CONFIG_FILES = [
    "package.json", "docker-compose.yml", "docker-compose.sqlserver.yml",
    "docker-compose.ad-db.yml", "docker-compose.sharepoint-db.yml",
    "Dockerfile", ".env.example", "next.config.mjs",
    "prisma/schema.prisma", "tailwind.config.js",
]


@dataclass
class IndexedFile:
    """Represents an indexed file from the codebase."""
    path: str            # Relative path from codebase root
    content: str         # File content
    size: int            # File size in bytes
    extension: str       # File extension
    category: str        # Category: 'docs', 'api', 'lib', 'component', 'config', 'schema', 'other'
    last_modified: float # Last modification timestamp


@dataclass
class CodebaseIndex:
    """The complete indexed codebase."""
    files: Dict[str, IndexedFile] = field(default_factory=dict)
    docs: Dict[str, IndexedFile] = field(default_factory=dict)
    api_routes: Dict[str, IndexedFile] = field(default_factory=dict)
    lib_modules: Dict[str, IndexedFile] = field(default_factory=dict)
    schemas: Dict[str, IndexedFile] = field(default_factory=dict)
    configs: Dict[str, IndexedFile] = field(default_factory=dict)
    error_patterns: Dict[str, List[Tuple[str, int, str]]] = field(default_factory=dict)  # error_msg -> [(file, line, context)]
    last_indexed: float = 0.0
    total_files: int = 0
    total_size: int = 0

    def get_summary(self) -> str:
        """Get a summary of what's indexed."""
        return (
            f"Indexed {self.total_files} files ({self.total_size / 1024:.1f} KB)\n"
            f"  - Docs: {len(self.docs)} files\n"
            f"  - API routes: {len(self.api_routes)} files\n"
            f"  - Lib modules: {len(self.lib_modules)} files\n"
            f"  - Schemas: {len(self.schemas)} files\n"
            f"  - Configs: {len(self.configs)} files\n"
            f"  - Error patterns: {len(self.error_patterns)} unique patterns"
        )

    def get_all_content_for_context(self, max_chars: int = 900_000) -> str:
        """
        Build a single context string with all indexed content.
        Gemini 1.5 Flash supports ~1M tokens, so we can be generous.
        Prioritizes docs > API routes > lib > schemas > configs > other.
        """
        sections = []
        char_count = 0

        def add_section(title: str, file_dict: Dict[str, IndexedFile]):
            nonlocal char_count
            if not file_dict:
                return
            section_parts = [f"\n{'='*60}\n## {title}\n{'='*60}\n"]
            for path, f in sorted(file_dict.items()):
                if char_count >= max_chars:
                    break
                header = f"\n--- {path} ---\n"
                content = f.content
                if char_count + len(header) + len(content) > max_chars:
                    remaining = max_chars - char_count - len(header) - 50
                    if remaining > 200:
                        content = content[:remaining] + "\n... [truncated]"
                    else:
                        break
                section_parts.append(header + content)
                char_count += len(header) + len(content)
            sections.append("".join(section_parts))

        add_section("DOCUMENTATION", self.docs)
        add_section("API ROUTES (src/app/api/)", self.api_routes)
        add_section("BUSINESS LOGIC (src/lib/)", self.lib_modules)
        add_section("DATABASE SCHEMA", self.schemas)
        add_section("CONFIGURATION FILES", self.configs)

        # Add remaining files not in any category
        other_files = {
            k: v for k, v in self.files.items()
            if k not in self.docs
            and k not in self.api_routes
            and k not in self.lib_modules
            and k not in self.schemas
            and k not in self.configs
        }
        add_section("OTHER SOURCE FILES", other_files)

        return "".join(sections)


class CodebaseIndexer:
    """
    Indexes the FleetStream codebase for the help bot.
    Reads all docs, source code, configs, and schemas.
    """

    def __init__(self, codebase_path: str, max_files: int = 500):
        self.codebase_path = Path(codebase_path)
        self.max_files = max_files
        self.index = CodebaseIndex()
        self._indexing = False

    def _categorize_file(self, rel_path: str) -> str:
        """Determine the category of a file based on its path."""
        rel_lower = rel_path.lower().replace("\\", "/")
        if rel_lower.startswith("docs/"):
            return "docs"
        if "/api/" in rel_lower or rel_lower.startswith("src/app/api/"):
            return "api"
        if rel_lower.startswith("src/lib/"):
            return "lib"
        if rel_lower.startswith("prisma/") or rel_lower.endswith(".prisma"):
            return "schema"
        if rel_lower.endswith((".yml", ".yaml", ".json", ".toml", ".env.example")):
            if "/" not in rel_lower or rel_lower.startswith("docker"):
                return "config"
        if rel_lower.startswith("src/components/"):
            return "component"
        return "other"

    def _should_index_file(self, file_path: Path) -> bool:
        """Check if a file should be indexed."""
        # Check extension
        ext = file_path.suffix.lower()
        name = file_path.name.lower()

        if name == "dockerfile":
            return True
        if ext not in CODE_EXTENSIONS:
            return False
        # Skip very large files (> 100KB)
        try:
            if file_path.stat().st_size > 100_000:
                return False
        except OSError:
            return False
        return True

    def _extract_error_patterns(self, content: str, rel_path: str):
        """Extract error messages and patterns from source code."""
        lines = content.split("\n")
        for i, line in enumerate(lines, 1):
            # Look for error response patterns
            for pattern in [
                'errorResponse("', "errorResponse('",
                'Error("', "Error('",
                'error:', 'message:',
                'return errorResponse',
                'throw new Error',
                'console.error(',
            ]:
                if pattern in line:
                    # Extract the error message
                    error_msg = line.strip()
                    # Get context (3 lines before and after)
                    start = max(0, i - 4)
                    end = min(len(lines), i + 3)
                    context = "\n".join(lines[start:end])

                    if error_msg not in self.index.error_patterns:
                        self.index.error_patterns[error_msg] = []
                    self.index.error_patterns[error_msg].append(
                        (rel_path, i, context)
                    )
                    break  # Only match first pattern per line

    def _read_file_safe(self, file_path: Path) -> Optional[str]:
        """Safely read a file with multiple encoding fallbacks."""
        for encoding in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
            try:
                return file_path.read_text(encoding=encoding)
            except (UnicodeDecodeError, OSError):
                continue
        return None

    async def index_codebase(self) -> CodebaseIndex:
        """
        Index the entire codebase. This runs in a thread pool
        to avoid blocking the event loop.
        """
        if self._indexing:
            logger.warning("Indexing already in progress, skipping.")
            return self.index

        self._indexing = True
        try:
            logger.info(f"Starting codebase indexing: {self.codebase_path}")
            start = time.time()

            # Run blocking I/O in thread pool
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, self._do_index)

            elapsed = time.time() - start
            logger.info(
                f"Indexing complete in {elapsed:.2f}s\n{self.index.get_summary()}"
            )
            return self.index
        finally:
            self._indexing = False

    def _do_index(self):
        """Synchronous indexing logic."""
        new_index = CodebaseIndex()
        file_count = 0

        if not self.codebase_path.exists():
            logger.error(f"Codebase path does not exist: {self.codebase_path}")
            return

        for root, dirs, files in os.walk(self.codebase_path):
            # Filter out skip directories
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]

            for filename in files:
                if file_count >= self.max_files:
                    logger.warning(f"Reached max file limit ({self.max_files})")
                    break

                file_path = Path(root) / filename
                if not self._should_index_file(file_path):
                    continue

                content = self._read_file_safe(file_path)
                if content is None:
                    continue

                rel_path = str(file_path.relative_to(self.codebase_path)).replace("\\", "/")
                category = self._categorize_file(rel_path)

                indexed_file = IndexedFile(
                    path=rel_path,
                    content=content,
                    size=len(content),
                    extension=file_path.suffix,
                    category=category,
                    last_modified=file_path.stat().st_mtime,
                )

                new_index.files[rel_path] = indexed_file
                new_index.total_size += len(content)
                file_count += 1

                # Categorize into specific dictionaries
                if category == "docs":
                    new_index.docs[rel_path] = indexed_file
                elif category == "api":
                    new_index.api_routes[rel_path] = indexed_file
                elif category == "lib":
                    new_index.lib_modules[rel_path] = indexed_file
                elif category == "schema":
                    new_index.schemas[rel_path] = indexed_file
                elif category == "config":
                    new_index.configs[rel_path] = indexed_file

                # Extract error patterns from code files
                if file_path.suffix in {".js", ".jsx", ".ts", ".tsx", ".mjs"}:
                    self._extract_error_patterns(content, rel_path)

            if file_count >= self.max_files:
                break

        new_index.total_files = file_count
        new_index.last_indexed = time.time()
        self.index = new_index

    def search_error(self, error_text: str) -> List[Dict]:
        """
        Search for an error in the indexed codebase.
        Returns matching files with context around the error.
        """
        results = []
        error_lower = error_text.lower().strip()

        # First check extracted error patterns
        for pattern, locations in self.index.error_patterns.items():
            if error_lower in pattern.lower():
                for file_path, line_num, context in locations:
                    results.append({
                        "file": file_path,
                        "line": line_num,
                        "match_type": "error_pattern",
                        "pattern": pattern.strip(),
                        "context": context,
                    })

        # Then do a full-text search across all indexed files
        for rel_path, indexed_file in self.index.files.items():
            lines = indexed_file.content.split("\n")
            for i, line in enumerate(lines, 1):
                if error_lower in line.lower():
                    # Get surrounding context
                    start = max(0, i - 4)
                    end = min(len(lines), i + 4)
                    context = "\n".join(
                        f"{start + j + 1:4d} | {lines[start + j]}"
                        for j in range(end - start)
                    )
                    results.append({
                        "file": rel_path,
                        "line": i,
                        "match_type": "text_search",
                        "matched_line": line.strip(),
                        "context": context,
                    })

        # Deduplicate by file+line
        seen = set()
        unique_results = []
        for r in results:
            key = (r["file"], r["line"])
            if key not in seen:
                seen.add(key)
                unique_results.append(r)

        return unique_results[:30]  # Limit results

    def search_code(self, query: str) -> List[Dict]:
        """
        General code search - find files/functions matching a query.
        """
        results = []
        query_lower = query.lower()

        for rel_path, indexed_file in self.index.files.items():
            # Check filename match
            if query_lower in rel_path.lower():
                results.append({
                    "file": rel_path,
                    "match_type": "filename",
                    "category": indexed_file.category,
                    "size": indexed_file.size,
                    "preview": indexed_file.content[:300],
                })
                continue

            # Check content match
            lines = indexed_file.content.split("\n")
            matching_lines = []
            for i, line in enumerate(lines, 1):
                if query_lower in line.lower():
                    matching_lines.append((i, line.strip()))

            if matching_lines:
                results.append({
                    "file": rel_path,
                    "match_type": "content",
                    "category": indexed_file.category,
                    "matches": matching_lines[:10],
                    "total_matches": len(matching_lines),
                })

        return results[:20]

    def get_file_content(self, file_path: str) -> Optional[str]:
        """Get the content of a specific indexed file."""
        # Normalize path
        normalized = file_path.replace("\\", "/").strip("/")
        if normalized in self.index.files:
            return self.index.files[normalized].content

        # Try partial match
        for key in self.index.files:
            if key.endswith(normalized) or normalized in key:
                return self.index.files[key].content
        return None

    def get_structure(self) -> Dict:
        """Get the project structure as a tree."""
        tree = {}
        for rel_path in sorted(self.index.files.keys()):
            parts = rel_path.split("/")
            current = tree
            for part in parts[:-1]:
                if part not in current:
                    current[part] = {}
                current = current[part]
            current[parts[-1]] = None  # Leaf file
        return tree

    def format_structure_tree(self, tree: Optional[Dict] = None, prefix: str = "") -> str:
        """Format the project structure as a readable tree string."""
        if tree is None:
            tree = self.get_structure()

        lines = []
        items = sorted(tree.items(), key=lambda x: (x[1] is not None, x[0]))
        for i, (name, subtree) in enumerate(items):
            is_last = i == len(items) - 1
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{name}")
            if subtree is not None:
                extension = "    " if is_last else "│   "
                lines.append(self.format_structure_tree(subtree, prefix + extension))

        return "\n".join(lines)
