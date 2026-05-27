# erp_ai/app/config.py
"""
Configuration management.
Design decisions:
- Uses pydantic-settings to validate and parse environment variables.
- Uses python-dotenv to load variables from a local .env file.
- Provides defaults for database connections and ports.
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict
from dotenv import load_dotenv, find_dotenv

# Automatically find and load the .env file walking up the directory tree
load_dotenv(find_dotenv())

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # API Keys for LLM providers
    ANTHROPIC_API_KEY: Optional[str] = None
    GEMINI_API_KEY: Optional[str] = None
    
    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./erp.db"
    
    # MCP Server configuration
    MCP_SERVER_MODE: str = "stdio"
    MCP_SERVER_PORT: int = 8001
    MCP_SERVER_URL: str = "http://localhost:8001/sse"
    
    # Backend specifics
    LOG_LEVEL: str = "INFO"
    SESSION_SECRET: str = "changeme"

settings = Settings()
