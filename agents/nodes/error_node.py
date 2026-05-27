# erp_ai/agents/nodes/error_node.py
"""
Error Handling Node.
Design decisions:
- Preserves the extracted entities and intent so the user can easily correct details (e.g., reduce order quantity if out of stock).
- Clears the error flag and confirmation status to allow the user to try confirming again.
- Appends an informational error AIMessage to the conversation.
"""

from typing import Dict, Any
from langchain_core.messages import AIMessage

async def error_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Handle errors that occur during execution and prompt the user to make adjustments.
    """
    error = state.get("error", "An unknown error occurred.")
    
    response_msg = (
        f"⚠️ Database operation failed: {error}. "
        f"I have saved your details. Please tell me what changes you would like to make."
    )
    
    return {
        "messages": [AIMessage(content=response_msg)],
        "error": None,             # Reset error to clear state
        "confirmed": False,        # Reset confirmed status
        "confirmation_pending": False
    }
