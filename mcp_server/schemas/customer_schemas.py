# erp_ai/mcp_server/schemas/customer_schemas.py
"""
Pydantic v2 schemas for Customer operations.
Design decisions:
- Inherit from Pydantic BaseModel.
- Include Field descriptions so that FastMCP can auto-generate clear API specifications.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, EmailStr

class CustomerCreate(BaseModel):
    customer_name: str = Field(description="The full name of the customer organization or individual.")
    city: str = Field(description="City where the customer is located.")
    state: Optional[str] = Field(None, description="State where the customer is located.")
    phone: Optional[str] = Field(None, description="Contact phone number of the customer.")
    email: Optional[str] = Field(None, description="Contact email address of the customer.")
    gst_number: Optional[str] = Field(None, description="GST (tax registration) number of the customer in India.")
    address: Optional[str] = Field(None, description="Street address details.")
    country: str = Field("India", description="Country of the customer, defaults to India.")


class CustomerOut(BaseModel):
    customer_id: int = Field(description="Unique auto-incrementing identifier.")
    customer_code: str = Field(description="Unique system-generated code (e.g. CUST-0001).")
    customer_name: str = Field(description="The full name of the customer.")
    gst_number: Optional[str] = Field(None, description="GST number of the customer.")
    phone: Optional[str] = Field(None, description="Contact phone number.")
    email: Optional[str] = Field(None, description="Contact email address.")
    address: Optional[str] = Field(None, description="Street address details.")
    city: str = Field(description="City location.")
    state: Optional[str] = Field(None, description="State location.")
    country: str = Field(description="Country of the customer.")
    created_at: datetime = Field(description="Timestamp when the customer record was created.")

    class Config:
        from_attributes = True
