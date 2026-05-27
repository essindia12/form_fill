# erp_ai/app/routes/customers.py
"""
Customer direct REST API routes.
Design decisions:
- Allows administrators to bypass the AI agent and insert or view customer records directly.
- Utilizes the customer_code auto-generation logic inside SQLite transactions.
- Uses AsyncSession dependency for all DB operations.
"""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_async_db
from database.models import Customer
from mcp_server.schemas.customer_schemas import CustomerCreate, CustomerOut

router = APIRouter()

@router.get("", response_model=List[CustomerOut])
async def list_customers(db: AsyncSession = Depends(get_async_db)):
    """
    Retrieve all customer records in the system.
    """
    try:
        result = await db.execute(select(Customer))
        customers = result.scalars().all()
        return customers
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database query error: {str(e)}"
        )


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
async def create_customer(
    customer_in: CustomerCreate,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Directly register a new customer in the ERP system.
    """
    try:
        # Generate next code sequentially
        result = await db.execute(select(func.max(Customer.customer_id)))
        max_id = result.scalar() or 0
        next_id = max_id + 1
        customer_code = f"CUST-{next_id:04d}"

        new_customer = Customer(
            customer_code=customer_code,
            customer_name=customer_in.customer_name,
            gst_number=customer_in.gst_number,
            phone=customer_in.phone,
            email=customer_in.email,
            address=customer_in.address,
            city=customer_in.city,
            state=customer_in.state,
            country=customer_in.country
        )

        db.add(new_customer)
        await db.commit()
        await db.refresh(new_customer)
        return new_customer
    except Exception as e:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to create customer: {str(e)}"
        )


@router.get("/{customer_id}", response_model=CustomerOut)
async def get_customer(
    customer_id: int,
    db: AsyncSession = Depends(get_async_db)
):
    """
    Retrieve a customer record by its database ID.
    """
    try:
        result = await db.execute(select(Customer).where(Customer.customer_id == customer_id))
        customer = result.scalar_one_or_none()
        if not customer:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Customer with ID {customer_id} not found."
            )
        return customer
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database retrieval error: {str(e)}"
        )
