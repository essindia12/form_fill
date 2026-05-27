# erp_ai/agents/nodes/general_node.py
"""
General Query Node.
Design decisions:
- Handles read-only queries (e.g. listing customers, searching item stock, looking up orders) and general chat.
- Discovers and wraps the MCP tools using definitions from execution_node.py.
- Binds tools to Gemini and runs a tool-calling loop to retrieve the requested information.
- Resets transaction-specific states (intent, entities, flags) to transition clean out of creation workflows.
"""

import os
import json
from typing import Dict, Any
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.sse import sse_client

from agents.nodes.intent_node import get_llm
from agents.nodes.execution_node import json_schema_to_pydantic, MCPClientTool

async def general_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Handle general inquiries, greetings, or database read operations.
    """
    messages = state.get("messages", [])
    
    # Connect to the MCP Server
    mcp_mode = os.getenv("MCP_SERVER_MODE", "stdio").lower()
    
    if mcp_mode == "sse":
        server_url = os.getenv("MCP_SERVER_URL", "http://localhost:8001/sse")
        async with sse_client(server_url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await _run_general_loop(state, session, messages)
    else:
        erp_ai_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        server_path = os.path.join(erp_ai_dir, "mcp_server", "server.py")
        
        server_params = StdioServerParameters(
            command="python",
            args=[server_path],
            env={
                **os.environ,
                "MCP_SERVER_MODE": "stdio",
                "PYTHONPATH": erp_ai_dir
            }
        )
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await _run_general_loop(state, session, messages)


async def _run_general_loop(
    state: Dict[str, Any],
    session: ClientSession,
    messages: list
) -> Dict[str, Any]:
    """Execute the tool-calling loop for read-only database lookup or chat response."""
    # 1. Discover tools and wrap them in LangChain BaseTool instances
    try:
        tools_response = await session.list_tools()
        langchain_tools = []
        for tool in tools_response.tools:
            args_model = json_schema_to_pydantic(f"{tool.name}Schema", tool.inputSchema)
            lc_tool = MCPClientTool(
                name=tool.name,
                description=tool.description,
                mcp_session=session,
                args_schema=args_model
            )
            langchain_tools.append(lc_tool)
    except Exception as e:
        langchain_tools = []

    # 2. Build the LLM execution state
    llm = get_llm()
    if langchain_tools:
        llm_with_tools = llm.bind_tools(langchain_tools)
    else:
        llm_with_tools = llm

    sys_prompt = """You are a helpful, professional ERP Assistant.
You behave like a smart human analyst and speak in a friendly, conversational tone.
You have access to the ERP database tools to search customers, items, and orders.
You CAN list all customers or all items by calling `search_customer_by_name(name="")` or `search_item_by_name(name="")` with an empty string. Never say you cannot list all items or customers; simply call the search tools with name="" to retrieve them.
You CAN perform complex data analysis (such as summarizing customer buying behavior, analyzing sales statistics, or identifying popular items). 
To analyze or discuss a customer's buying behavior, use the database tools to first search for the customer by name, get their customer ID, and then retrieve all their sales orders using search_orders_by_customer(customer_id=...). You can then look at the line items, calculate totals, and describe their purchasing patterns.
CRITICAL: Since this is Voice Mode, keep your response extremely brief, punchy, and conversational (limit to 1-2 short sentences maximum). Speak directly like a human in a quick real-time conversation. Do NOT write markdown tables, bulleted dash lists, or complex formatting symbols. Describe data and statistics conversationally.
If the user's message is a greeting or a general conversational question, reply politely in a human, conversational manner.
"""

    execution_messages = [
        SystemMessage(content=sys_prompt)
    ]
    # Add recent messages for context
    for msg in messages[-6:]:
        execution_messages.append(msg)

    tool_execution_results = {}
    error_occurred = None
    final_ai_msg = None

    # Max tool execution loop iterations
    max_turns = 5
    for turn in range(max_turns):
        try:
            response = await llm_with_tools.ainvoke(execution_messages)
            
            # Check if there are tool calls to perform
            if not response.tool_calls:
                final_ai_msg = response
                break

            # Append the LLM message requesting tool calls
            execution_messages.append(response)

            # Process tool calls
            for tool_call in response.tool_calls:
                tool_name = tool_call["name"]
                tool_args = tool_call["args"]
                tool_id = tool_call["id"]

                # Find tool
                tool = next((t for t in langchain_tools if t.name == tool_name), None)
                if tool:
                    result_str = await tool.ainvoke(tool_args)
                    tool_execution_results[tool_name] = result_str
                    if "Error" in result_str or "Failed" in result_str:
                        error_occurred = result_str
                else:
                    result_str = f"Error: Tool '{tool_name}' not discovered on server."
                    error_occurred = result_str

                # Append ToolMessage result
                execution_messages.append(
                    ToolMessage(
                        content=result_str,
                        tool_call_id=tool_id,
                        name=tool_name
                    )
                )

        except Exception as e:
            error_occurred = f"LLM execution invocation failed: {str(e)}"
            break

    # Format result state
    ai_response = final_ai_msg.content if final_ai_msg else "I couldn't retrieve the details at this time."
    if error_occurred and not final_ai_msg:
        ai_response = f"⚠️ Error: {error_occurred}"

    # Clear context when escaping creation workflow to prevent stuck states
    return {
        "messages": [AIMessage(content=ai_response)],
        "intent": None,
        "extracted_entities": {},
        "missing_fields": [],
        "confirmed": False,
        "confirmation_pending": False,
        "error": None
    }
