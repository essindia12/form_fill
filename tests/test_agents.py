# erp_ai/tests/test_agents.py
"""
Unit tests for LangGraph Agent State Machine.
Design decisions:
- Mocks the LLM calls using a shared autouse fixture that patches get_llm across all node modules.
- Sets mock keys in os.environ to bypass key checks.
- Verifies graph transitions: intent classification -> entity extraction -> validation.
- Validates the follow-up logic when fields are missing.
- Validates the confirmation logic when all required fields are present.
"""

import os
import pytest
from unittest.mock import AsyncMock, patch
from langchain_core.messages import HumanMessage, AIMessage

# Override DATABASE_URL for testing
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_agents.db"
# Provide dummy keys to satisfy validation checks
os.environ["GEMINI_API_KEY"] = "mock-key"

import pytest_asyncio
from agents.graph import graph
from database.models import Base
from database.db import async_engine

@pytest_asyncio.fixture(scope="module", autouse=True)
async def init_db():
    """Ensure database schema is created for test execution steps."""
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    
    await async_engine.dispose()
    for ext in ["", "-journal", "-shm", "-wal"]:
        path = f"./test_agents.db{ext}"
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception:
                pass


@pytest.fixture(autouse=True)
def mock_get_llm_fixture():
    """Fixture to automatically mock get_llm across all agent nodes for each test."""
    from unittest.mock import MagicMock
    mock_llm = AsyncMock()
    mock_llm.bind_tools = MagicMock(return_value=mock_llm)
    
    p1 = patch("agents.nodes.intent_node.get_llm", return_value=mock_llm)
    p2 = patch("agents.nodes.extraction_node.get_llm", return_value=mock_llm)
    p3 = patch("agents.nodes.followup_node.get_llm", return_value=mock_llm)
    p4 = patch("agents.nodes.confirmation_node.get_llm", return_value=mock_llm)
    p5 = patch("agents.nodes.execution_node.get_llm", return_value=mock_llm)
    p6 = patch("agents.nodes.general_node.get_llm", return_value=mock_llm)
    
    p1.start()
    p2.start()
    p3.start()
    p4.start()
    p5.start()
    p6.start()
    
    yield mock_llm
    
    p1.stop()
    p2.stop()
    p3.stop()
    p4.stop()
    p5.stop()
    p6.stop()


@pytest.mark.asyncio
async def test_agent_missing_fields_followup(mock_get_llm_fixture):
    """Test that the agent correctly identifies missing fields and triggers a followup."""
    mock_llm = mock_get_llm_fixture

    # Turn 1 LLM response mockings:
    # 1. intent classification response
    intent_response = AIMessage(content='{"intent": "create_sales_order"}')
    # 2. entity extraction response
    extraction_response = AIMessage(
        content='{"extracted_entities": {"customer_name": "Raj Traders", "items": [{"name": "laptop", "qty": 2}]}}'
    )
    # 3. followup question generation response
    followup_response = AIMessage(
        content="Please provide the warehouse location, payment terms, and delivery date."
    )

    mock_llm.ainvoke.side_effect = [
        intent_response,
        extraction_response,
        followup_response
    ]

    # Input state for Turn 1
    initial_state = {
        "messages": [HumanMessage(content="Create sales order for Raj Traders, 2 laptops")],
        "session_id": "test_session_1",
        "intent": None,
        "extracted_entities": {},
        "missing_fields": [],
        "confirmation_pending": False,
        "confirmed": False,
        "tool_results": {},
        "error": None
    }

    # Run the graph
    result = await graph.ainvoke(initial_state)

    # Assertions
    assert result["intent"] == "create_sales_order"
    assert result["extracted_entities"]["customer_name"] == "Raj Traders"
    assert "warehouse" in result["missing_fields"]
    assert "payment_terms" in result["missing_fields"]
    assert "delivery_date" in result["missing_fields"]
    
    assert result["confirmation_pending"] is False
    assert result["confirmed"] is False
    
    assert len(result["messages"]) == 2
    assert result["messages"][-1].content == "Please provide the warehouse location, payment terms, and delivery date."


@pytest.mark.asyncio
async def test_agent_confirmation_prompt(mock_get_llm_fixture):
    """Test that when all fields are present, the agent prompts for confirmation."""
    mock_llm = mock_get_llm_fixture

    # Turn 2 LLM response mockings:
    # 1. intent classification (remains create_sales_order)
    intent_response = AIMessage(content='{"intent": "create_sales_order"}')
    # 2. entity extraction (merges new values)
    extraction_response = AIMessage(
        content='{"extracted_entities": {"customer_name": "Raj Traders", "items": [{"name": "laptop", "qty": 2}], "warehouse": "Delhi", "payment_terms": "Net 30", "delivery_date": "2026-05-26"}}'
    )
    # 3. confirmation prompt generation
    confirmation_msg = "Please confirm the Sales Order details: Customer: Raj Traders, Warehouse: Delhi, Payment: Net 30, Delivery: 2026-05-26, Items: 2x Laptop. Confirm? (yes/no)"
    confirmation_response = AIMessage(content=confirmation_msg)

    mock_llm.ainvoke.side_effect = [
        intent_response,
        extraction_response,
        confirmation_response
    ]

    # Input state for Turn 2 (with prior entities populated)
    state = {
        "messages": [
            HumanMessage(content="Create sales order for Raj Traders, 2 laptops"),
            AIMessage(content="Please provide the warehouse location, payment terms, and delivery date."),
            HumanMessage(content="Delhi warehouse, payment net 30, deliver tomorrow")
        ],
        "session_id": "test_session_1",
        "intent": "create_sales_order",
        "extracted_entities": {
            "customer_name": "Raj Traders",
            "items": [{"name": "laptop", "qty": 2}]
        },
        "missing_fields": ["warehouse", "payment_terms", "delivery_date"],
        "confirmation_pending": False,
        "confirmed": False,
        "tool_results": {},
        "error": None
    }

    # Run the graph
    result = await graph.ainvoke(state)

    # Assertions
    assert result["intent"] == "create_sales_order"
    assert len(result["missing_fields"]) == 0
    assert result["confirmation_pending"] is True
    assert result["confirmed"] is False
    assert result["messages"][-1].content == confirmation_msg


@pytest.mark.asyncio
async def test_agent_general_query(mock_get_llm_fixture):
    """Test that a general query or greeting routes to general_node and executes successfully."""
    mock_llm = mock_get_llm_fixture

    # Mock responses:
    # 1. intent classification (general)
    intent_response = AIMessage(content='{"intent": "general"}')
    # 2. general reply
    general_reply = AIMessage(content="Hello! I am your ERP assistant. How can I help you today?")

    mock_llm.ainvoke.side_effect = [
        intent_response,
        general_reply
    ]

    initial_state = {
        "messages": [HumanMessage(content="Hello assistant")],
        "session_id": "test_session_general",
        "intent": None,
        "extracted_entities": {},
        "missing_fields": [],
        "confirmation_pending": False,
        "confirmed": False,
        "tool_results": {},
        "error": None
    }

    # Run the graph
    result = await graph.ainvoke(initial_state)

    # Assertions
    assert result["intent"] is None  # Resets state
    assert len(result["missing_fields"]) == 0
    assert result["confirmation_pending"] is False
    assert result["messages"][-1].content == "Hello! I am your ERP assistant. How can I help you today?"
