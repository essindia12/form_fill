# MCP Tools Guide & Transaction Traces

This guide documents all **13 MCP tools** exposed by the `erp-ai-data-entry` server and traces how they process complex transactions step-by-step.

---

## 1. Tool Index Reference

### Customer Tools
1. **`create_customer`**: Registers a new customer and auto-generates a sequential `CUST-XXXX` code.
2. **`search_customer_by_name`**: Returns a list of matching customers (case-insensitive substring match).
3. **`get_customer_by_id`**: Retrieves a single customer profile by its database ID.

### Catalog Item Tools
4. **`create_item`**: Registers a product in the catalog and auto-generates a sequential `ITEM-XXXX` code.
5. **`search_item_by_name`**: Returns a list of matching catalog products (case-insensitive substring match).
6. **`get_item_by_id`**: Retrieves a single item record by its database ID.
7. **`validate_stock`**: Checks if the catalog contains enough inventory quantity for an item.

### Sales Order Tools
8. **`create_sales_order`**: Compiles a sales order, validates stock, deducts inventory, and links line items.
9. **`get_order_by_id`**: Retrieves a completed sales order and its line items.
10. **`search_orders_by_customer`**: Returns all purchases made by a specific customer.

### Session State Tools
11. **`save_conversation_context`**: Serializes conversational variables and history to a JSON string in SQLite.
12. **`load_conversation_context`**: Loads serialized JSON state to resume multi-turn flows.

### Auditing Tools
13. **`log_action`**: Logs AI actions, raw queries, status, and responses for administrative trace audits.

---

## 2. Detailed Transaction Traces

### Trace A: "Create a Sales Order for Product X"
When a user says: *"Create sales order for Raj Traders. 2 Laptops, warehouse Delhi, Net 30, deliver tomorrow."*

```mermaid
sequenceDiagram
    participant LLM as AI Agent (MCP Client)
    participant MCP as MCP Tool Server
    participant DB as SQLite DB

    LLM->>MCP: search_customer_by_name(name="Raj Traders")
    MCP->>DB: SELECT * FROM customers WHERE customer_name LIKE '%Raj Traders%'
    DB-->>MCP: Returns customer_id=1, customer_code='CUST-0001'
    MCP-->>LLM: Customer record JSON

    LLM->>MCP: search_item_by_name(name="Laptop")
    MCP->>DB: SELECT * FROM items WHERE item_name LIKE '%Laptop%'
    DB-->>MCP: Returns item_id=1, price=45000.00, stock_qty=15
    MCP-->>LLM: Item record JSON

    LLM->>MCP: validate_stock(item_id=1, requested_qty=2)
    MCP->>DB: Check stock_qty (15) >= requested_qty (2)
    DB-->>MCP: Validated (15 >= 2)
    MCP-->>LLM: stock_qty=15, is_available=true

    Note over LLM,DB: AI presents confirmation table to user. Once confirmed:

    LLM->>MCP: create_sales_order(customer_id=1, line_items=[{item_id:1, qty:2}], warehouse='Delhi', ...)
    Note over MCP,DB: Starts Transaction block
    MCP->>DB: SELECT stock_qty FROM items WHERE item_id=1
    MCP->>DB: UPDATE items SET stock_qty = stock_qty - 2 WHERE item_id=1
    MCP->>DB: INSERT INTO sales_orders (order_no, total_amount, status, ...) VALUES ('SO-2026-0001', 90000.00, 'draft', ...)
    MCP->>DB: INSERT INTO sales_order_items (order_id, item_id, quantity, rate, amount) VALUES (1, 1, 2, 45000.00, 90000.00)
    MCP-->>DB: COMMIT Transaction
    DB-->>MCP: Success
    MCP-->>LLM: Returns OrderOut details (Order ID, total amount, line item snapshots)

    LLM->>MCP: log_action(action_type="create_sales_order", status="success", ...)
    MCP->>DB: INSERT INTO ai_logs (...)
    MCP-->>LLM: true
```

---

### Trace B: "Register a New Customer" (`create_customer`)
1. **Inputs**: `customer_name="Apex Globals"`, `city="Delhi"`, `gst_number="07AAAAA1111A1Z1"`, etc.
2. **SQLite Action**:
   - Queries highest existing ID: `SELECT MAX(customer_id) FROM customers` (e.g. returns `2`).
   - Increments by 1: `next_id = 3`. Formats code: `CUST-0003`.
   - Executes insert:
     ```sql
     INSERT INTO customers (customer_code, customer_name, gst_number, city, country, created_at)
     VALUES ('CUST-0003', 'Apex Globals', '07AAAAA1111A1Z1', 'Delhi', 'India', '2026-05-25 07:15:04');
     ```
3. **Outputs**: Returns Pydantic `CustomerOut` containing all customer database fields including `customer_id` and the generated `customer_code`.

### Trace C: "Search Customer by Name" (`search_customer_by_name`)
1. **Inputs**: `name="Apex"`
2. **SQLite Action**:
   - Performs a case-insensitive substring search:
     ```sql
     SELECT * FROM customers WHERE customer_name LIKE '%Apex%';
     ```
3. **Outputs**: Returns a list of `CustomerOut` matching objects.

### Trace D: "Get Customer by ID" (`get_customer_by_id`)
1. **Inputs**: `customer_id=3`
2. **SQLite Action**:
   - Queries table by primary key:
     ```sql
     SELECT * FROM customers WHERE customer_id = 3;
     ```
3. **Outputs**: Returns the single `CustomerOut` matching object. Raises a `ValueError` if not found.

---

### Trace E: "Register a New Catalog Product" (`create_item`)
1. **Inputs**: `item_name="USB-C Cable"`, `price=350.00`, `stock_qty=150`, `unit="PCS"`
2. **SQLite Action**:
   - Queries highest existing ID: `SELECT MAX(item_id) FROM items` (e.g. returns `4`).
   - Increments by 1: `next_id = 5`. Formats code: `ITEM-0005`.
   - Executes insert:
     ```sql
     INSERT INTO items (item_code, item_name, price, stock_qty, unit, created_at)
     VALUES ('ITEM-0005', 'USB-C Cable', 350.00, 150, 'PCS', '2026-05-25 07:19:00');
     ```
3. **Outputs**: Returns Pydantic `ItemOut` containing all item details.

### Trace F: "Search Item by Name" (`search_item_by_name`)
1. **Inputs**: `name="Cable"`
2. **SQLite Action**:
   - Performs case-insensitive substring matching on the items table:
     ```sql
     SELECT * FROM items WHERE item_name LIKE '%Cable%';
     ```
3. **Outputs**: Returns a list of matching `ItemOut` objects.

### Trace G: "Get Item by ID" (`get_item_by_id`)
1. **Inputs**: `item_id=5`
2. **SQLite Action**:
   - Queries table by primary key:
     ```sql
     SELECT * FROM items WHERE item_id = 5;
     ```
3. **Outputs**: Returns the single `ItemOut` object.

### Trace H: "Validate Stock Levels" (`validate_stock`)
1. **Inputs**: `item_id=1`, `requested_qty=2`
2. **SQLite Action**:
   - Fetches the item's current stock level:
     ```sql
     SELECT stock_qty, item_name FROM items WHERE item_id = 1;
     ```
   - Compares the `stock_qty` (e.g. `15`) against the requested amount (`2`).
3. **Outputs**: Returns a Pydantic `StockCheckResult` showing `is_available: true` (or `false` if stock is insufficient).

---

### Trace I: "Get Order Details" (`get_order_by_id`)
1. **Inputs**: `order_id=1`
2. **SQLite Action**:
   - Executes eager join to load the parent order, associated customer, and all line items:
     ```sql
     SELECT * FROM sales_orders WHERE order_id = 1;
     SELECT * FROM customers WHERE customer_id = ...;
     SELECT * FROM sales_order_items JOIN items ON ... WHERE order_id = 1;
     ```
3. **Outputs**: Returns `OrderOut` containing nested list of `LineItemOut` entities.

### Trace J: "Search Orders by Customer" (`search_orders_by_customer`)
1. **Inputs**: `customer_id=1`
2. **SQLite Action**:
   - Fetches all sales orders matching the customer:
     ```sql
     SELECT * FROM sales_orders WHERE customer_id = 1;
     ```
3. **Outputs**: Returns a list of matching `OrderOut` objects.

---

### Trace K: "Save Conversation State" (`save_conversation_context`)
1. **Inputs**: `session_id="session-uuid"`, `context={"intent": "create_item", "extracted_entities": {...}}`
2. **SQLite Action**:
   - Checks if session exists: `SELECT * FROM conversation_sessions WHERE session_id = 'session-uuid'`.
   - Serializes the context dictionary into a JSON string (`context_str`).
   - If session exists, updates it:
     ```sql
     UPDATE conversation_sessions SET context_json = '{"intent": "create_item", ...}' WHERE session_id = 'session-uuid';
     ```
   - If not, inserts it:
     ```sql
     INSERT INTO conversation_sessions (session_id, context_json, updated_at) VALUES ('session-uuid', '...', 'now');
     ```
3. **Outputs**: Returns `true` if saved successfully.

### Trace L: "Load Conversation State" (`load_conversation_context`)
1. **Inputs**: `session_id="session-uuid"`
2. **SQLite Action**:
   - Queries context:
     ```sql
     SELECT context_json FROM conversation_sessions WHERE session_id = 'session-uuid';
     ```
   - Deserializes the JSON string back into a Python dictionary.
3. **Outputs**: Returns the context dictionary (returns `{}` if no session exists).

---

### Trace M: "Write Action Audit Log" (`log_action`)
1. **Inputs**: `action_type="create_sales_order"`, `status="success"`, `user_input="yes"`, `ai_response="..."`
2. **SQLite Action**:
   - Inserts tracing metadata into the logs table:
     ```sql
     INSERT INTO ai_logs (action_type, form_name, user_input, ai_response, status, created_at)
     VALUES ('create_sales_order', 'create_sales_order', 'yes', '...', 'success', 'now');
     ```
3. **Outputs**: Returns `true` if logged successfully.

