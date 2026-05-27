# erp_ai/database/db.py
"""
Database connection configuration.
Design decisions:
- Provides both AsyncSession (for async routes & tools) and sync Session (for local utilities & seeding).
- SQLite-specific flags like 'check_same_thread=False' are set to allow multiple threads to access.
- Automatic foreign key support is enabled on connect.
"""

import os
from typing import AsyncGenerator, Generator
from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import sessionmaker, Session

# Load database URLs
# Default to standard sqlite if not specified, but prefer async in fastapi
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./erp.db")

# Sync URL fallback for sync tasks
if DATABASE_URL.startswith("sqlite+aiosqlite"):
    SYNC_DATABASE_URL = DATABASE_URL.replace("sqlite+aiosqlite", "sqlite")
else:
    SYNC_DATABASE_URL = DATABASE_URL

# Create Async Engine & Sessionmaker
async_engine = create_async_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
    echo=False
)

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# Create Sync Engine & Sessionmaker (fallback/tools)
sync_engine = create_engine(
    SYNC_DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in SYNC_DATABASE_URL else {}
)

SessionLocal = sessionmaker(
    bind=sync_engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False
)

# Enable foreign key support for SQLite
@event.listens_for(sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

# Dependency for FastAPI async database session
async def get_async_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()

# Dependency for sync contexts
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
