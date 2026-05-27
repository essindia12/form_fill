# erp_ai/mcp_server/schemas/order_schemas.py
"""
Pydantic v2 schemas for Sales Order operations.
Design decisions:
- LineItemInput represents a simple item selection with quantities.
- OrderOut includes full detailed structures of the order and its lines.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field

class LineItemInput(BaseModel):
    item_id: int = Field(description="Database ID of the item to add.")
    quantity: int = Field(description="Quantity to order.")


class LineItemOut(BaseModel):
    line_id: int = Field(description="Line item database identifier.")
    item_id: int = Field(description="Database ID of the item.")
    item_code: str = Field(description="System code of the item.")
    item_name: str = Field(description="Name of the item.")
    quantity: int = Field(description="Ordered quantity.")
    rate: Decimal = Field(description="Snapshot price of the item at the time of order.")
    amount: Decimal = Field(description="Line total calculated as quantity * rate.")

    class Config:
        from_attributes = True


class OrderOut(BaseModel):
    order_id: int = Field(description="Database ID of the sales order.")
    order_no: str = Field(description="System-generated unique order code (e.g. SO-2025-0001).")
    customer_id: int = Field(description="Database ID of the customer.")
    customer_name: str = Field(description="Name of the customer organization/individual.")
    order_date: date = Field(description="Date the order was placed.")
    delivery_date: date = Field(description="Scheduled delivery date.")
    warehouse: str = Field(description="Shipping warehouse location.")
    payment_terms: Optional[str] = Field(None, description="Terms of payment (e.g. Net 30).")
    total_amount: Decimal = Field(description="Total order value.")
    status: str = Field(description="Status of order (e.g. draft, confirmed).")
    line_items: List[LineItemOut] = Field(default=[], description="List of items in the order.")
    created_at: datetime = Field(description="Timestamp when order record was created.")

    class Config:
        from_attributes = True
