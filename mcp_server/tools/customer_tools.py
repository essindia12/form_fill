# erp_ai/mcp_server/tools/customer_tools.py
"""
Customer management database operations exposed as MCP tools.
Design decisions:
- Tools are async functions utilizing AsyncSessionLocal.
- Customer codes are generated as CUST-XXXX where XXXX is the next sequential integer based on max ID.
- Schema translation from SQLAlchemy models to Pydantic objects is performed before returning.
"""

from typing import List, Optional
from sqlalchemy import select, func
from database.db import AsyncSessionLocal
from database.models import Customer
from mcp_server.schemas.customer_schemas import CustomerOut

async def create_customer(
    customer_name: str,
    city: str,
    state: Optional[str] = None,
    phone: Optional[str] = None,
    email: Optional[str] = None,
    gst_number: Optional[str] = None,
    address: Optional[str] = None,
    country: str = "India"
) -> CustomerOut:
    """
    Create a new customer in the ERP database.
    """
    async with AsyncSessionLocal() as db:
        try:
            # Generate customer_code based on maximum ID
            result = await db.execute(select(func.max(Customer.customer_id)))
            max_id = result.scalar() or 0
            next_id = max_id + 1
            customer_code = f"CUST-{next_id:04d}"

            new_customer = Customer(
                customer_code=customer_code,
                customer_name=customer_name,
                gst_number=gst_number,
                phone=phone,
                email=email,
                address=address,
                city=city,
                state=state,
                country=country
            )
            db.add(new_customer)
            await db.commit()
            await db.refresh(new_customer)
            return CustomerOut.model_validate(new_customer)
        except Exception as e:
            await db.rollback()
            raise RuntimeError(f"Failed to create customer: {str(e)}")


async def search_customer_by_name(name: str) -> List[CustomerOut]:
    """
    Search for customers by name using case-insensitive substring matching.
    """
    async with AsyncSessionLocal() as db:
        try:
            # 1. Try exact/substring match
            result = await db.execute(
                select(Customer).where(Customer.customer_name.ilike(f"%{name}%"))
            )
            customers = result.scalars().all()
            
            # 2. Fallback: Word containment and fuzzy prefixes (helpful for STT noise like "pre enterprise" -> "Priya Enterprises")
            if not customers:
                result = await db.execute(select(Customer))
                all_customers = result.scalars().all()
                customers = []
                
                # Check for overlap in key phonetic blocks
                name_words = [w.lower().strip() for w in name.replace(",", " ").replace(".", " ").split() if w.strip() and len(w) > 2]
                for cust in all_customers:
                    cust_name_lower = cust.customer_name.lower()
                    cust_words = [w.lower().strip() for w in cust_name_lower.split() if w.strip() and len(w) > 2]
                    
                    if name.lower() in cust_name_lower or cust_name_lower in name.lower():
                        customers.append(cust)
                        continue
                        
                    # Match if prefix or stems align
                    matched = False
                    for w1 in name_words:
                        for w2 in cust_words:
                            # If first 3 chars match, e.g. "pri" / "pri" (Priya / pre) or "ent" / "ent" (enterprise / enterprises)
                            if w1.startswith(w2[:3]) or w2.startswith(w1[:3]):
                                matched = True
                                break
                        if matched:
                            break
                    if matched:
                        customers.append(cust)
                        
            # Remove duplicate results while preserving order
            seen = set()
            unique_customers = []
            for c in customers:
                if c.customer_id not in seen:
                    seen.add(c.customer_id)
                    unique_customers.append(c)
                    
            return [CustomerOut.model_validate(c) for c in unique_customers]
        except Exception as e:
            raise RuntimeError(f"Error searching for customer: {str(e)}")


async def get_customer_by_id(customer_id: int) -> CustomerOut:
    """
    Retrieve a customer record by its unique database ID.
    """
    async with AsyncSessionLocal() as db:
        try:
            result = await db.execute(
                select(Customer).where(Customer.customer_id == customer_id)
            )
            customer = result.scalar_one_or_none()
            if not customer:
                raise ValueError(f"Customer with ID {customer_id} not found.")
            return CustomerOut.model_validate(customer)
        except Exception as e:
            raise RuntimeError(f"Error retrieving customer: {str(e)}")
