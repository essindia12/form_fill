# erp_ai/mcp_server/tools/item_tools.py
"""
Item and inventory validation database operations exposed as MCP tools.
Design decisions:
- Item code is generated sequentially as ITEM-XXXX.
- Decimal is used for item prices to ensure zero floating-point errors.
- validate_stock is provided to allow the LLM or route to perform inventory check before order placement.
"""

from decimal import Decimal
from typing import List
from sqlalchemy import select, func
from database.db import AsyncSessionLocal
from database.models import Item
from mcp_server.schemas.item_schemas import ItemOut, StockCheckResult

async def create_item(
    item_name: str,
    price: float,
    stock_qty: int = 0,
    unit: str = "PCS"
) -> ItemOut:
    """
    Create a new product or service item in the system.
    """
    async with AsyncSessionLocal() as db:
        try:
            # Generate sequential item code
            result = await db.execute(select(func.max(Item.item_id)))
            max_id = result.scalar() or 0
            next_id = max_id + 1
            item_code = f"ITEM-{next_id:04d}"

            new_item = Item(
                item_code=item_code,
                item_name=item_name,
                price=Decimal(str(price)),
                stock_qty=stock_qty,
                unit=unit
            )
            db.add(new_item)
            await db.commit()
            await db.refresh(new_item)
            return ItemOut.model_validate(new_item)
        except Exception as e:
            await db.rollback()
            raise RuntimeError(f"Failed to create item: {str(e)}")


async def search_item_by_name(name: str) -> List[ItemOut]:
    """
    Search for items by name using case-insensitive substring matching.
    """
    async with AsyncSessionLocal() as db:
        try:
            # 1. Try exact/substring match
            result = await db.execute(
                select(Item).where(Item.item_name.ilike(f"%{name}%"))
            )
            items = result.scalars().all()
            
            # 2. Fallback: if name ends with 's' and no items found, try singular name
            if not items and len(name) > 1 and name.lower().endswith("s"):
                singular = name[:-1]
                result = await db.execute(
                    select(Item).where(Item.item_name.ilike(f"%{singular}%"))
                )
                items = result.scalars().all()
                
            # 3. Fallback: stem/word containment check to handle STT voice fluctuations (e.g. "3 laptop 3" -> "Laptop")
            if not items:
                result = await db.execute(select(Item))
                all_items = result.scalars().all()
                items = []
                name_parts = [w.lower().strip() for w in name.split() if w.strip() and len(w) > 1]
                for item in all_items:
                    item_name_lower = item.item_name.lower()
                    # Check if any part of the query word overlaps with the item name
                    if any(part in item_name_lower or item_name_lower in part for part in name_parts):
                        items.append(item)

            return [ItemOut.model_validate(item) for item in items]
        except Exception as e:
            raise RuntimeError(f"Error searching for items: {str(e)}")


async def get_item_by_id(item_id: int) -> ItemOut:
    """
    Retrieve an item record by its unique database ID.
    """
    async with AsyncSessionLocal() as db:
        try:
            result = await db.execute(
                select(Item).where(Item.item_id == item_id)
            )
            item = result.scalar_one_or_none()
            if not item:
                raise ValueError(f"Item with ID {item_id} not found.")
            return ItemOut.model_validate(item)
        except Exception as e:
            raise RuntimeError(f"Error retrieving item: {str(e)}")


async def validate_stock(item_id: int, requested_qty: int) -> StockCheckResult:
    """
    Check if the requested quantity for an item is available in inventory.
    """
    async with AsyncSessionLocal() as db:
        try:
            result = await db.execute(
                select(Item).where(Item.item_id == item_id)
            )
            item = result.scalar_one_or_none()
            if not item:
                raise ValueError(f"Item with ID {item_id} not found.")
            
            is_available = item.stock_qty >= requested_qty
            return StockCheckResult(
                item_id=item.item_id,
                item_name=item.item_name,
                requested_qty=requested_qty,
                available_qty=item.stock_qty,
                is_available=is_available
            )
        except Exception as e:
            raise RuntimeError(f"Error validating stock: {str(e)}")
