# erp_ai/agents/required_fields.py
"""
Declarative definition of required fields for each data entry intent.
Design decisions:
- Keeps validation rules unified in a single file.
- Used dynamically by validation_node to identify missing inputs.
"""

REQUIRED_FIELDS = {
    "create_customer": [
        "customer_name", 
        "city"
    ],
    "create_sales_order": [
        "customer_name", 
        "items", 
        "warehouse", 
        "payment_terms", 
        "delivery_date"
    ],
    "create_item": [
        "item_name", 
        "price", 
        "unit"
    ],
}
