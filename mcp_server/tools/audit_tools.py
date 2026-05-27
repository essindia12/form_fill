# erp_ai/mcp_server/tools/audit_tools.py
"""
Audit logging database operations exposed as MCP tools.
Design decisions:
- Keeps a clear log of actions taken (customer creation, order creation, validation checks, etc.).
- Allows saving log sessions linked to dynamic conversational turns.
"""

from typing import Optional
from database.db import AsyncSessionLocal
from database.models import AILog

async def log_action(
    action_type: str,
    form_name: Optional[str] = None,
    user_input: Optional[str] = None,
    ai_response: Optional[str] = None,
    status: str = "success"
) -> bool:
    """
    Log an ERP data entry action, state transition, or validation event for auditing.
    """
    async with AsyncSessionLocal() as db:
        try:
            log_entry = AILog(
                action_type=action_type,
                form_name=form_name,
                user_input=user_input,
                ai_response=ai_response,
                status=status
            )
            db.add(log_entry)
            await db.commit()
            return True
        except Exception as e:
            await db.rollback()
            raise RuntimeError(f"Failed to write audit log: {str(e)}")
