# erp_ai/agents/nodes/execution_node.py
"""
Execution Node.
Design decisions:
- Connects dynamically to the MCP server using either `stdio` (launches server.py subprocess) or `sse` (connects via HTTP URL).
- Auto-discovers and wraps the MCP tools into LangChain BaseTool objects using dynamic Pydantic schema generation.
- Implements a manual tool-calling loop where Gemini 2.5 Flash executes the necessary database steps in order.
- Handles exceptions, logs actions, and updates the state's `tool_results` and `error` keys.
"""

import os
import json
import sys
from typing import Dict, Any, List, Type
from pydantic import BaseModel, Field, create_model
from langchain_core.tools import BaseTool
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage, ToolMessage

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.sse import sse_client

from agents.nodes.intent_node import get_llm

# =====================================================================
# DYNAMIC SCHEMA TRANSLATION
# =====================================================================

def json_schema_to_pydantic(name: str, schema_dict: dict) -> Type[BaseModel]:
    """Dynamically convert a JSON schema representation into a Pydantic V2 Model class."""
    properties = schema_dict.get("properties", {})
    required = schema_dict.get("required", [])
    
    fields = {}
    for field_name, field_info in properties.items():
        field_type = Any
        type_str = field_info.get("type")
        
        if type_str == "string":
            field_type = str
        elif type_str == "integer":
            field_type = int
        elif type_str == "number":
            field_type = float
        elif type_str == "boolean":
            field_type = bool
        elif type_str == "array":
            field_type = List[dict]
        elif type_str == "object":
            field_type = dict
            
        description = field_info.get("description", "")
        
        # Handle default value and required fields
        if field_name in required:
            default = ...
        else:
            default = field_info.get("default", None)
            
        fields[field_name] = (field_type, Field(default=default, description=description))
        
    return create_model(name, **fields)


class MCPClientTool(BaseTool):
    """LangChain wrapper tool that executes a call against a remote/stdio MCP session."""
    name: str
    description: str
    mcp_session: Any
    args_schema: Any = None
    
    async def _arun(self, **kwargs) -> str:
        try:
            # Pydantic may wrap lists or items, so extract raw values
            # Ensure line items in orders are parsed as list of dicts/inputs
            for k, v in list(kwargs.items()):
                if isinstance(v, list):
                    processed_list = []
                    for item in v:
                        if hasattr(item, "model_dump"):
                            processed_list.append(item.model_dump())
                        else:
                            processed_list.append(item)
                    kwargs[k] = processed_list
            
            result = await self.mcp_session.call_tool(self.name, kwargs)
            texts = []
            for item in result.content:
                if hasattr(item, "text"):
                    texts.append(item.text)
                elif isinstance(item, dict) and "text" in item:
                    texts.append(item["text"])
                else:
                    texts.append(str(item))
            return "\n".join(texts)
        except Exception as e:
            return f"Error executing tool {self.name}: {str(e)}"
            
    def _run(self, **kwargs) -> str:
        raise NotImplementedError("MCP tools only support async execution.")

# =====================================================================
# SYSTEM PROMPT
# =====================================================================

EXECUTION_SYSTEM_PROMPT = """You are an ERP Execution Agent. Your task is to perform the database operations to fulfill the user's intent: {intent}.
The collected transaction details are: {entities}.

You must use the provided tools to search, validate, and create records as needed.
Follow this logic flow:
1. For "create_sales_order":
   - Search for the customer ID by name using `search_customer_by_name(name=customer_name)`. If multiple found, choose the best match. If none found, fail.
   - For each item, search for the item ID using `search_item_by_name(name=item_name)` and check its stock using `validate_stock(item_id=..., requested_qty=...)`.
   - Assemble the line_items parameter (which is a list of object containing item_id and quantity) and call `create_sales_order(customer_id=..., order_date=..., delivery_date=..., warehouse=..., payment_terms=..., line_items=...)`.
   - After creation, log the success status using `log_action(action_type="create_sales_order", form_name="create_sales_order", user_input=..., ai_response=..., status="success")`.
2. For "create_customer":
   - Execute `create_customer(customer_name=..., city=..., state=..., phone=..., email=..., gst_number=..., address=..., country=...)`.
   - Log the success using `log_action(action_type="create_customer", form_name="create_customer", status="success", ...)`.
3. For "create_item":
   - Execute `create_item(item_name=..., price=..., stock_qty=..., unit=...)`.
   - Log the success using `log_action(action_type="create_item", form_name="create_item", status="success", ...)`.

If any tool throws an error or a validation fails (e.g. out of stock), call `log_action` with status="error" explaining the issue, and output the failure message.
Do not invoke tools unnecessarily. Only execute what is needed to complete the intent.
Once successfully completed, write a final summary message detailing what database records were created (IDs, codes, totals, and statuses).
CRITICAL: Since this is Voice Mode, keep your final response extremely brief, punchy, and conversational (limit to 1-2 short sentences maximum). Speak directly like a human in a real-time conversation (e.g. 'I have successfully created sales order number SO-0005 with total 5,000 rupees.'). Do not output long lists or bullet points.
"""

# =====================================================================
# MAIN NODE FUNCTION
# =====================================================================

async def execution_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Execute the ERP data entry transaction.
    """
    # Verify the user has confirmed
    if not state.get("confirmed"):
        return {}

    intent = state.get("intent")
    extracted_entities = state.get("extracted_entities", {})
    session_id = state.get("session_id", "default_session")

    # Connect to the MCP Server
    mcp_mode = os.getenv("MCP_SERVER_MODE", "stdio").lower()
    
    if mcp_mode == "sse":
        server_url = os.getenv("MCP_SERVER_URL", "http://localhost:8001/sse")
        # Run SSE Client context
        async with sse_client(server_url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await _run_execution_loop(state, session, intent, extracted_entities)
    else:
        # Run STDIO Client context
        # Walk up to find the root folder of python command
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
                return await _run_execution_loop(state, session, intent, extracted_entities)


async def _run_execution_loop(
    state: Dict[str, Any],
    session: ClientSession,
    intent: str,
    extracted_entities: dict
) -> Dict[str, Any]:
    """Run the LLM execution tool-calling loop using the active MCP session."""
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
        return {
            "error": f"Failed to list and wrap MCP tools: {str(e)}",
            "confirmed": False
        }

    # 2. Build the LLM execution state
    llm = get_llm()
    # Bind the langchain tools to the model
    llm_with_tools = llm.bind_tools(langchain_tools)

    sys_prompt = EXECUTION_SYSTEM_PROMPT.format(
        intent=intent,
        entities=json.dumps(extracted_entities, indent=2)
    )

    execution_messages = [
        SystemMessage(content=sys_prompt),
        HumanMessage(content="Proceed with database execution.")
    ]

    tool_execution_results = {}
    error_occurred = None
    final_ai_msg = None

    # Max tool execution loop iterations
    max_turns = 10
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
                    
                    # Inspect if tool returned error message format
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

    # If completed or failed, format result state
    if error_occurred:
        return {
            "error": error_occurred,
            "tool_results": tool_execution_results,
            "confirmed": False  # Re-evaluate
        }
        
    ai_response = final_ai_msg.content if final_ai_msg else "Database update completed successfully."
    
    # We clear the active intent & entities upon successful execution to reset the state machine
    return {
        "messages": [AIMessage(content=ai_response)],
        "tool_results": tool_execution_results,
        "intent": None,
        "extracted_entities": {},
        "missing_fields": [],
        "confirmed": False,
        "confirmation_pending": False,
        "error": None
    }
