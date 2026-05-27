# erp_ai/mcp_server/tools/order_tools.py
"""
Sales Order database operations exposed as MCP tools.
Design decisions:
- Generates sequential order numbers scoped by the order's year (e.g., SO-2026-0001).
- Validates item existence and fetches prices directly from the database to compute amounts.
- Performs stock deduction upon order creation.
- Uses selectinload to eagerly load related Customer and Item entities to support the async serialization lifecycle.
"""

import datetime
from decimal import Decimal
from typing import List, Union
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from database.db import AsyncSessionLocal
from database.models import SalesOrder, SalesOrderItem, Customer, Item
from mcp_server.schemas.order_schemas import OrderOut, LineItemInput, LineItemOut

async def create_sales_order(
    customer_id: int,
    order_date: Union[str, datetime.date],
    delivery_date: Union[str, datetime.date],
    warehouse: str,
    payment_terms: str,
    line_items: List[LineItemInput]
) -> OrderOut:
    """
    Create a new Sales Order in the ERP database.
    """
    # Parse dates if they are passed as strings
    if isinstance(order_date, str):
        order_date_obj = datetime.datetime.strptime(order_date, "%Y-%m-%d").date()
    else:
        order_date_obj = order_date

    if isinstance(delivery_date, str):
        delivery_date_obj = datetime.datetime.strptime(delivery_date, "%Y-%m-%d").date()
    else:
        delivery_date_obj = delivery_date

    async with AsyncSessionLocal() as db:
        try:
            # 1. Verify customer exists
            cust_res = await db.execute(select(Customer).where(Customer.customer_id == customer_id))
            customer = cust_res.scalar_one_or_none()
            if not customer:
                raise ValueError(f"Customer with ID {customer_id} not found.")

            # 2. Generate unique order_no SO-YYYY-XXXX
            year = order_date_obj.year
            prefix = f"SO-{year}-"
            res = await db.execute(
                select(func.max(SalesOrder.order_no)).where(SalesOrder.order_no.like(f"{prefix}%"))
            )
            max_order_no = res.scalar()
            if max_order_no:
                try:
                    seq = int(max_order_no.split("-")[-1])
                except ValueError:
                    seq = 0
            else:
                seq = 0
            next_seq = seq + 1
            order_no = f"{prefix}{next_seq:04d}"

            # 3. Create line items and calculate total amount
            db_line_items = []
            total_amount = Decimal("0.00")

            # Check and process each line item
            for item_input in line_items:
                # Fetch item
                item_res = await db.execute(select(Item).where(Item.item_id == item_input.item_id))
                item = item_res.scalar_one_or_none()
                if not item:
                    raise ValueError(f"Item with ID {item_input.item_id} not found.")
                
                # Check and deduct stock
                if item.stock_qty < item_input.quantity:
                    raise ValueError(
                        f"Insufficient stock for item {item.item_name} ({item.item_code}). "
                        f"Requested: {item_input.quantity}, Available: {item.stock_qty}"
                    )
                item.stock_qty -= item_input.quantity
                
                rate = item.price
                amount = Decimal(str(item_input.quantity)) * rate
                total_amount += amount

                db_line_item = SalesOrderItem(
                    item_id=item.item_id,
                    quantity=item_input.quantity,
                    rate=rate,
                    amount=amount
                )
                db_line_items.append(db_line_item)

            # 4. Create the SalesOrder instance
            new_order = SalesOrder(
                order_no=order_no,
                customer_id=customer_id,
                order_date=order_date_obj,
                delivery_date=delivery_date_obj,
                warehouse=warehouse,
                payment_terms=payment_terms,
                total_amount=total_amount,
                status="draft"
            )
            
            # Associate lines
            new_order.line_items = db_line_items
            db.add(new_order)
            
            # Commit the transaction
            await db.commit()
            
            # 5. Reload the order with eager relationships for output validation
            res = await db.execute(
                select(SalesOrder)
                .options(
                    selectinload(SalesOrder.customer),
                    selectinload(SalesOrder.line_items).selectinload(SalesOrderItem.item)
                )
                .where(SalesOrder.order_id == new_order.order_id)
            )
            order_loaded = res.scalar_one()

            # Assemble response
            lines_out = []
            for line in order_loaded.line_items:
                lines_out.append(
                    LineItemOut(
                        line_id=line.line_id,
                        item_id=line.item_id,
                        item_code=line.item.item_code,
                        item_name=line.item.item_name,
                        quantity=line.quantity,
                        rate=line.rate,
                        amount=line.amount
                    )
                )

            return OrderOut(
                order_id=order_loaded.order_id,
                order_no=order_loaded.order_no,
                customer_id=order_loaded.customer_id,
                customer_name=order_loaded.customer.customer_name,
                order_date=order_loaded.order_date,
                delivery_date=order_loaded.delivery_date,
                warehouse=order_loaded.warehouse,
                payment_terms=order_loaded.payment_terms,
                total_amount=order_loaded.total_amount,
                status=order_loaded.status,
                line_items=lines_out,
                created_at=order_loaded.created_at
            )

        except Exception as e:
            await db.rollback()
            raise RuntimeError(f"Failed to create sales order: {str(e)}")


async def get_order_by_id(order_id: int) -> OrderOut:
    """
    Retrieve a Sales Order by its database ID.
    """
    async with AsyncSessionLocal() as db:
        try:
            res = await db.execute(
                select(SalesOrder)
                .options(
                    selectinload(SalesOrder.customer),
                    selectinload(SalesOrder.line_items).selectinload(SalesOrderItem.item)
                )
                .where(SalesOrder.order_id == order_id)
            )
            order = res.scalar_one_or_none()
            if not order:
                raise ValueError(f"Sales Order with ID {order_id} not found.")

            lines_out = [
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
                line_items=lines_out,
                created_at=order.created_at
            )
        except Exception as e:
            raise RuntimeError(f"Error retrieving sales order: {str(e)}")


async def search_orders_by_customer(customer_id: int) -> List[OrderOut]:
    """
    Search for all Sales Orders belonging to a specific customer ID.
    """
    async with AsyncSessionLocal() as db:
        try:
            res = await db.execute(
                select(SalesOrder)
                .options(
                    selectinload(SalesOrder.customer),
                    selectinload(SalesOrder.line_items).selectinload(SalesOrderItem.item)
                )
                .where(SalesOrder.customer_id == customer_id)
            )
            orders = res.scalars().all()
            
            output = []
            for order in orders:
                lines_out = [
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
                        line_items=lines_out,
                        created_at=order.created_at
                    )
                )
            return output
        except Exception as e:
            raise RuntimeError(f"Error searching sales orders: {str(e)}")
