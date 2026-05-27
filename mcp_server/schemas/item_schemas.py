# erp_ai/mcp_server/schemas/item_schemas.py
"""
Pydantic v2 schemas for Item and Stock validation operations.
Design decisions:
- Decimal (or float) is used for item prices to preserve currency precision.
- StockCheckResult provides structured feedback on whether inventory is sufficient.
"""

from datetime import datetime
from decimal import Decimal
from typing import Optional
from pydantic import BaseModel, Field

class ItemCreate(BaseModel):
    item_name: str = Field(description="Name/description of the item.")
    price: Decimal = Field(description="Unit price of the item.")
    stock_qty: int = Field(0, description="Available stock quantity, defaults to 0.")
    unit: str = Field("PCS", description="Unit of measurement (e.g. PCS, BOX, KGS), defaults to PCS.")


class ItemOut(BaseModel):
    item_id: int = Field(description="Unique identifier of the item.")
    item_code: str = Field(description="System-generated item code (e.g. ITEM-0001).")
    item_name: str = Field(description="Name/description of the item.")
    price: Decimal = Field(description="Unit price.")
    stock_qty: int = Field(description="Available stock quantity.")
    unit: str = Field(description="Unit of measurement.")
    created_at: datetime = Field(description="Timestamp when item was created.")

    class Config:
        from_attributes = True


class StockCheckResult(BaseModel):
    item_id: int = Field(description="Identifier of the checked item.")
    item_name: str = Field(description="Name of the checked item.")
    requested_qty: int = Field(description="The quantity requested in the order.")
    available_qty: int = Field(description="The actual quantity available in stock.")
    is_available: bool = Field(description="True if available stock satisfies or exceeds the requested quantity.")
