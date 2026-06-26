import asyncio
import argparse
import os
from datetime import datetime
from dotenv import load_dotenv

from llama_index.tools.mcp import BasicMCPClient, McpToolSpec
from llama_index.core.agent.workflow import ReActAgent
from llama_index.llms.openai import OpenAI
from get_user_token import get_access_token
from settings import MCP_SERVER_ENDPOINT_URL

load_dotenv()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="AI-powered daily planner using weather, Google Calendar, and Notion. (Descope + LlamaIndex Agent)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "--city", "-c",
        type=str,
        default="Pune",
        help="City name to fetch weather for.",
    )
    return parser.parse_args()


async def main():
    args = parse_args()
    city_name = args.city

    # Authenticate with Descope and get an access token for calling MCP server tools
    access_token = await get_access_token()
    today: str = datetime.now().strftime("%A, %d %B %Y")

    prompt = (
        f"Help me plan my day for {today}."
        f"First, check the current weather in {city_name}. "
        "If the Weather API key is not available, show an appropriate message with the link to add it, and do NOT proceed further.\n\n"
        f"Then fetch my Google Calendar events for today ({today}), ignore past events/tasks. "
        "If Calendar isn't authorized yet, open the authorization link, complete the flow using the code from the redirect URL, then fetch the events again.\n\n"
        "Using the weather and calendar information, create a Notion page with valid markdown content, "
        f"titled 'Plan for: {today}', that includes:\n"
        f"- **Weather in {city_name}**: current conditions and any precautions (e.g. carry an umbrella, dress warmly, stay hydrated)\n"
        "- **Today's Schedule**: a clear timeline of meetings/events with start times\n"
        "- **Focus Blocks**: suggested free time slots for deep work, based on gaps between meetings\n"
        "- **Priority To-Do List**: a short actionable list for the day, ordered by importance\n\n"
        "If Notion isn't authorized yet, open the authorization link, complete the flow using the code from the redirect URL, then create the page again.\n\n"
        "Once the Notion page is created, share the page URL.\n\n"
        "If any of the tools (Weather, Calendar, Notion) is not available on the MCP server, just notify and ignore it."
    )

    # Authorize with MCP server and obtain tools
    mcp_client = BasicMCPClient(
       MCP_SERVER_ENDPOINT_URL,
        headers={"Authorization": f"Bearer {access_token}"}
    )

    mcp_tool_spec = McpToolSpec(client=mcp_client)
    tools = await mcp_tool_spec.to_tool_list_async()
    print(f"Total tools available on the MCP server: {len(tools)}")
    
    agent_llm = OpenAI(model="gpt-5.4", api_key=os.getenv("OPENAI_API_KEY"))

    agent = ReActAgent(
        name="MH-Llama-Agent",
        llm=agent_llm,
        tools=tools,
        system_prompt="You're a helpful daily planning assistant."
    )
    response = await agent.run(user_msg=prompt)
    print(response)


asyncio.run(main())


# async def main():
#     # Authenticate with Descope and get an access token for calling MCP server tools
#     access_token = await get_access_token()

#     # Bearer token
#     mcp_client = BasicMCPClient(
#         "http://localhost:8000/mcp",
#         headers={"Authorization": f"Bearer {access_token}"}
#     )

#     mcp_tool_spec = McpToolSpec(client=mcp_client)
#     tools = await mcp_tool_spec.to_tool_list_async()
#     print(f"Available ({len(tools)}) tools on MCP server:")
#     for tool in tools:
#         print(f" - {tool.metadata.name}: {tool.metadata.description}")
#         if "get_weather" == tool.metadata.name:
#             result = await tool.acall(city="Pune")
#             print(result)

# asyncio.run(main())

