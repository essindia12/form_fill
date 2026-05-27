# erp_ai/app/routes/logs.py
"""
AI Action Logging / Auditing direct API routes.
Design decisions:
- Exposes logs for administrative auditing.
- Provides optional query filters for log date, action status, and action type.
- Compares dates using SQLite-compatible func.date functions.
"""

from typing import List, Optional
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_async_db
from database.models import AILog

router = APIRouter()

class AILogOut(BaseModel):
    log_id: int = Field(description="Database log identifier.")
    session_id: Optional[str] = Field(None, description="UUID string of the chat session.")
    action_type: str = Field(description="Action executed (e.g. create_sales_order).")
    form_name: Optional[str] = Field(None, description="Form context involved.")
    user_input: Optional[str] = Field(None, description="Raw user query.")
    ai_response: Optional[str] = Field(None, description="AI agent response.")
    status: str = Field(description="Execution status (success/error/pending).")
    created_at: datetime = Field(description="Timestamp when the action was logged.")

    class Config:
        from_attributes = True


@router.get("", response_model=List[AILogOut])
async def list_logs(
    log_date: Optional[str] = Query(None, alias="date", description="Filter logs by date (YYYY-MM-DD format)."),
    status_filter: Optional[str] = Query(None, alias="status", description="Filter logs by status (success/error/pending)."),
    action_type: Optional[str] = Query(None, description="Filter logs by action type (e.g. create_customer)."),
    db: AsyncSession = Depends(get_async_db)
):
    """
    Retrieve audit logs of system executions with optional filters.
    """
    try:
        query = select(AILog)

        # Apply filters
        if log_date:
            try:
                # Validate date format
                parsed_date = datetime.strptime(log_date, "%Y-%m-%d").date()
                query = query.where(func.date(AILog.created_at) == parsed_date.strftime("%Y-%m-%d"))
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Date query format must be YYYY-MM-DD."
                )

        if status_filter:
            query = query.where(AILog.status == status_filter)

        if action_type:
            query = query.where(AILog.action_type == action_type)

        # Sort by creation time descending (newest first)
        query = query.order_by(AILog.created_at.desc())

        result = await db.execute(query)
        logs = result.scalars().all()
        return logs
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database query error: {str(e)}"
        )
