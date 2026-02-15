"""
Configuration for the Universal Help-Bot service.
"""
from pydantic_settings import BaseSettings
from pathlib import Path
import os


# Find the .env file - check both the app directory and parent directory
_app_dir = Path(__file__).parent
_env_candidates = [
    _app_dir / ".env",
    _app_dir.parent / ".env",
]
_env_file = next((p for p in _env_candidates if p.exists()), _app_dir / ".env")


class Settings(BaseSettings):
    # Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-1.5-flash"

    # Codebase
    codebase_path: str = str(_app_dir.parent)  # Default: parent of app_help_bot

    # Main app (Docker DNS)
    main_app_url: str = "http://fleetstream-app:3000"
    main_db_host: str = "fleetstream-db"
    main_db_port: int = 5432

    # Bot settings
    bot_port: int = 8501
    bot_host: str = "0.0.0.0"
    log_level: str = "info"

    # Indexing
    index_refresh_interval: int = 300
    max_index_files: int = 500

    class Config:
        env_file = str(_env_file)
        env_file_encoding = "utf-8"


settings = Settings()
