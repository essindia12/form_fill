# erp_ai/app/routes/items.py
"""
Item direct REST API routes.
Design decisions:
- Exposes standard REST endpoints for item configuration.
- Reuses schemas and auto-generates item codes sequentially as ITEM-XXXX.
- Implements transaction isolation via async DB session dependency.
"""

from typing import List
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_async_db
from database.models import Item
from mcp_server.schemas.item_schemas import ItemCreate, ItemOut

router = APIRouter()

@router.get("", response_model=List[ItemOut])
async def list_items(db: AsyncSession = Depends(get_async_db)):
    """
    Retrieve all product/service items registered in the database.
    """
    try:
        result = await db.execute(select(Item))
        items = result.scalars().all()
        return items
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database query error: {str(e)}"
        )


@router.post("", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
async def create_item(
    item_in: ItemCreate,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Directly register a new product or item in the system.
    """
    try:
        # Generate sequential item code
        result = await db.execute(select(func.max(Item.item_id)))
        max_id = result.scalar() or 0
        next_id = max_id + 1
        item_code = f"ITEM-{next_id:04d}"

        new_item = Item(
            item_code=item_code,
            item_name=item_in.item_name,
            price=item_in.price,
            stock_qty=item_in.stock_qty,
            unit=item_in.unit
        )

        db.add(new_item)
        await db.commit()
        await db.refresh(new_item)
        return new_item
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create item: {str(e)}"
        )


@router.get("/{item_id}", response_model=ItemOut)
async def get_item(
    item_id: int,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Retrieve an item detail record by its database ID.
    """
    try:
        result = await db.execute(select(Item).where(Item.item_id == item_id))
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Item with ID {item_id} not found."
            )
        return item
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database retrieval error: {str(e)}"
        )
