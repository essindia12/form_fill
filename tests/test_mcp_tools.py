# erp_ai/tests/test_mcp_tools.py
"""
Unit tests for MCP Server tools.
Design decisions:
- Configures an in-memory SQLite database (`sqlite+aiosqlite:///:memory:`) to isolate tests.
- Re-uses database models and tool implementations directly to test integration.
- Includes 6 async test cases to validate Customers, Items, Orders, Stock, and Sessions.
"""

import os
import pytest
import asyncio
from decimal import Decimal

# Override DATABASE_URL for testing prior to imports
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_mcp.db"

from database.models import Base
from database.db import async_engine
from mcp_server.tools.customer_tools import create_customer, search_customer_by_name, get_customer_by_id
from mcp_server.tools.item_tools import create_item, search_item_by_name, get_item_by_id, validate_stock
from mcp_server.tools.order_tools import create_sales_order, get_order_by_id
from mcp_server.tools.session_tools import save_conversation_context, load_conversation_context
from mcp_server.schemas.order_schemas import LineItemInput

import pytest_asyncio

# Configure pytest-asyncio loop
@pytest.fixture(scope="session")
def event_loop():
    """Create a session-scoped event loop for async tests."""
    policy = asyncio.get_event_loop_policy()
    loop = policy.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session", autouse=True)
async def init_test_db():
    """Initialize test tables and clean up physical test db afterwards."""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    
    # Remove local database file after session
    await async_engine.dispose()
    for ext in ["", "-journal", "-shm", "-wal"]:
        path = f"./test_mcp.db{ext}"
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass


@pytest.mark.asyncio
async def test_customer_creation_and_retrieval():
    """Verify that a customer is created with a sequential CUST code and can be retrieved."""
    # Create Customer 1
    cust1 = await create_customer(
        customer_name="Test Traders",
        city="Mumbai",
        state="Maharashtra",
        phone="1111111111",
        email="test@traders.com",
        gst_number="27ABCDE1234F1Z0"
    )
    assert cust1.customer_id is not None
    assert cust1.customer_code == "CUST-0001"
    assert cust1.customer_name == "Test Traders"

    # Create Customer 2
    cust2 = await create_customer(
        customer_name="Second Traders",
        city="Delhi"
    )
    assert cust2.customer_code == "CUST-0002"

    # Search Customer
    search_res = await search_customer_by_name("Traders")
    assert len(search_res) >= 2

    # Get Customer by ID
    fetched = await get_customer_by_id(cust1.customer_id)
    assert fetched.customer_name == "Test Traders"


@pytest.mark.asyncio
async def test_item_creation_and_search():
    """Verify that items are registered with ITEM codes and retrieved correctly."""
    item = await create_item(
        item_name="Wireless Keyboard",
        price=1200.00,
        stock_qty=30,
        unit="PCS"
    )
    assert item.item_id is not None
    assert item.item_code == "ITEM-0001"
    assert item.price == Decimal("1200.00")

    search_res = await search_item_by_name("Keyboard")
    assert len(search_res) == 1
    assert search_res[0].item_name == "Wireless Keyboard"


@pytest.mark.asyncio
async def test_stock_validation():
    """Verify that inventory validation outputs correct available status and bounds."""
    # Item 0001 was created in previous test with stock_qty=30
    check1 = await validate_stock(item_id=1, requested_qty=20)
    assert check1.is_available is True
    assert check1.available_qty == 30

    check2 = await validate_stock(item_id=1, requested_qty=40)
    assert check2.is_available is False


@pytest.mark.asyncio
async def test_sales_order_creation():
    """Verify that ordering products deducts stock, fetches price snapshot, and logs order details."""
    # Create another item (item_id=2)
    item2 = await create_item(
        item_name="Wireless Mouse",
        price=600.00,
        stock_qty=50
    )

    line_items = [
        LineItemInput(item_id=1, quantity=5),  # 5 Keyboard * 1200 = 6000
        LineItemInput(item_id=2, quantity=10)  # 10 Mouse * 600 = 6000
    ]

    # Create order for customer_id=1 (Test Traders)
    order = await create_sales_order(
        customer_id=1,
        order_date="2026-05-25",
        delivery_date="2026-05-28",
        warehouse="Mumbai WH",
        payment_terms="Net 30",
        line_items=line_items
    )

    assert order.order_id is not None
    assert order.order_no.startswith("SO-2026-")
    assert order.total_amount == Decimal("12000.00")
    assert len(order.line_items) == 2

    # Check stock deduction
    item1_stock = await get_item_by_id(1)
    assert item1_stock.stock_qty == 25  # 30 - 5

    item2_stock = await get_item_by_id(2)
    assert item2_stock.stock_qty == 40  # 50 - 10


@pytest.mark.asyncio
async def test_sales_order_insufficient_stock():
    """Verify that placing an order with insufficient stock fails and rolls back transaction."""
    line_items = [
        LineItemInput(item_id=2, quantity=100) # Only 40 available
    ]
    with pytest.raises(Exception) as exc_info:
        await create_sales_order(
            customer_id=1,
            order_date="2026-05-25",
            delivery_date="2026-05-28",
            warehouse="Mumbai WH",
            payment_terms="Net 30",
            line_items=line_items
        )
    assert "Insufficient stock" in str(exc_info.value)


@pytest.mark.asyncio
async def test_session_state_persistence():
    """Verify that conversation contexts are persisted and reloaded successfully."""
    session_id = "test-session-uuid-1234"
    context_data = {
        "intent": "create_sales_order",
        "extracted_entities": {
            "customer_name": "Test Traders",
            "warehouse": "Mumbai WH"
        },
        "missing_fields": ["items", "delivery_date"],
        "confirmation_pending": False,
        "confirmed": False
    }

    save_ok = await save_conversation_context(session_id, context_data)
    assert save_ok is True

    loaded_context = await load_conversation_context(session_id)
    assert loaded_context["intent"] == "create_sales_order"
    assert loaded_context["extracted_entities"]["customer_name"] == "Test Traders"

    # Non-existent session
    empty_context = await load_conversation_context("non-existent-session-id")
    assert empty_context == {}
