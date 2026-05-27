# erp_ai/agents/graph.py
"""
LangGraph Orchestration State Machine.
Design decisions:
- Defines ERPAgentState with Annotated list and add_messages to manage conversation history without losing state.
- Establishes a StateGraph containing all nodes (intent, extraction, validation, followup, confirmation, execution, error).
- Uses conditional routing after validation (to decide between followup, confirmation, or execution) and after execution (to decide between error or END).
"""

from typing import TypedDict, Annotated, List, Optional
from langchain_core.messages import BaseMessage
from langgraph.graph import StateGraph, START, END
from langgraph.graph.message import add_messages

# Import Node functions
from agents.nodes.intent_node import intent_node
from agents.nodes.extraction_node import extraction_node
from agents.nodes.validation_node import validation_node
from agents.nodes.followup_node import followup_node
from agents.nodes.confirmation_node import confirmation_node
from agents.nodes.execution_node import execution_node
from agents.nodes.error_node import error_node
from agents.nodes.general_node import general_node

# =====================================================================
# AGENT STATE DEFINITION
# =====================================================================

class ERPAgentState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]
    session_id: str
    intent: Optional[str]
    extracted_entities: dict
    missing_fields: List[str]
    confirmation_pending: bool
    confirmed: bool
    tool_results: dict
    error: Optional[str]

# =====================================================================
# ROUTING LOGIC
# =====================================================================

def route_after_validation(state: ERPAgentState) -> str:
    """Route from validation node based on missing fields and confirmation flags."""
    # If the user's intent is general, route directly to the general_node
    if state.get("intent") == "general" or not state.get("intent"):
        return "general_node"

    # If fields are missing, route to followup
    if state.get("missing_fields"):
        return "followup_node"
        
    # If no missing fields, check if transaction is already approved
    if state.get("confirmed"):
        return "execution_node"
    else:
        return "confirmation_node"


def route_after_execution(state: ERPAgentState) -> str:
    """Route after execution: go to error_node if execution failed; otherwise end."""
    if state.get("error"):
        return "error_node"
    return "end"

# =====================================================================
# STATEGRAPH BUILDING
# =====================================================================

workflow = StateGraph(ERPAgentState)

# Add all nodes
workflow.add_node("intent_node", intent_node)
workflow.add_node("extraction_node", extraction_node)
workflow.add_node("validation_node", validation_node)
workflow.add_node("followup_node", followup_node)
workflow.add_node("confirmation_node", confirmation_node)
workflow.add_node("execution_node", execution_node)
workflow.add_node("error_node", error_node)
workflow.add_node("general_node", general_node)

# Set starting point
workflow.set_entry_point("intent_node")

# Define static edges
workflow.add_edge("intent_node", "extraction_node")
workflow.add_edge("extraction_node", "validation_node")

# Define conditional edges
workflow.add_conditional_edges(
    "validation_node",
    route_after_validation,
    {
        "general_node": "general_node",
        "followup_node": "followup_node",
        "confirmation_node": "confirmation_node",
        "execution_node": "execution_node"
    }
)

workflow.add_conditional_edges(
    "execution_node",
    route_after_execution,
    {
        "error_node": "error_node",
        "end": END
    }
)

# Connect leaf nodes to END
workflow.add_edge("followup_node", END)
workflow.add_edge("confirmation_node", END)
workflow.add_edge("error_node", END)
workflow.add_edge("general_node", END)

# Compile workflow
graph = workflow.compile()
