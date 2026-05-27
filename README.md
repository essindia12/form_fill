# ERP AI Data Entry System

A production-grade, AI-powered ERP data entry assistant system built using:
- **FastAPI**: Handles Server-Sent Events (SSE) streaming chat and admin REST resource routes.
- **LangGraph**: Orchestrates conversation intent, extraction, validation, and execution states.
- **Model Context Protocol (MCP)**: Exposes database operations exclusively through a FastMCP server to decouple LLM reasoning from raw code execution.
- **SQLAlchemy + SQLite**: Provides ORM mappings and a local transactional relational backend.
- **Gemini 2.5 Flash**: Orchestrates entity extraction and tool-calling flows (fallback to Claude 3.5 Sonnet supported).

---

## System Architecture

The AI Agent never writes raw SQL queries. Database changes are completely sandboxed behind the FastMCP Tool Server.

```
                  ┌────────────────────────┐
                  │      User Client       │
                  └───────────┬────────────┘
                              │ SSE Chat / HTTP REST
                              ▼
                  ┌────────────────────────┐
                  │      FastAPI App       │
                  │     (app/main.py)      │
                  └───────────┬────────────┘
                              │ graph.ainvoke()
                              ▼
                  ┌────────────────────────┐
                  │    LangGraph Agent     │
                  │   (agents/graph.py)    │
                  └───────────┬────────────┘
                              │ MCP Session Connection
                              ▼
                  ┌────────────────────────┐
                  │    MCP Tool Server     │
                  │ (mcp_server/server.py) │
                  └───────────┬────────────┘
                              │ SQLAlchemy ORM
                              ▼
                  ┌────────────────────────┐
                  │    SQLite Database     │
                  │       (erp.db)         │
                  └────────────────────────┘
```

---

## Project Structure

```
erp_ai/
├── .env.example              # Environment variables template
├── .gitignore                # Ignoring virtualenv, databases, and logs
├── requirements.txt          # Python dependencies
├── Dockerfile                # Container description
├── docker-compose.yml        # Multi-service setup (fastapi + mcp_server)
├── README.md                 # Setup and run instructions
│
├── app/
│   ├── main.py               # FastAPI application setup
│   ├── config.py             # Pydantic Settings config loader
│   ├── dependencies.py       # DI DB session accessors
│   └── routes/
│       ├── chat.py           # SSE /chat and session history retrieval
│       ├── customers.py      # /customers REST list/create
│       ├── items.py          # /items REST list/create
│       └── orders.py         # /orders REST list/retrieve
│       └── logs.py           # /logs audit logs filtering
│
├── agents/
│   ├── graph.py              # LangGraph state machine orchestrator
│   ├── required_fields.py    # Declarative intent validation fields
│   ├── prompts/
│   │   ├── intent_prompt.py
│   │   ├── extraction_prompt.py
│   │   └── confirmation_prompt.py
│   └── nodes/
│       ├── intent_node.py       # Intent classification and confirmation interceptor
│       ├── extraction_node.py   # Merges raw inputs into state entities
│       ├── validation_node.py   # Audits missing properties
│       ├── followup_node.py     # LLM conversational followup requester
│       ├── confirmation_node.py # Summarizes and holds transaction for approval
│       ├── execution_node.py    # Connects to MCP and drives tool-calling loop
│       └── error_node.py        # Graceful database failure recovery
│
├── mcp_server/
│   ├── server.py             # FastMCP server (wraps tools and runs stdio/sse)
│   ├── tools/
│   │   ├── customer_tools.py # Customer db queries
│   │   ├── item_tools.py     # Item and stock db queries
│   │   ├── order_tools.py    # Sales order compiling & stock deduction
│   │   ├── session_tools.py  # Conversational turn persistence
│   │   └── audit_tools.py    # Audit logging table writers
│   └── schemas/
│       ├── customer_schemas.py
│       ├── item_schemas.py
│       └── order_schemas.py
│
├── database/
│   ├── db.py                 # Engine and SessionLocal setups
│   ├── models.py             # SQLAlchemy schemas
│   └── init_db.py            # SQLite schema initialization and seeder
│
└── tests/
    └── test_mcp_tools.py    # Pytest suite running in-memory checks
```

---

## Installation & Setup

### 1. Prerequisite Configuration
Ensure Python 3.12 is installed. Create a virtual environment and activate it:
```bash
python -m venv venv
# On Windows
venv\Scripts\activate
# On Unix/macOS
source venv/bin/activate
```

Install the dependencies:
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Keys
Copy `.env.example` to `.env` and fill in your keys:
```bash
cp .env.example .env
```
Provide your `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) to run Gemini 2.5 Flash. If you want to use Anthropic's Claude instead, provide `ANTHROPIC_API_KEY` (the agent dynamically switches to Claude if Gemini's key is absent).

### 3. Initialize the Database
Bootstrapping and seeding the database happens automatically when the FastAPI app starts up. However, you can trigger a clean database reset and seed at any time by running:
```bash
python database/init_db.py
```
This drops any existing tables and seeds standard items (Laptop, Keyboard, Monitor, Mouse) and a default customer (Raj Traders).

---

## How to Run

### Run Local Development (FastAPI + Standalone MCP in stdio Mode)
In local stdio mode, the FastAPI backend launches the MCP server dynamically as a background subprocess. This requires only a single terminal command:
```bash
# Verify .env has MCP_SERVER_MODE=stdio
uvicorn app.main:app --reload --port 8000
```

### Run Standalone MCP Server in SSE Mode
If you prefer running the MCP server as a network service (e.g. for multiple clients or remote calls):
1. In terminal 1, run the MCP server:
   ```bash
   # Set environment to SSE
   $env:MCP_SERVER_MODE="sse"    # PowerShell
   # OR export MCP_SERVER_MODE=sse (bash)
   python mcp_server/server.py
   ```
   This boots FastMCP in SSE mode on port `8001`.
2. In terminal 2, launch the FastAPI app:
   ```bash
   # Ensure .env or env has MCP_SERVER_MODE=sse and MCP_SERVER_URL=http://localhost:8001/sse
   uvicorn app.main:app --reload --port 8000
   ```

### Run with Docker Compose
To launch both the FastAPI application and the SSE-configured MCP server as containerized services, run:
```bash
docker-compose up --build
```
This runs the FastAPI app on `http://localhost:8000` and the MCP server on `http://localhost:8001/sse`. They share the database volume.

---

## Running Integration Tests

Run the test suite using `pytest` to execute all MCP tools in-memory:
```bash
pytest tests/
```

---

## API Endpoints Reference

### 1. Chat SSE Endpoint
- **`POST /chat`**: Submit a chat message and stream the markdown responses.
  - Body:
    ```json
    {
      "session_id": "session-uuid-1",
      "message": "Create sales order for Raj Traders. 2 laptops and 5 keyboards."
    }
    ```
  - Returns: Chunk tokens of role content followed by execution status summaries.

- **`GET /sessions/{session_id}`**: Retrieves state logs and full human/AI conversation history logs.

### 2. Administrative REST Routes (Bypass AI)
- **`GET /customers`** and **`POST /customers`**: Query list or create a customer organization.
- **`GET /items`** and **`POST /items`**: Query list or create products and verify current stock levels.
- **`GET /orders`** and **`GET /orders/{id}`**: Query details of compiled sales orders and deduct inventory.
- **`GET /logs`**: Filter logs by date (`?date=YYYY-MM-DD`), status (`?status=success`), or action type (`?action_type=create_sales_order`).
