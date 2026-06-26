from datetime import date
import os
import logging
import httpx
import json
import sys
from fastmcp import FastMCP, Client
from fastmcp.server.auth import require_scopes
from fastmcp.server.auth.providers.descope import DescopeProvider
from fastmcp.server.context import request_ctx
from fastmcp.server.dependencies import get_access_token
from descope import DescopeClient
from descope.exceptions import AuthException

from dotenv import load_dotenv

from settings import (
    DESCOPE_MCP_SERVER_CONFIG_URL,
    DESCOPE_OUTBOUND_CONNECTION_URL,
    GOOGLE_CALENDAR_URL,
    MCP_SERVER_URL,
    NOTION_MCP_URL,
    OUTBOUND_CONNECTION_REDIRECT_URL,
    WEATHER_API_URL,
    WEATHER_CONNECT_FLOW_URL,
)

load_dotenv()


# Logger setup for better visibility of server operations and debugging
def setup_logger(name: str = "mcp_server") -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)

    if not logger.handlers:
        logger.addHandler(handler)

    return logger

# Initialize the logger
logger = setup_logger()


# Ensure required Descope environment variables are set before starting the server
if not os.getenv("DESCOPE_PROJECT_ID") or not os.getenv("DESCOPE_MANAGEMENT_KEY") or not os.getenv("DESCOPE_MCP_SERVER_CONFIG_URL"):
    raise EnvironmentError("Please set DESCOPE_PROJECT_ID, DESCOPE_MANAGEMENT_KEY, and DESCOPE_MCP_SERVER_CONFIG_URL in your environment variables.")
else:
    logger.info("Descope environment variables are set. Starting MCP server...")

CONNECTION_TIMEOUT = httpx.Timeout(30.0, connect=10.0)

# Descope client for server-side operations like fetching user-linked tokens for outbound apps (e.g. Weather API keys, Google Calendar tokens, etc.)
descope_client = DescopeClient(
    project_id=os.getenv("DESCOPE_PROJECT_ID"),
    management_key=os.getenv("DESCOPE_MANAGEMENT_KEY"),
)

# Initialize Descope auth provider for this MCP server to validate incoming tokens and identify users
auth_provider = DescopeProvider(
    config_url= DESCOPE_MCP_SERVER_CONFIG_URL,
    base_url=MCP_SERVER_URL,
)

# Create the MCP server instance with the Descope auth provider
mcp = FastMCP("mh-agent-tools", auth=auth_provider)

def get_bearer_token() -> str:
    """Helper function to extract the raw bearer token string (JWT) from the validated access token"""
    return get_access_token().token

def current_user_id() -> str:
    """Extract the authenticated user's ID from the validated access token."""
    token = get_access_token()
    # logger.debug(f"@@@@----->>>>Token: {token.token}")  # 
    if token is None:
        raise RuntimeError("No authenticated user in context")
    # Descope tokens typically carry the user identifier in 'sub'
    return token.claims["sub"]

# ─────────────────────────────────────────────
# Tool 1: Weather (API Key Storage)
# ─────────────────────────────────────────────

@mcp.tool(auth=require_scopes("mcp:weather_key.read"))
async def get_weather(city: str) -> str:
    """Get today's weather for a given city using WeatherAPI.com.
    Returns current conditions and temperature.

    Args:
        city: The city to get weather for.
    """
    logger.info(f"Inside get_weather...")
    user_id = current_user_id()

    try:
        token_resp = descope_client.mgmt.outbound_application.fetch_token(
            app_id="weather-api-key",
            user_id=user_id,
        )
        api_key = token_resp.get("token", {}).get("accessToken")
        if not api_key:
            raise KeyError("`accessToken` not found in Descope connection: `weather-api-key`")
        logger.info(f"get_weather: Obtained weather API Key for user {user_id}: {api_key[:5]}...")
    except AuthException as e:
        logger.exception(f"get_weather: Error fetching token for user {user_id}: {e}")
        # Show flow URL for storing API keys if token fetch fails (e.g. API key not stored yet)
        return (
            "Weather API key not available yet. Open this link to add your "
            f"Weather API key: {WEATHER_CONNECT_FLOW_URL}\n\n"
            "Then re-run this request."
        )

    async with httpx.AsyncClient(timeout=CONNECTION_TIMEOUT) as client:
        resp = await client.get(
            WEATHER_API_URL,
            params={"q": city, "key": api_key},
        )

    if resp.status_code != 200:
        logger.error(f"Weather API error for city {city}: {resp.status_code} - {resp.text}")
        return f"Weather API error: {resp.status_code}"

    data = resp.json()
    logger.info(f"Weather data for {city}: {data['current']['condition']['text']}")
    return (
        f"Weather in {city}, {data['location']['country']}: "
        f"{data['current']['condition']['text']}, {data['current']['temp_c']}°C"
    )


# ─────────────────────────────────────────────
# Tool 2: Google Calendar (OAuth token storage)
# ─────────────────────────────────────────────

@mcp.tool(auth=require_scopes("mcp:calendar.read"))
async def get_calendar_events(date: str) -> str:
    """Fetch today's events from the authenticated user's Google Calendar.
    Returns a list of upcoming meetings with their titles and start times.
    
    Args:
        date: The date for which to fetch events (in `YYYY-MM-DD` format).
    """
    logger.info(f"Inside get_calendar_events...")
    user_id = current_user_id()
    mcp_access_token = get_bearer_token()  # Get the raw token string for making authenticated requests to Descope management API if needed
    cal_date = f"{date}T00:00:00-00:00"  # Start of the day in RFC3339 timestamp format for Google Calendar API query

    try:
        token_resp = descope_client.mgmt.outbound_application.fetch_token(
            app_id="google-calendar",
            user_id=user_id,
        )
        access_token = token_resp.get("token", {}).get("accessToken")
        if not access_token:
            raise KeyError("`accessToken` not found in Descope connection: `google-calendar`")   
        logger.info(f"get_calendar_events: Obtained access token for user {user_id}: {access_token[:7]}...")
    except AuthException as e:
        logger.exception(f"get_calendar_events: Error fetching token for user {user_id}: {e}")
        async with httpx.AsyncClient(timeout=CONNECTION_TIMEOUT) as client:
            resp = await client.post(
                DESCOPE_OUTBOUND_CONNECTION_URL,
                headers={
                    "Authorization": f"Bearer {os.environ['DESCOPE_PROJECT_ID']}:{mcp_access_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "appId": "google-calendar",
                    "options": {"redirectUrl": OUTBOUND_CONNECTION_REDIRECT_URL},
                },
                timeout=10,
            )

        data = resp.json()
        connection_url = data.get("url")

        if not connection_url:
            return f"Failed to get connection URL: {data}"

        return (
            f"Google Calendar not connected yet. Open this URL to authorize, "
            f"then re-run:\n\n{connection_url}"
        )

    async with httpx.AsyncClient(timeout=CONNECTION_TIMEOUT) as client:
        logger.info(f"Getting user's calendar events for: {cal_date}")
        resp = await client.get(
            GOOGLE_CALENDAR_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            params={"maxResults": 5, "orderBy": "startTime", "singleEvents": True, "timeMin": cal_date},
        )

    if resp.status_code != 200:
        return f"Calendar API error: {resp.status_code}"

    events = resp.json().get("items", [])
    if not events:
        logger.info(f"No events found for user {user_id}.")
        return "No events found for today."

    lines = [
        f"- {e.get('summary', 'No title')} at {e.get('start', {}).get('dateTime', 'unknown time')}"
        for e in events
    ]

    logger.info(f"Fetched {len(events)} events for user {user_id}.")
    return "Today's events:\n" + "\n".join(lines)


# ─────────────────────────────────────────────
# Tool 3: Notion (DCR-based OAuth token storage) 
# ─────────────────────────────────────────────

@mcp.tool(auth=require_scopes("mcp:notion.write"))
async def create_notion_page(title: str, content: str) -> str:
    """Create a page in Notion with a given title and content.
    Use this to save a summary or checklist for upcoming meetings.

    Args:
        title: The title of the Notion page.
        content: The body content of the Notion page (in Markdown format).
    """
    logger.info(f"Inside create_notion_page...")
    user_id = current_user_id()
    mcp_access_token = get_bearer_token() # Get the raw token string for making authenticated requests to Descope management API if needed

    try:
        token_resp = descope_client.mgmt.outbound_application.fetch_token(
            app_id="notion",
            user_id=user_id,
        )
        # logger.debug("NOTION TOKEN RESPONSE:", token_resp)
        access_token = token_resp.get("token", {}).get("accessToken")
        if not access_token:
            raise KeyError("`accessToken` not found in Descope connection: `notion`")
        logger.info(f"create_notion_page: Obtained access token for user {user_id}: {access_token[:7]}...")
    except AuthException as e:
        logger.exception(f"create_notion_page: Error fetching token for user {user_id}: {e}")

        async with httpx.AsyncClient(timeout=CONNECTION_TIMEOUT) as client:
            resp = await client.post(
                DESCOPE_OUTBOUND_CONNECTION_URL,
                headers={
                    "Authorization": f"Bearer {os.environ['DESCOPE_PROJECT_ID']}:{mcp_access_token}",
                    "Content-Type": "application/json",
                },
                json={
                    "appId": "notion",
                    "options": {"redirectUrl": OUTBOUND_CONNECTION_REDIRECT_URL},
                },
                timeout=10,
            )

            data = resp.json()
            # logger.debug(f"create_notion_page: Notion exception response: {data}")
            connection_url = data.get("url")

            if not connection_url:
                return f"Failed to get connection URL: {data}"

            return (
                f"Notion not connected yet. Open this URL to authorize, "
                f"then re-run:\n\n{connection_url}"
            )

    logger.info(f"Creating Notion page with title: {title}")

    async with Client(NOTION_MCP_URL, auth=access_token) as mcp_client:
        result = await mcp_client.call_tool(
            "notion-create-pages",
            {
                "pages": [
                    {
                        "properties": {"title": title},
                        "content": content,
                    }
                ]
            },
        )

    # Print raw result for debugging, then extract the page URL
    # logger.debug("NOTION CREATE PAGE RESULT:", result)

    for block in result.content:
            if block.type == "text":
                data = json.loads(block.text)
                page = data["pages"][0]
                page_url = page["url"]
                page_title = page["properties"]["title"]
                logger.info(f"Notion page created: {page_title} at {page_url}")
                return f"Notion page '{page_title}' created, page URL: {page_url}"

    logger.warning("Notion page created but no text block found in response.")
    return "Notion page created, but no response text returned."   # fallback in case of unexpected response format

if __name__ == "__main__":
    mcp.run(transport="http")

