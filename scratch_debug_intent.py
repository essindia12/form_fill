import os
import asyncio
from dotenv import load_dotenv, find_dotenv
from langchain_core.messages import HumanMessage, AIMessage

# Load real environment variables
load_dotenv(find_dotenv())

from agents.graph import graph

async def main():
    # Turn 1: User asks to create a sales order
    state1 = {
        "messages": [
            HumanMessage(content="I want to create a sales order for priya enterprises")
        ],
        "session_id": "test_debug_1",
        "intent": None,
        "extracted_entities": {},
        "missing_fields": [],
        "confirmation_pending": False,
        "confirmed": False,
        "tool_results": {},
        "error": None
    }
    
    print("--- Turn 1 Execution ---")
    res1 = await graph.ainvoke(state1)
    print("Intent classified:", res1.get("intent"))
    print("Extracted entities:", res1.get("extracted_entities"))
    print("Missing fields:", res1.get("missing_fields"))
    print("Last message:", res1["messages"][-1].content)
    print()
    
    # Turn 2: User provides details
    # Suppose the user said: "5 laptops, Delhi warehouse, payment net 30, deliver tomorrow"
    state2 = {
        "messages": res1["messages"] + [
            HumanMessage(content="5 laptops, Delhi warehouse, payment net 30, deliver tomorrow")
        ],
        "session_id": "test_debug_1",
        "intent": res1.get("intent"),
        "extracted_entities": res1.get("extracted_entities"),
        "missing_fields": res1.get("missing_fields"),
        "confirmation_pending": False,
        "confirmed": False,
        "tool_results": {},
        "error": None
    }
    
    print("--- Turn 2 Execution ---")
    res2 = await graph.ainvoke(state2)
    print("Intent classified:", res2.get("intent"))
    print("Extracted entities:", res2.get("extracted_entities"))
    print("Missing fields:", res2.get("missing_fields"))
    print("Last message:", res2["messages"][-1].content)

if __name__ == "__main__":
    asyncio.run(main())
