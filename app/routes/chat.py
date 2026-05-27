# erp_ai/app/routes/chat.py
"""
Chat route handling Server-Sent Events (SSE).
Design decisions:
- Restores prior conversational state (messages, entities, flags) using load_conversation_context.
- Streams events using LangGraph's astream_events.
- Filters out intermediate JSON classification/extraction streams, yielding only human-facing tokens.
- Persists updated context using save_conversation_context.
"""

import json
from typing import AsyncGenerator
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from langchain_core.messages import HumanMessage, messages_from_dict, messages_to_dict

from agents.graph import graph
from mcp_server.tools.session_tools import load_conversation_context, save_conversation_context

router = APIRouter()

class ChatRequest(BaseModel):
    session_id: str = Field(description="Unique conversation session UUID.")
    message: str = Field(description="The user input message.")


@router.post("/chat")
async def chat_endpoint(request: ChatRequest):
    """
    Submit a message to the ERP assistant and stream the response via Server-Sent Events (SSE).
    """
    if not request.session_id.strip():
        raise HTTPException(status_code=400, detail="session_id cannot be empty.")
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="message cannot be empty.")

    async def event_generator() -> AsyncGenerator[str, None]:
        session_id = request.session_id
        user_message = request.message

        # 1. Load context
        try:
            context = await load_conversation_context(session_id)
        except Exception as e:
            yield f"data: {json.dumps({'error': f'Failed to load session: {str(e)}'})}\n\n"
            return

        # 2. Reconstruct messages history
        messages_history = []
        if "messages" in context:
            try:
                messages_history = messages_from_dict(context["messages"])
            except Exception:
                messages_history = []

        intent = context.get("intent")
        extracted_entities = context.get("extracted_entities", {})
        missing_fields = context.get("missing_fields", [])
        confirmation_pending = context.get("confirmation_pending", False)
        confirmed = context.get("confirmed", False)

        # Append the new user message
        new_human_msg = HumanMessage(content=user_message)
        messages_history.append(new_human_msg)

        # Establish graph input state
        state = {
            "messages": messages_history,
            "session_id": session_id,
            "intent": intent,
            "extracted_entities": extracted_entities,
            "missing_fields": missing_fields,
            "confirmation_pending": confirmation_pending,
            "confirmed": confirmed,
            "tool_results": {},
            "error": None
        }

        # 3. Stream graph execution
        final_state = state
        streamed_any = False

        try:
            async for event in graph.astream_events(state, version="v1"):
                kind = event.get("event")
                # Extract the execution node name
                node_name = event.get("metadata", {}).get("langgraph_node")

                # Stream LLM tokens ONLY for user-facing markdown nodes
                if kind == "on_chat_model_stream":
                    if node_name in ["followup_node", "confirmation_node", "execution_node", "error_node"]:
                        content = event["data"]["chunk"].content
                        if content:
                            streamed_any = True
                            yield f"data: {json.dumps({'token': content})}\n\n"

                elif kind == "on_chain_end" and event.get("name") == "LangGraph":
                    final_state = event["data"]["output"]

        except Exception as e:
            yield f"data: {json.dumps({'error': f'Execution error: {str(e)}'})}\n\n"
            return

        # 4. Save updated context state
        if final_state:
            # Flatten state if nested under node names (LangGraph astream_events output format)
            flat_state = {}
            if isinstance(final_state, dict):
                is_nested = any(isinstance(v, dict) and ("messages" in v or "intent" in v) for v in final_state.values())
                if is_nested:
                    for v in final_state.values():
                        if isinstance(v, dict):
                            flat_state.update(v)
                else:
                    flat_state = final_state
            
            # Fetch variables safely with fallback to the initial state
            messages = flat_state.get("messages", state.get("messages", []))
            intent = flat_state.get("intent", state.get("intent"))
            extracted_entities = flat_state.get("extracted_entities", state.get("extracted_entities", {}))
            missing_fields = flat_state.get("missing_fields", state.get("missing_fields", []))
            confirmation_pending = flat_state.get("confirmation_pending", state.get("confirmation_pending", False))
            confirmed = flat_state.get("confirmed", state.get("confirmed", False))

            try:
                serialized_messages = messages_to_dict(messages)
                updated_context = {
                    "intent": intent,
                    "extracted_entities": extracted_entities,
                    "missing_fields": missing_fields,
                    "confirmation_pending": confirmation_pending,
                    "confirmed": confirmed,
                    "messages": serialized_messages
                }
                await save_conversation_context(session_id, updated_context)
            except Exception as e:
                yield f"data: {json.dumps({'error': f'Failed to save session: {str(e)}'})}\n\n"

            # Fallback if no chunk tokens were streamed
            if not streamed_any:
                last_ai_msg = None
                for msg in reversed(messages):
                    if msg.type == "ai":
                        last_ai_msg = msg
                        break
                if last_ai_msg:
                    yield f"data: {json.dumps({'token': last_ai_msg.content})}\n\n"

            # Yield terminating status packet
            yield f"data: {json.dumps({'event': 'done', 'intent': intent, 'confirmation_pending': confirmation_pending})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    """
    Retrieve formatted chat message logs and state context for a session.
    """
    try:
        context = await load_conversation_context(session_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch session: {str(e)}")

    if not context:
        return {
            "session_id": session_id,
            "intent": None,
            "extracted_entities": {},
            "missing_fields": [],
            "confirmation_pending": False,
            "history": []
        }

    history = []
    if "messages" in context:
        for msg in context["messages"]:
            history.append({
                "role": msg["type"],
                "content": msg["data"]["content"]
            })

    return {
        "session_id": session_id,
        "intent": context.get("intent"),
        "extracted_entities": context.get("extracted_entities", {}),
        "missing_fields": context.get("missing_fields", []),
        "confirmation_pending": context.get("confirmation_pending", False),
        "history": history
    }
