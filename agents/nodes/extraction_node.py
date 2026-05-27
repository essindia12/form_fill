# erp_ai/agents/nodes/extraction_node.py
"""
Entity Extraction Node.
Design decisions:
- Skips execution if the classified intent is "general" or empty.
- Inject today's date context to allow the LLM to resolve relative terms like "tomorrow".
- Parses LLM JSON response to extract entities and update the state's `extracted_entities` dict.
"""

import json
import datetime
from typing import Dict, Any
from langchain_core.messages import SystemMessage, HumanMessage
from agents.nodes.intent_node import get_llm
from agents.prompts.extraction_prompt import EXTRACTION_SYSTEM_PROMPT

async def extraction_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Extract entity details from the conversation and merge them with existing session entities.
    """
    intent = state.get("intent")
    
    # Skip extraction if general or no intent classified
    if not intent or intent == "general":
        return {}

    # If the user confirmed, skip extraction to avoid mutating the correct state
    if state.get("confirmed"):
        return {}

    existing_entities = state.get("extracted_entities", {})
    messages = state.get("messages", [])
    
    if not messages:
        return {}

    # Format the prompt
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    system_prompt = EXTRACTION_SYSTEM_PROMPT.format(
        intent=intent,
        existing_entities=json.dumps(existing_entities),
        today=today_str
    )

    llm = get_llm()
    system_msg = SystemMessage(content=system_prompt)
    
    # We pass the last 3-4 messages to give context, or just the whole list
    # The prompt expects the user message context
    chat_history = []
    for msg in messages[-4:]:
        chat_history.append(f"{msg.type.capitalize()}: {msg.content}")
    history_str = "\n".join(chat_history)
    
    human_msg = HumanMessage(
        content=f"Conversation Context:\n{history_str}\n\nExtract and merge fields based on the latest Human message."
    )

    try:
        response = await llm.ainvoke([system_msg, human_msg])
        content = response.content.strip()
        
        # Clean markdown wrapper if any
        if content.startswith("```json"):
            content = content[7:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        data = json.loads(content)
        updated_entities = data.get("extracted_entities", {})

        # Ensure we don't accidentally wipe out previously stored valid fields if the LLM returned null
        # for a field that was already successfully extracted
        merged_entities = {}
        for k, v in existing_entities.items():
            if v is not None:
                merged_entities[k] = v
                
        for k, v in updated_entities.items():
            if v is not None:
                merged_entities[k] = v

        return {
            "extracted_entities": merged_entities
        }
    except Exception as e:
        return {
            "error": f"Extraction node error: {str(e)}"
        }
