# erp_ai/agents/nodes/validation_node.py
"""
Entity Validation Node.
Design decisions:
- Looks up required fields for the active intent using agents/required_fields.py.
- Validates values: checks for None, empty strings, and empty list items (e.g. order items list must have elements).
- Populates `missing_fields` list in state to guide followup questions or confirmations.
"""

from typing import Dict, Any
from agents.required_fields import REQUIRED_FIELDS

async def validation_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate that all required fields for the active intent are present and non-empty.
    """
    intent = state.get("intent")
    
    # If general conversation or no intent, clear missing fields and proceed
    if not intent or intent == "general":
        return {
            "missing_fields": []
        }

    # If the user has already confirmed, skip validation to allow execution
    if state.get("confirmed"):
        return {
            "missing_fields": []
        }

    extracted_entities = state.get("extracted_entities", {})
    required_keys = REQUIRED_FIELDS.get(intent, [])
    
    missing_fields = []
    
    for key in required_keys:
        val = extracted_entities.get(key)
        
        # Check for missing value
        if val is None:
            missing_fields.append(key)
            continue
            
        # Check for empty string
        if isinstance(val, str) and not val.strip():
            missing_fields.append(key)
            continue
            
        # Check for empty items list (applicable to create_sales_order)
        if isinstance(val, list) and len(val) == 0:
            missing_fields.append(key)
            continue

    return {
        "missing_fields": missing_fields
    }
