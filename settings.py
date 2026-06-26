"""Centralized URL/endpoint configuration for the Descope Llama Agent.

All URLs used across the project live here — including those sourced from
environment variables — so the other modules simply import what they need.
"""

import os

from dotenv import load_dotenv

load_dotenv()


# ── URLs sourced from environment variables ───────────────────────────────────

# Descope MCP server OIDC discovery URL.
# Format: https://api.descope.com/v1/apps/{project_id}/{MCP_server_id}/.well-known/openid-configuration
DESCOPE_MCP_SERVER_CONFIG_URL = os.getenv("DESCOPE_MCP_SERVER_CONFIG_URL")

# Public base URL where this MCP server is reachable.
MCP_SERVER_URL = os.getenv("MCP_SERVER_URL", "http://127.0.0.1:8000")

# Full MCP endpoint URL exposed by the server (base + "/mcp").
MCP_SERVER_ENDPOINT_URL = f"{MCP_SERVER_URL}/mcp"

# Descope project id — used to build some of the URLs below.
DESCOPE_PROJECT_ID = os.getenv("DESCOPE_PROJECT_ID")


# ── Descope API URLs ──────────────────────────────────────────────────────────

DESCOPE_OUTBOUND_CONNECTION_URL = "https://api.descope.com/v1/mgmt/outbound/app/connect"

WEATHER_CONNECT_FLOW_URL = (
    f"https://api.descope.com/login/{DESCOPE_PROJECT_ID}?flow=connect-weather-api-key"
)

# Redirect URL used when initiating outbound app connections.
OUTBOUND_CONNECTION_REDIRECT_URL = "http://localhost/"


# ── Third-party API URLs ──────────────────────────────────────────────────────

WEATHER_API_URL = "https://api.weatherapi.com/v1/current.json"
GOOGLE_CALENDAR_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
NOTION_MCP_URL = "https://mcp.notion.com/mcp"


# ── Local OAuth client URLs (get_user_token.py) ───────────────────────────────

REDIRECT_URI = "http://127.0.0.1:8765/callback"
RESOURCE = "http://127.0.0.1:8000/mcp"
