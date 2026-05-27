# erp_ai/app/dependencies.py
"""
Common dependencies for FastAPI routes.
Design decisions:
- Imports session providers from database/db.py to avoid circular dependencies.
"""

from database.db import get_async_db, get_db

# We can re-export them for clean path imports across routes
__all__ = ["get_async_db", "get_db"]
