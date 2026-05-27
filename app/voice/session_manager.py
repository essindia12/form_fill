# erp_ai/app/voice/session_manager.py
"""
Voice Session Manager.
Coordinates:
- Interruption (barge-in) states.
- Running the LangGraph Agent stream concurrently.
- Triggering self-hosted Kokoro-82M TTS over HTTP, with fallback to client-side text streaming.
- Storing conversation history and state updates.
"""

import asyncio
import json
import os
import httpx
import numpy as np
from typing import AsyncGenerator, List, Dict, Any
from langchain_core.messages import HumanMessage, messages_from_dict, messages_to_dict

from agents.graph import graph

def extract_text_content(content: Any) -> str:
    """Safely extracts plain string content from LangChain message content types (str, list, dict)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                if part.get("type") == "text":
                    parts.append(part.get("text", ""))
                elif "text" in part:
                    parts.append(part["text"])
        return "".join(parts)
    if isinstance(content, dict):
        if "text" in content:
            return str(content["text"])
        return str(content)
    return str(content) if content is not None else ""
from mcp_server.tools.session_tools import load_conversation_context, save_conversation_context

# Configurable endpoints
TTS_SERVICE_URL = os.getenv("TTS_SERVICE_URL", "http://localhost:8002")
STT_SERVICE_URL = os.getenv("STT_SERVICE_URL", "http://localhost:8003")

class VoiceSession:
    def __init__(self, websocket, session_id: str = "voice_session_default"):
        self.websocket = websocket
        self.session_id = session_id
        
        # Audio & transcription queues
        self.incoming_audio_queue = asyncio.Queue()
        self.transcription_queue = asyncio.Queue()
        
        # Interruption and playback states
        self.is_speaking_out = False
        self.interrupted = False
        self.bargein_enabled = True
        self.current_agent_task = None
        
        # HTTP client for external STT / TTS services
        self.http_client = httpx.AsyncClient(timeout=10.0)

    async def interrupt(self):
        """Triggered when user barges in. Cancels active AI tasks and notifies the client."""
        self.interrupted = True
        self.is_speaking_out = False
        
        # Cancel any running agent/generation task
        if self.current_agent_task and not self.current_agent_task.done():
            self.current_agent_task.cancel()
            print(f"[{self.session_id}] Active AI response generation task cancelled due to barge-in.")
        
        # Notify the client to clear their playback buffers immediately
        try:
            await self.websocket.send_json({
                "event": "interrupt"
            })
            await self.send_log("SYSTEM", "AI playback interrupted (Barge-in).")
        except Exception as e:
            print(f"[{self.session_id}] Failed to send interrupt event: {e}")

    async def send_log(self, tag: str, message: str):
        """Streams a timestamped, structured log packet to the client terminal console."""
        try:
            # We import datetime here to get real-time timestamps
            from datetime import datetime
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
            await self.websocket.send_json({
                "event": "log",
                "tag": tag,
                "timestamp": timestamp,
                "message": message
            })
        except Exception as e:
            print(f"[{self.session_id}] Log send error: {e}")

    async def run_agent_stream(self, user_message: str) -> AsyncGenerator[str, None]:
        """
        Executes the LangGraph agent state machine stream.
        Streams text tokens back and updates conversation context in database.
        """
        self.interrupted = False
        
        # 1. Load context
        try:
            context = await load_conversation_context(self.session_id)
        except Exception as e:
            await self.send_log("ERROR", f"Failed to load session context: {str(e)}")
            yield f"Error: {str(e)}"
            return

        if not context:
            context = {}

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

        # Append new user message
        new_human_msg = HumanMessage(content=user_message)
        messages_history.append(new_human_msg)

        # Establish graph input state
        state = {
            "messages": messages_history,
            "session_id": self.session_id,
            "intent": intent,
            "extracted_entities": extracted_entities,
            "missing_fields": missing_fields,
            "confirmation_pending": confirmation_pending,
            "confirmed": confirmed,
            "tool_results": {},
            "error": None
        }

        # 3. Stream graph execution
        flat_state = dict(state)
        streamed_any = False
        await self.send_log("AGENT", "Starting LangGraph execution...")

        try:
            async for event in graph.astream_events(state, version="v1"):
                if self.interrupted:
                    await self.send_log("SYSTEM", "LangGraph streaming stopped by interruption.")
                    break
                
                kind = event.get("event")
                node_name = event.get("metadata", {}).get("langgraph_node")

                # Log node transitions
                if kind == "on_chain_start" and node_name:
                    # Avoid duplicate log messages for sub-chains
                    if event.get("name") == node_name:
                        await self.send_log("AGENT", f"Running node: {node_name}")

                # Log MCP Tool invocations
                elif kind == "on_tool_start":
                    tool_name = event.get("name")
                    tool_input = event["data"].get("input")
                    await self.send_log("TOOL", f"Calling tool {tool_name} with inputs: {tool_input}")

                elif kind == "on_tool_end":
                    tool_name = event.get("name")
                    tool_output = event["data"].get("output")
                    await self.send_log("TOOL", f"Tool {tool_name} returned: {str(tool_output)[:200]}")

                # Stream LLM response chunks
                elif kind == "on_chat_model_stream":
                    if node_name in ["followup_node", "confirmation_node", "execution_node", "error_node", "general_node"]:
                        content = event["data"]["chunk"].content
                        if content:
                            streamed_any = True
                            yield extract_text_content(content)

                # Capture node state updates
                elif kind == "on_chain_end" and node_name:
                    if event.get("name") == node_name:
                        output = event["data"].get("output")
                        if isinstance(output, dict):
                            for k, v in output.items():
                                if k == "messages":
                                    if isinstance(v, list):
                                        flat_state["messages"] = flat_state.get("messages", []) + v
                                    else:
                                        flat_state["messages"] = flat_state.get("messages", []) + [v]
                                else:
                                    flat_state[k] = v

        except asyncio.CancelledError:
            await self.send_log("SYSTEM", "LangGraph task cancelled due to barge-in.")
            raise
        except Exception as e:
            import traceback
            traceback.print_exc()
            await self.send_log("ERROR", f"Agent execution error: {str(e)}")
            yield f"Error occurred: {str(e)}"
            return

        # 4. Save updated context state if not interrupted
        if flat_state and not self.interrupted:
            # Fetch variables safely from accumulated flat_state
            messages = flat_state.get("messages", [])
            intent = flat_state.get("intent")
            extracted_entities = flat_state.get("extracted_entities", {})
            missing_fields = flat_state.get("missing_fields", [])
            confirmation_pending = flat_state.get("confirmation_pending", False)
            confirmed = flat_state.get("confirmed", False)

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
                await save_conversation_context(self.session_id, updated_context)
                await self.send_log("SYSTEM", "Conversation state persisted successfully.")
            except Exception as e:
                await self.send_log("ERROR", f"Failed to save session context: {str(e)}")

            # Yield last message as fallback if stream was empty
            if not streamed_any:
                last_ai_msg = None
                for msg in reversed(messages):
                    if msg.type == "ai":
                        last_ai_msg = msg
                        break
                if last_ai_msg:
                    yield extract_text_content(last_ai_msg.content)

    async def synthesize_voice_stream(self, text: str) -> AsyncGenerator[bytes, None]:
        """Queries the Kokoro TTS service over HTTP to get binary audio chunks."""
        try:
            async with self.http_client.stream(
                "POST",
                f"{TTS_SERVICE_URL}/tts",
                json={"text": text, "voice": "af_bella", "speed": 1.0},
                timeout=5.0
            ) as response:
                if response.status_code == 200:
                    async for chunk in response.aiter_bytes(chunk_size=1024):
                        if self.interrupted:
                            break
                        yield chunk
        except Exception as e:
            # Silence connection errors to allow clean client fallbacks
            pass

    async def cleanup(self):
        """Clean up session resources."""
        await self.http_client.aclose()
