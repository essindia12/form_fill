# erp_ai/agents/nodes/followup_node.py
"""
Follow-up Node.
Design decisions:
- Executed when required fields are missing.
- Formulates a system prompt listing missing fields and existing entities.
- Invokes the LLM to generate a natural, conversational inquiry.
- Appends the generated message to the chat history.
"""

import json
from typing import Dict, Any
from langchain_core.messages import AIMessage, SystemMessage, HumanMessage
from agents.nodes.intent_node import get_llm

FOLLOWUP_SYSTEM_PROMPT = """You are a helpful, professional ERP Data Entry assistant.
The user wants to execute the action "{intent}".
However, the following fields are missing: {missing_fields}.
We have already collected the following entities: {entities}.

Please ask the user to provide the missing fields.
CRITICAL: Keep your response extremely brief, punchy, and conversational (limit to 1 short sentence maximum). Ask for the missing details directly without any introductory filler words.
"""

async def followup_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate a follow-up question asking for the missing fields.
    """
    intent = state.get("intent")
    missing_fields = state.get("missing_fields", [])
    extracted_entities = state.get("extracted_entities", {})

    if not missing_fields:
        return {}

    system_prompt = FOLLOWUP_SYSTEM_PROMPT.format(
        intent=intent,
        missing_fields=", ".join(missing_fields),
        entities=json.dumps(extracted_entities)
    )

    llm = get_llm()
    system_msg = SystemMessage(content=system_prompt)
    human_msg = HumanMessage(content="Ask for the missing fields politely.")

    try:
        response = await llm.ainvoke([system_msg, human_msg])
        followup_msg = response.content.strip()
        
        return {
            "messages": [AIMessage(content=followup_msg)]
        }
    except Exception as e:
        err_msg = f"Please provide the missing fields: {', '.join(missing_fields)}."
        return {
            "messages": [AIMessage(content=err_msg)],
            "error": f"Followup node error: {str(e)}"
        }
