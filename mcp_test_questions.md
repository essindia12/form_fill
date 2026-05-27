# MCP Tools Test Questions & Prompts

Use the copy-pasteable prompts in this file to verify the execution of all **13 MCP tools** in your system.

---

## 1. Customer Tools Test Prompts

### Tool: `create_customer`
*   **Prompt to verify**: 
    > *"Add a new customer named 'Hindustan Electrics' located in Bangalore, state Karnataka, phone 9123456789, email info@hindustan.com, and GST number 29AAAAA2222A2Z2."*
*   **What to look for**: The agent should ask you to confirm and then create a customer with code `CUST-0004` (since `CUST-0003` was Apex Globals).

### Tool: `search_customer_by_name`
*   **Prompt to verify**:
    > *"Can you search for a customer named 'Enterprises'?"*
*   **What to look for**: The database should return `Priya Enterprises` (Customer ID: `2`).

### Tool: `get_customer_by_id`
*   **Prompt to verify**:
    > *"Show me the details of Customer ID 1."*
*   **What to look for**: The database should return the full profile of `Raj Traders` (GST, address, city).

---

## 2. Catalog Item Tools Test Prompts

### Tool: `create_item`
*   **Prompt to verify**:
    > *"Add a new item called 'HDMI Cable' priced at 180.00 with 200 units in stock."*
*   **What to look for**: Should create a new item catalog record with code `ITEM-0007` (since `ITEM-0006` was Wireless Headphones).

### Tool: `search_item_by_name`
*   **Prompt to verify**:
    > *"Search the inventory for products matching 'Cable'."*
*   **What to look for**: Should return `USB-C Cable` and `HDMI Cable`.

### Tool: `get_item_by_id`
*   **Prompt to verify**:
    > *"Show me the details of product ID 2."*
*   **What to look for**: Should retrieve the details for `Keyboard` (ITEM-0002).

### Tool: `validate_stock`
*   **Prompt to verify**:
    > *"Check if we have 80 Keyboards available in stock."*
*   **What to look for**: The tool should execute `validate_stock(item_id=2, requested_qty=80)` and return `is_available: false` (since stock count is `50`).

---

## 3. Sales Order Tools Test Prompts

### Tool: `create_sales_order` (Multi-Turn validation flow)
*   **Prompt to verify**:
    1. User: *"Create a sales order for Priya Enterprises. We need 10 Laptops and 20 Keyboards."*
    2. Agent: *(Will ask for missing fields: Warehouse, Payment Terms, and Delivery Date)*
    3. User: *"Ship it from Mumbai WH, Net 30 payment terms, delivery date next Monday."*
    4. Agent: *(Presents the confirmation markdown table with totals calculated)*
    5. User: *"yes"*
*   **What to look for**: Success confirmation with order number `SO-2026-0002`.

### Tool: `get_order_by_id`
*   **Prompt to verify**:
    > *"Can you fetch the details of Sales Order ID 1?"*
*   **What to look for**: Displays the Laptop and Keyboard order for Raj Traders (`SO-2026-0001`).

### Tool: `search_orders_by_customer`
*   **Prompt to verify**:
    > *"Show me all orders made by Raj Traders."*
*   **What to look for**: Lists all orders belonging to Customer ID `1`.

---

## 4. Session State & Memory Tools

### Tools: `save_conversation_context` & `load_conversation_context`
*   **How to verify**: These work automatically behind the scenes to maintain conversational flow. You can verify memory across sessions:
    1. User: *"I want to create a sales order."*
    2. Agent: *"For which customer?"*
    3. Close the chat / Reload the page (forces new session load).
    4. User: *"It's for Priya Enterprises."*
    5. Agent: *(Will successfully resume the Sales Order flow, recalling that you are building an order).*

---

## 5. Auditing Tools

### Tool: `log_action`
*   **How to verify**: Every successful or failed database creation/order booking automatically logs tracing data. You can verify this by looking up the logs:
    > *"Show me the latest audit logs from the database."*
