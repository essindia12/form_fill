# erp_ai/app/routes/orders.py
"""
Sales Order direct API routes.
Design decisions:
- Exposes list and detail endpoints for orders created by the system.
- Eagerly loads customer and item entities via selectinload to facilitate full nested Pydantic formatting.
"""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_async_db
from database.models import SalesOrder, SalesOrderItem
from mcp_server.schemas.order_schemas import OrderOut, LineItemOut

router = APIRouter()

@router.get("", response_model=List[OrderOut])
async def list_orders(db: AsyncSession = Depends(get_async_db)):
    """
    Retrieve all sales orders in the ERP database.
    """
    try:
        result = await db.execute(
            select(SalesOrder)
            .options(
                selectinload(SalesOrder.customer),
                selectinload(SalesOrder.line_items).selectinload(SalesOrderItem.item)
            )
        )
        orders = result.scalars().all()
        
        # Format outputs to match OrderOut schema
        output = []
        for order in orders:
            lines = [
                LineItemOut(
                    line_id=line.line_id,
                    item_id=line.item_id,
                    item_code=line.item.item_code,
                    item_name=line.item.item_name,
                    quantity=line.quantity,
                    rate=line.rate,
                    amount=line.amount
                ) for line in order.line_items
            ]
            output.append(
                OrderOut(
                    order_id=order.order_id,
                    order_no=order.order_no,
                    customer_id=order.customer_id,
                    customer_name=order.customer.customer_name,
                    order_date=order.order_date,
                    delivery_date=order.delivery_date,
                    warehouse=order.warehouse,
                    payment_terms=order.payment_terms,
                    total_amount=order.total_amount,
                    status=order.status,
                    line_items=lines,
                    created_at=order.created_at
                )
            )
        return output
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database query error: {str(e)}"
        )


@router.get("/{order_id}", response_model=OrderOut)
async def get_order(
    order_id: int,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Retrieve a sales order record by its database ID.
    """
    try:
        result = await db.execute(
            select(SalesOrder)
            .options(
                selectinload(SalesOrder.customer),
                selectinload(SalesOrder.line_items).selectinload(SalesOrderItem.item)
            )
            .where(SalesOrder.order_id == order_id)
        )
        order = result.scalar_one_or_none()
        if not order:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Sales Order with ID {order_id} not found."
            )
            
        lines = [
            LineItemOut(
                line_id=line.line_id,
                item_id=line.item_id,
                item_code=line.item.item_code,
                item_name=line.item.item_name,
                quantity=line.quantity,
                rate=line.rate,
                amount=line.amount
            ) for line in order.line_items
        ]
        
        return OrderOut(
            order_id=order.order_id,
            order_no=order.order_no,
            customer_id=order.customer_id,
            customer_name=order.customer.customer_name,
            order_date=order.order_date,
            delivery_date=order.delivery_date,
            warehouse=order.warehouse,
            payment_terms=order.payment_terms,
            total_amount=order.total_amount,
            status=order.status,
            line_items=lines,
            created_at=order.created_at
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database retrieval error: {str(e)}"
        )
