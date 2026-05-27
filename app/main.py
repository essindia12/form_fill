# erp_ai/app/main.py
"""
FastAPI Main Application.
Design decisions:
- Utilizes the FastAPI lifespan context manager for startup table verification and initial seeding.
- Sets up standard CORS middlewares to allow front-end interaction.
- Mounts all routes with clean, standard prefix patterns.
"""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

# Load settings and environment variables
from app.config import settings

# Import routes
from app.routes import chat, customers, items, orders, logs, voice

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler for startup and shutdown execution steps."""
    # Startup logic: Check if database exists, create tables and seed if empty
    from database.models import Base
    from database.db import sync_engine, SessionLocal
    from database.models import Customer, Item
    
    print("Startup: Creating tables if not exist...")
    Base.metadata.create_all(bind=sync_engine)
    
    # Check if we should seed default data
    db = SessionLocal()
    try:
        cust_count = db.query(Customer).count()
        item_count = db.query(Item).count()
        if cust_count == 0 and item_count == 0:
            print("Startup: Database appears empty. Seeding default records...")
            from database.init_db import init_db
            init_db()
    except Exception as e:
        print(f"Startup warning - Failed to run seeding checks: {e}")
    finally:
        db.close()

    yield
    # Shutdown logic (no-op)

# Initialize FastAPI app
app = FastAPI(
    title="ERP AI Data Entry System",
    description="Production-grade AI-powered ERP Data Entry API with LangGraph and Model Context Protocol (MCP)",
    version="1.0.0",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(chat.router, prefix="", tags=["Chat & Session"])
app.include_router(voice.router, prefix="", tags=["Voice Mode"])
app.include_router(customers.router, prefix="/customers", tags=["Customers"])
app.include_router(items.router, prefix="/items", tags=["Items"])
app.include_router(orders.router, prefix="/orders", tags=["Orders"])
app.include_router(logs.router, prefix="/logs", tags=["Audit Logs"])

@app.get("/voice", response_class=HTMLResponse)
def get_voice_client():
    """Serves the interactive voice mode visualizer client."""
    dir_path = os.path.dirname(os.path.abspath(__file__))
    template_path = os.path.join(dir_path, "templates", "voice_client.html")
    with open(template_path, "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())

@app.get("/")
def read_root():
    return {
        "status": "online",
        "system": "ERP AI Data Entry",
        "version": "1.0.0"
    }
