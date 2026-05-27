# erp_ai/database/models.py
"""
SQLAlchemy ORM models for the ERP Data Entry System.
Design decisions:
- SQLite is utilized as the relational backend.
- Cascade deletes are set on sales_order_items to remove children when the parent order is deleted.
- Dates and numeric values use appropriate typing (Numeric for currency values).
"""

from datetime import datetime
from sqlalchemy import Column, Integer, String, Numeric, Date, DateTime, ForeignKey, Text
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()

class Customer(Base):
    __tablename__ = "customers"

    customer_id = Column(Integer, primary_key=True, autoincrement=True)
    customer_code = Column(String, unique=True, nullable=False)
    customer_name = Column(String, nullable=False)
    gst_number = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    email = Column(String, nullable=True)
    address = Column(String, nullable=True)
    city = Column(String, nullable=False)
    state = Column(String, nullable=True)
    country = Column(String, nullable=False, default="India")
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    orders = relationship("SalesOrder", back_populates="customer")

    def __repr__(self) -> str:
        return f"<Customer {self.customer_code} - {self.customer_name}>"


class Item(Base):
    __tablename__ = "items"

    item_id = Column(Integer, primary_key=True, autoincrement=True)
    item_code = Column(String, unique=True, nullable=False)
    item_name = Column(String, nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    stock_qty = Column(Integer, nullable=False, default=0)
    unit = Column(String, nullable=False, default="PCS")
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    order_items = relationship("SalesOrderItem", back_populates="item")

    def __repr__(self) -> str:
        return f"<Item {self.item_code} - {self.item_name}>"


class SalesOrder(Base):
    __tablename__ = "sales_orders"

    order_id = Column(Integer, primary_key=True, autoincrement=True)
    order_no = Column(String, unique=True, nullable=False)
    customer_id = Column(Integer, ForeignKey("customers.customer_id"), nullable=False)
    order_date = Column(Date, nullable=False, default=datetime.utcnow().date)
    delivery_date = Column(Date, nullable=False)
    warehouse = Column(String, nullable=False)
    payment_terms = Column(String, nullable=True)
    total_amount = Column(Numeric(12, 2), nullable=False, default=0.00)
    status = Column(String, nullable=False, default="draft")
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    customer = relationship("Customer", back_populates="orders")
    line_items = relationship("SalesOrderItem", back_populates="order", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<SalesOrder {self.order_no} - Total: {self.total_amount}>"


class SalesOrderItem(Base):
    __tablename__ = "sales_order_items"

    line_id = Column(Integer, primary_key=True, autoincrement=True)
    order_id = Column(Integer, ForeignKey("sales_orders.order_id", ondelete="CASCADE"), nullable=False)
    item_id = Column(Integer, ForeignKey("items.item_id"), nullable=False)
    quantity = Column(Integer, nullable=False)
    rate = Column(Numeric(10, 2), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)

    # Relationships
    order = relationship("SalesOrder", back_populates="line_items")
    item = relationship("Item", back_populates="order_items")

    def __repr__(self) -> str:
        return f"<SalesOrderItem Line: {self.line_id} - Qty: {self.quantity}>"


class AILog(Base):
    __tablename__ = "ai_logs"

    log_id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(String, nullable=True)
    action_type = Column(String, nullable=False)
    form_name = Column(String, nullable=True)
    user_input = Column(Text, nullable=True)
    ai_response = Column(Text, nullable=True)
    status = Column(String, nullable=False)  # success, error, pending
    created_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<AILog {self.log_id} - {self.action_type} - {self.status}>"


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    session_id = Column(String, primary_key=True)
    context_json = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __repr__(self) -> str:
        return f"<ConversationSession {self.session_id} - Updated: {self.updated_at}>"
