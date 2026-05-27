# erp_ai/mcp_server/tools/session_tools.py
"""
Session management database operations exposed as MCP tools.
Design decisions:
- Context is saved as a serialized JSON string in the database.
- Upsert logic is utilized: if a session already exists, it is updated; otherwise, a new record is created.
- If a session is not found, an empty dictionary is returned to allow initializing new flows smoothly.
"""

import json
from typing import Any, Dict
from sqlalchemy import select
from database.db import AsyncSessionLocal
from database.models import ConversationSession

async def save_conversation_context(session_id: str, context: Dict[str, Any]) -> bool:
    """
    Save the multi-turn conversational state and context for a session.
    """
    async with AsyncSessionLocal() as db:
        try:
            # Query if session already exists
            res = await db.execute(
                select(ConversationSession).where(ConversationSession.session_id == session_id)
            )
            session = res.scalar_one_or_none()

            context_str = json.dumps(context)

            if session:
                session.context_json = context_str
            else:
                session = ConversationSession(
                    session_id=session_id,
                    context_json=context_str
                )
                db.add(session)

            await db.commit()
            return True
        except Exception as e:
            await db.rollback()
            raise RuntimeError(f"Failed to save conversation context: {str(e)}")


async def load_conversation_context(session_id: str) -> Dict[str, Any]:
    """
    Load the conversation state context for a given session ID.
    Returns an empty dict if the session does not exist.
    """
    async with AsyncSessionLocal() as db:
        try:
            res = await db.execute(
                select(ConversationSession).where(ConversationSession.session_id == session_id)
            )
            session = res.scalar_one_or_none()
            if not session:
                return {}
            
            return json.loads(session.context_json)
        except Exception as e:
            raise RuntimeError(f"Failed to load conversation context: {str(e)}")
