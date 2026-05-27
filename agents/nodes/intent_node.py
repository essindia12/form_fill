# erp_ai/agents/nodes/intent_node.py
"""
Intent Classification Node.
Design decisions:
- Inspects the conversation state: if a confirmation is pending, checks for affirmative/negative inputs directly in Python.
- If no confirmation is pending, calls the LLM with INTENT_SYSTEM_PROMPT to classify the user's intent.
- Preserves the existing intent if the user is replying to follow-up questions.
"""

import os
import json
from typing import Dict, Any
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_anthropic import ChatAnthropic
from agents.prompts.intent_prompt import INTENT_SYSTEM_PROMPT

def get_llm():
    """Utility to initialize the LLM dynamically based on environment configuration."""
    # Prefer Gemini as per instructions
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    anthropic_key = os.getenv("ANTHROPIC_API_KEY")

    if gemini_key:
        return ChatGoogleGenerativeAI(
            model="gemini-2.5-flash", 
            google_api_key=gemini_key,
            temperature=0.0
        )
    elif anthropic_key:
        return ChatAnthropic(
            model="claude-3-5-sonnet-20241022",
            anthropic_api_key=anthropic_key,
            temperature=0.0
        )
    else:
        raise ValueError("No LLM API keys found. Configure GEMINI_API_KEY or ANTHROPIC_API_KEY.")


async def intent_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Classify the intent of the user's input.
    """
    messages = state.get("messages", [])
    if not messages:
        return {"intent": "general"}

    last_user_msg = messages[-1].content.strip()
    last_user_msg_lower = last_user_msg.lower()

    # 1. Handle confirmation states using LLM for fuzzy classification
    if state.get("confirmation_pending"):
        llm = get_llm()
        classify_prompt = """You are an AI ERP assistant. The user is currently prompted to confirm a transaction.
Analyze the user's latest response and classify it into exactly one of these states:
- "confirm": The user gave an affirmative response confirming the details are correct (e.g. 'yes', 'confirm', 'yeah', 'yep', 'correct', 'do it', 'looks good', 'proceed').
- "cancel": The user explicitly wanted to cancel, abort, or stop the transaction (e.g. 'no, cancel it', 'stop', 'abort', 'don't create it').
- "update": The user is correcting details, changing values, or providing new information (e.g. 'no, change quantity to 10', 'actually it is 5 laptops', 'warehouse is Mumbai').

Output your classification strictly as a JSON object:
{
  "status": "confirm" | "cancel" | "update"
}
Do not write any other explanation or markdown blocks outside of the JSON block. Do not wrap in ```json ```. Just raw JSON.
"""
        try:
            sys_msg = SystemMessage(content=classify_prompt)
            human_msg = HumanMessage(content=f"User Response: {last_user_msg}")
            response = await llm.ainvoke([sys_msg, human_msg])
            content = response.content.strip()
            
            # Clean markdown wrapper if any
            if content.startswith("```json"):
                content = content[7:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()
            
            data = json.loads(content)
            status = data.get("status", "update")
            
            if status == "confirm":
                return {
                    "confirmed": True,
                    "confirmation_pending": False
                }
            elif status == "cancel":
                # Reset conversation state
                return {
                    "intent": None,
                    "extracted_entities": {},
                    "missing_fields": [],
                    "confirmation_pending": False,
                    "confirmed": False,
                    "error": None
                }
            else:
                # Update case: reset confirmation flags so validation runs and updates entities
                return {
                    "confirmed": False,
                    "confirmation_pending": False
                }
        except Exception as e:
            # Fallback to simple substring checks if LLM fails
            if any(w in last_user_msg_lower for w in ["yes", "confirm", "ok", "sure", "correct", "yeah", "yep", "agree", "proceed"]):
                return {
                    "confirmed": True,
                    "confirmation_pending": False
                }
            elif any(w in last_user_msg_lower for w in ["cancel", "stop", "abort"]):
                return {
                    "intent": None,
                    "extracted_entities": {},
                    "missing_fields": [],
                    "confirmation_pending": False,
                    "confirmed": False,
                    "error": None
                }
            else:
                # Default to update to allow extraction of correction details
                return {
                    "confirmed": False,
                    "confirmation_pending": False
                }

    # 2. If we are already mid-process, check if the input is just continuing the process
    # e.g., answering missing fields. In this case, we keep the previous intent.
    existing_intent = state.get("intent")
    missing_fields = state.get("missing_fields", [])
    
    # If we have an existing intent and we were waiting for missing fields,
    # let's run intent classification but prioritize continuing if it's not a brand new action.
    
    llm = get_llm()
    system_msg = SystemMessage(content=INTENT_SYSTEM_PROMPT)
    
    # Format the human message with conversation history context
    chat_history = []
    for msg in messages[-5:-1]:  # Include up to 4 previous turns
        chat_history.append(f"{msg.type.capitalize()}: {msg.content}")
    
    if chat_history:
        history_str = "\n".join(chat_history)
        human_msg = HumanMessage(
            content=f"Conversation Context:\n{history_str}\n\nUser Message: {last_user_msg}"
        )
    else:
        human_msg = HumanMessage(content=f"User Message: {last_user_msg}")

    try:
        # Request classification
        response = await llm.ainvoke([system_msg, human_msg])
        content = response.content.strip()
        
        # Clean markdown wrapper if any
        if content.startswith("```json"):
            content = content[7:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        data = json.loads(content)
        intent = data.get("intent", "general")

        return {
            "intent": intent
        }
    except Exception as e:
        # Fallback to existing intent or general
        return {
            "intent": existing_intent or "general",
            "error": f"Intent node error: {str(e)}"
        }
