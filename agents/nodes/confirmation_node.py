# erp_ai/agents/nodes/confirmation_node.py
"""
Confirmation Node.
Design decisions:
- Formulates a system prompt using CONFIRMATION_SYSTEM_PROMPT.
- Summarizes the extracted entity parameters in a user-friendly layout.
- Appends the generated message to the chat history and sets `confirmation_pending = True` in state.
- If `confirmed` is already True, passes through as a no-op.
"""

import json
from typing import Dict, Any
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage
from agents.nodes.intent_node import get_llm
from agents.prompts.confirmation_prompt import CONFIRMATION_SYSTEM_PROMPT

async def confirmation_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate a summary of the details collected and ask for user confirmation.
    """
    # If the user has already confirmed, skip confirmation generation
    if state.get("confirmed"):
        return {}

    intent = state.get("intent")
    extracted_entities = state.get("extracted_entities", {})

    system_prompt = CONFIRMATION_SYSTEM_PROMPT.format(
        intent=intent,
        entities=json.dumps(extracted_entities, indent=2)
    )

    llm = get_llm()
    system_msg = SystemMessage(content=system_prompt)
    human_msg = HumanMessage(content="Summarize the collected information and ask for confirmation.")

    try:
        response = await llm.ainvoke([system_msg, human_msg])
        summary_msg = response.content.strip()
        
        return {
            "messages": [AIMessage(content=summary_msg)],
            "confirmation_pending": True
        }
    except Exception as e:
        err_msg = f"We have gathered all details for {intent}. Please type 'yes' to confirm or 'no' to cancel."
        return {
            "messages": [AIMessage(content=err_msg)],
            "confirmation_pending": True,
            "error": f"Confirmation node error: {str(e)}"
        }
