# erp_ai/mcp_server/server.py
"""
FastMCP Server Entrypoint for ERP Data Entry.
Design decisions:
- FastMCP is initialized to auto-generate the MCP schemas.
- Wrappers decorate all DB functions to utilize Annotated[] and Field() schemas.
- Supports running in STDIO mode (for local agent subprocess invocation) or SSE mode on a designated port.
"""

import os
from typing import Annotated, List, Optional
from pydantic import Field
from fastmcp import FastMCP

# Import schemas and inputs
from mcp_server.schemas.customer_schemas import CustomerOut
from mcp_server.schemas.item_schemas import ItemOut, StockCheckResult
from mcp_server.schemas.order_schemas import OrderOut, LineItemInput
from mcp_server.tools import customer_tools, item_tools, order_tools, session_tools, audit_tools

# Initialize FastMCP Server
mcp = FastMCP("ERP Data Entry Server")

# =====================================================================
# CUSTOMER TOOLS
# =====================================================================

@mcp.tool()
async def create_customer(
    customer_name: Annotated[str, Field(description="The full name of the customer organization or individual.")],
    city: Annotated[str, Field(description="City where the customer is located.")],
    state: Annotated[Optional[str], Field(description="State where the customer is located.")] = None,
    phone: Annotated[Optional[str], Field(description="Contact phone number of the customer.")] = None,
    email: Annotated[Optional[str], Field(description="Contact email address of the customer.")] = None,
    gst_number: Annotated[Optional[str], Field(description="GST tax registration number of the customer in India.")] = None,
    address: Annotated[Optional[str], Field(description="Street address details of the customer.")] = None,
    country: Annotated[str, Field(description="Country of the customer, defaults to India.")] = "India"
) -> CustomerOut:
    """
    Create a new customer record in the ERP database.
    """
    return await customer_tools.create_customer(
        customer_name=customer_name,
        city=city,
        state=state,
        phone=phone,
        email=email,
        gst_number=gst_number,
        address=address,
        country=country
    )


@mcp.tool()
async def search_customer_by_name(
    name: Annotated[str, Field(description="The name of the customer to search for (case-insensitive substring match).")]
) -> List[CustomerOut]:
    """
    Search for customer records by customer name.
    """
    return await customer_tools.search_customer_by_name(name=name)


@mcp.tool()
async def get_customer_by_id(
    customer_id: Annotated[int, Field(description="Unique database integer ID of the customer.")]
) -> CustomerOut:
    """
    Retrieve a customer record by its database ID.
    """
    return await customer_tools.get_customer_by_id(customer_id=customer_id)


# =====================================================================
# ITEM TOOLS
# =====================================================================

@mcp.tool()
async def search_item_by_name(
    name: Annotated[str, Field(description="The item/product name to search for (case-insensitive substring match).")]
) -> List[ItemOut]:
    """
    Search for items by name.
    """
    return await item_tools.search_item_by_name(name=name)


@mcp.tool()
async def get_item_by_id(
    item_id: Annotated[int, Field(description="Unique database integer ID of the item.")]
) -> ItemOut:
    """
    Retrieve an item by its database ID.
    """
    return await item_tools.get_item_by_id(item_id=item_id)


@mcp.tool()
async def validate_stock(
    item_id: Annotated[int, Field(description="Unique database integer ID of the item.")],
    requested_qty: Annotated[int, Field(description="The quantity of stock requested for verification.")]
) -> StockCheckResult:
    """
    Check if enough quantity is available in stock for a given item.
    """
    return await item_tools.validate_stock(item_id=item_id, requested_qty=requested_qty)


@mcp.tool()
async def create_item(
    item_name: Annotated[str, Field(description="Name or description of the product/item.")],
    price: Annotated[float, Field(description="Unit price of the item.")],
    stock_qty: Annotated[int, Field(description="Initial stock quantity available.")] = 0,
    unit: Annotated[str, Field(description="Unit of measurement, defaults to PCS.")] = "PCS"
) -> ItemOut:
    """
    Create a new product or item in the database.
    """
    return await item_tools.create_item(
        item_name=item_name,
        price=price,
        stock_qty=stock_qty,
        unit=unit
    )


# =====================================================================
# ORDER TOOLS
# =====================================================================

@mcp.tool()
async def create_sales_order(
    customer_id: Annotated[int, Field(description="Unique database ID of the customer.")],
    order_date: Annotated[str, Field(description="Date the order was placed in YYYY-MM-DD format.")],
    delivery_date: Annotated[str, Field(description="Scheduled delivery date in YYYY-MM-DD format.")],
    warehouse: Annotated[str, Field(description="Source shipping warehouse name.")],
    payment_terms: Annotated[str, Field(description="Payment agreement terms (e.g. Net 30).")],
    line_items: Annotated[List[LineItemInput], Field(description="List of ordered items (each item requires item_id and quantity).")]
) -> OrderOut:
    """
    Create a new Sales Order with associated line items.
    """
    return await order_tools.create_sales_order(
        customer_id=customer_id,
        order_date=order_date,
        delivery_date=delivery_date,
        warehouse=warehouse,
        payment_terms=payment_terms,
        line_items=line_items
    )


@mcp.tool()
async def get_order_by_id(
    order_id: Annotated[int, Field(description="Unique database integer ID of the sales order.")]
) -> OrderOut:
    """
    Retrieve a Sales Order detail record by its database ID.
    """
    return await order_tools.get_order_by_id(order_id=order_id)


@mcp.tool()
async def search_orders_by_customer(
    customer_id: Annotated[int, Field(description="Unique database integer ID of the customer.")]
) -> List[OrderOut]:
    """
    Retrieve all Sales Orders associated with a customer.
    """
    return await order_tools.search_orders_by_customer(customer_id=customer_id)


# =====================================================================
# SESSION TOOLS
# =====================================================================

@mcp.tool()
async def save_conversation_context(
    session_id: Annotated[str, Field(description="Unique conversation session UUID string.")],
    context: Annotated[dict, Field(description="JSON-compatible dictionary storing current multi-turn context (intent, entities, etc.).")]
) -> bool:
    """
    Save current context state dictionary for a multi-turn conversation session.
    """
    return await session_tools.save_conversation_context(session_id=session_id, context=context)


@mcp.tool()
async def load_conversation_context(
    session_id: Annotated[str, Field(description="Unique conversation session UUID string.")]
) -> dict:
    """
    Load the saved state context dictionary for a multi-turn conversation session.
    """
    return await session_tools.load_conversation_context(session_id=session_id)


# =====================================================================
# AUDIT TOOLS
# =====================================================================

@mcp.tool()
async def log_action(
    action_type: Annotated[str, Field(description="Action/intent executed (e.g. create_sales_order).")],
    form_name: Annotated[Optional[str], Field(description="The context or form name (e.g. create_sales_order).")] = None,
    user_input: Annotated[Optional[str], Field(description="Raw user query.")] = None,
    ai_response: Annotated[Optional[str], Field(description="AI reply given to the user.")] = None,
    status: Annotated[str, Field(description="Success/error execution status.")] = "success"
) -> bool:
    """
    Write a log audit entry tracing the AI's execution output.
    """
    return await audit_tools.log_action(
        action_type=action_type,
        form_name=form_name,
        user_input=user_input,
        ai_response=ai_response,
        status=status
    )


# =====================================================================
# RUNNER
# =====================================================================

if __name__ == "__main__":
    mode = os.getenv("MCP_SERVER_MODE", "stdio").lower()
    if mode == "sse":
        port = int(os.getenv("MCP_SERVER_PORT", "8001"))
        print(f"Starting FastMCP server in SSE mode on port {port}...")
        mcp.run(transport="sse", host="0.0.0.0", port=port)
    else:
        print("Starting FastMCP server in stdio mode...")
        mcp.run(transport="stdio")
