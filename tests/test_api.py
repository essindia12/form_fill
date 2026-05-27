# erp_ai/tests/test_api.py
"""
Unit tests for FastAPI REST Endpoints.
Design decisions:
- Uses fastapi.testclient.TestClient to call HTTP endpoints.
- Validates the root status, direct customer, item, order listing, and audit logs filter.
"""

import os
import pytest

# Override DATABASE_URL for testing prior to other imports
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_api.db"

from fastapi.testclient import TestClient
from app.main import app
from database.db import async_engine

@pytest.fixture(scope="module", autouse=True)
def clean_api_db():
    """Ensure database file cleanup after test execution."""
    yield
    # Dispose engine connections so that we can delete files on Windows
    import asyncio
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    
    # Run async engine dispose synchronously
    if loop.is_running():
        import abc
        # We can schedule a task or let it run
        async def close_engine():
            await async_engine.dispose()
        # Since loop is running, we can create task
        loop.create_task(close_engine())
    else:
        loop.run_until_complete(async_engine.dispose())
        
    for ext in ["", "-journal", "-shm", "-wal"]:
        path = f"./test_api.db{ext}"
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass


@pytest.fixture(scope="module")
def client():
    """Yield a TestClient running within the lifespan context to trigger DB setup."""
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c


def test_read_root(client):
    """Verify the root status endpoint."""
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "online"
    assert "version" in response.json()


def test_customers_api(client):
    """Verify customer direct REST list, create, and get endpoints."""
    # List Customers
    res = client.get("/customers")
    assert res.status_code == 200
    initial_count = len(res.json())

    # Create Customer
    payload = {
        "customer_name": "API Test Customer",
        "city": "Chennai",
        "state": "Tamil Nadu",
        "phone": "9999988888",
        "email": "api@test.com",
        "gst_number": "33AAAAA1111A1Z1",
        "address": "12 Mount Road",
        "country": "India"
    }
    res_post = client.post("/customers", json=payload)
    assert res_post.status_code == 201
    customer_data = res_post.json()
    assert customer_data["customer_name"] == "API Test Customer"
    customer_code = customer_data["customer_code"]
    assert customer_code
    assert customer_code.startswith("CUST-")

    # List again to verify count
    res_list = client.get("/customers")
    assert len(res_list.json()) == initial_count + 1

    # Get Single Customer
    cust_id = customer_data["customer_id"]
    res_get = client.get(f"/customers/{cust_id}")
    assert res_get.status_code == 200
    assert res_get.json()["customer_name"] == "API Test Customer"


def test_items_api(client):
    """Verify items direct REST list, create, and get endpoints."""
    # List Items
    res = client.get("/items")
    assert res.status_code == 200
    initial_count = len(res.json())

    # Create Item
    payload = {
        "item_name": "API Test Laptop",
        "price": 55000.00,
        "stock_qty": 10,
        "unit": "PCS"
    }
    res_post = client.post("/items", json=payload)
    assert res_post.status_code == 201
    item_data = res_post.json()
    assert item_data["item_name"] == "API Test Laptop"
    assert item_data["price"] == "55000.00"

    # Get Single Item
    item_id = item_data["item_id"]
    res_get = client.get(f"/items/{item_id}")
    assert res_get.status_code == 200


def test_orders_api_empty(client):
    """Verify sales orders retrieval."""
    res = client.get("/orders")
    assert res.status_code == 200
    # Returns a list of orders (might be empty initially if no orders created yet)
    assert isinstance(res.json(), list)


def test_logs_api(client):
    """Verify audit logs listing and validation of filters."""
    res = client.get("/logs")
    assert res.status_code == 200
    assert isinstance(res.json(), list)

    # Validate incorrect date query filter format raises HTTP 400
    res_err = client.get("/logs?date=25-05-2026")
    assert res_err.status_code == 400
    assert "Date query format must be YYYY-MM-DD" in res_err.json()["detail"]
