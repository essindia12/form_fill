# erp_ai/database/init_db.py
"""
Database initialization and seeding script.
Design decisions:
- Drops tables and recreates them to ensure a fresh, consistent state during initialization.
- Seeds a few default items and customers (e.g. Laptop, Keyboard, Raj Traders) for instant multi-turn testing.
"""

from decimal import Decimal
from database.db import sync_engine, SessionLocal
from database.models import Base, Customer, Item

def init_db():
    print("Dropping all existing database tables...")
    Base.metadata.drop_all(bind=sync_engine)
    
    print("Creating database tables...")
    Base.metadata.create_all(bind=sync_engine)
    
    db = SessionLocal()
    try:
        # Seed Customers
        customers = [
            Customer(
                customer_code="CUST-0001",
                customer_name="Raj Traders",
                gst_number="07AAAAA1111A1Z1",
                phone="9876543210",
                email="raj@traders.com",
                address="123 Nehru Place",
                city="Delhi",
                state="Delhi",
                country="India"
            ),
            Customer(
                customer_code="CUST-0002",
                customer_name="Priya Enterprises",
                gst_number="27BBBBB2222B2Z2",
                phone="9812345678",
                email="priya@enterprises.com",
                address="456 Bandra West",
                city="Mumbai",
                state="Maharashtra",
                country="India"
            )
        ]
        
        # Seed Items
        items = [
            Item(
                item_code="ITEM-0001",
                item_name="Laptop",
                price=Decimal("45000.00"),
                stock_qty=15,
                unit="PCS"
            ),
            Item(
                item_code="ITEM-0002",
                item_name="Keyboard",
                price=Decimal("1500.00"),
                stock_qty=50,
                unit="PCS"
            ),
            Item(
                item_code="ITEM-0003",
                item_name="Monitor",
                price=Decimal("12000.00"),
                stock_qty=10,
                unit="PCS"
            ),
            Item(
                item_code="ITEM-0004",
                item_name="Mouse",
                price=Decimal("500.00"),
                stock_qty=100,
                unit="PCS"
            )
        ]
        
        print("Seeding sample customers...")
        db.add_all(customers)
        print("Seeding sample items...")
        db.add_all(items)
        db.commit()
        print("Database initialized and seeded successfully.")
        
    except Exception as e:
        db.rollback()
        print(f"Error seeding database: {e}")
        raise
    finally:
        db.close()

if __name__ == "__main__":
    init_db()
