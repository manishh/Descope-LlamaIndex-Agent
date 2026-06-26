# LlamaIndex-based Agent with Descope: AI Daily Planner

An AI-powered **daily planner** built on a [LlamaIndex](https://www.llamaindex.ai/) `ReActAgent` that talks to a custom **MCP (Model Context Protocol) server**. The server exposes three tools: **Weather**, **Google Calendar**, and **Notion**, and it is fully secured with [Descope](https://www.descope.com/):

- **Inbound auth** — the MCP server validates OAuth access tokens issued by Descope, so only authenticated users can call its tools.
- **Outbound auth** — the server uses Descope **Outbound Apps** to securely store and retrieve each user's third-party credentials (a WeatherAPI key, a Google Calendar OAuth token, and a Notion OAuth token) — no secrets are hard-coded or handled by the agent.

Given a city, the agent checks today's weather, reads your Google Calendar, and writes a structured "Plan for the day" page into Notion.

---

## How it works

```mermaid
flowchart TD
    subgraph local["Local machine"]
        agent["run_llama_agent.py<br/>(LlamaIndex ReActAgent)"]
        token["get_user_token.py<br/>DCR + PKCE flow<br/>cached in .cache/"]
        server["mcp_server.py<br/>(FastMCP server)"]
    end

    descope["Descope<br/>OIDC auth +<br/>outbound credential broker"]

    subgraph third["Third-party services"]
        weather["Weather API"]
        gcal["Google Calendar API"]
        notion["Notion MCP"]
    end

    agent <--->|"① requests token" | token
    token <-.->|"① browser login<br/>(mints OAuth token)"| descope
    agent -->|"② MCP over HTTP :8000<br/>Bearer (Descope OAuth token)"| server
    server -->|"③ validate token"| descope
    server -->|"④ fetch_token(app_id, user_id)"| descope
    descope -.->|"user-linked credentials"| server
    server -->|"⑤ get_weather<br/>(API key)"| weather
    server -->|"⑤ get_calendar_events<br/>(OAuth)"| gcal
    server -->|"⑤ create_notion_page<br/>(DCR-OAuth)"| notion
```

1. **`run_llama_agent.py`** obtains a user access token from Descope (via `get_user_token.py`), connects to the MCP server with that token as a `Bearer` credential, and loads the server's tools into a LlamaIndex `ReActAgent`.
2. The agent runs a daily-planner prompt that orchestrates the three tools in sequence: weather → calendar → Notion page.
3. **`mcp_server.py`** authenticates each incoming request against Descope and, per tool, pulls the relevant third-party credential from a Descope **Outbound App**. If a credential is missing, the tool returns an authorization link the user can open to connect that service, then re-run.

---

## Repository layout

| File | Purpose |
| --- | --- |
| [run_llama_agent.py](run_llama_agent.py) | The agent app. Authenticates, loads MCP tools, builds the `ReActAgent`, and runs the daily-planner prompt. Accepts a `--city` argument. |
| [mcp_server.py](mcp_server.py) | The FastMCP HTTP server (`mh-agent-tools`). Defines the `get_weather`, `get_calendar_events`, and `create_notion_page` tools, secured with the Descope auth provider. |
| [get_user_token.py](get_user_token.py) | Local OAuth client. Performs Dynamic Client Registration (DCR) + browser-based PKCE flow against Descope, caches/refreshes tokens in `.cache/descope_credentials.json`. |
| [settings.py](settings.py) | Centralized URLs/endpoints (Descope, WeatherAPI, Google Calendar, Notion, local OAuth client). |
| [descope_flows/connect-weather-api-key.json](descope_flows/connect-weather-api-key.json) | Exported Descope **Flow** definition for collecting and storing a user's WeatherAPI key. Import this into your Descope project. |
| [requirements.txt](requirements.txt) | Python dependencies. |
| [env.example](env.example) | Template for the environment variables (copy to `.env`). |

---

## The MCP tools

| Tool | Required scope | Outbound App (Descope) | What it does |
| --- | --- | --- | --- |
| `get_weather(city)` | `mcp:weather_key.read` | `weather-api-key` | Fetches the user's stored WeatherAPI.com key and returns current conditions and temperature for the city. If no key is stored, returns the Descope flow link to add one. |
| `get_calendar_events(date)` | `mcp:calendar.read` | `google-calendar` | Reads upcoming events from the user's primary Google Calendar for the given `YYYY-MM-DD`. If not connected, returns an OAuth authorization URL. |
| `create_notion_page(title, content)` | `mcp:notion.write` | `notion` | Creates a Notion page (Markdown content) via Notion's hosted MCP server. If not connected, returns an OAuth authorization URL. |

---

## Prerequisites

- **Python 3.11+**
- A **Descope** project ([sign up free](https://www.descope.com/)) with:
  - A **Management Key** (Project Settings → Management Keys).
  - An **MCP server / inbound app** configured (this provides the OIDC discovery URL used below) with the scopes `mcp:weather_key.read`, `mcp:calendar.read`, and `mcp:notion.write`.
  - **Outbound Apps** named exactly `weather-api-key`, `google-calendar`, and `notion`.
  - The **Connect Weather API Key** flow imported from [descope_flows/connect-weather-api-key.json](descope_flows/connect-weather-api-key.json).
- An **OpenAI API key** (the agent uses an OpenAI model — see [run_llama_agent.py](run_llama_agent.py)).
- A **WeatherAPI.com** account/key (entered by the user through the Descope flow, not stored in the repo).
- Google Calendar and Notion connections, authorized on first use through the links the tools return.

---

## Setup

### 1. Install dependencies

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment variables

Copy the template and fill in your values:

```bash
cp env.example .env
```

`.env` should contain:

```dotenv
# Public base URL where the MCP server is reachable
MCP_SERVER_URL=http://127.0.0.1:8000

# Descope credentials
DESCOPE_PROJECT_ID=your_descope_project_id
DESCOPE_MANAGEMENT_KEY=your_descope_management_key

# Descope MCP server OIDC discovery URL, in the form:
# https://api.descope.com/v1/apps/{project_id}/{mcp_server_id}/.well-known/openid-configuration
DESCOPE_MCP_SERVER_CONFIG_URL=your_mcp_server_config_url

# OpenAI key used by the LlamaIndex agent
OPENAI_API_KEY=your_openai_api_key
```

> **Note:** the agent's LLM is configured in [run_llama_agent.py](run_llama_agent.py) (`OpenAI(model="gpt-5.4", ...)`). Adjust the model name there to one your OpenAI account has access to.

---

## Running it

You'll need **two terminals**: one for the MCP server, one for the agent.

### Terminal 1 — start the MCP server

```bash
python mcp_server.py
```

This launches the FastMCP server over HTTP (default `http://127.0.0.1:8000`, MCP endpoint at `/mcp`). It will refuse to start unless `DESCOPE_PROJECT_ID`, `DESCOPE_MANAGEMENT_KEY`, and `DESCOPE_MCP_SERVER_CONFIG_URL` are set.

### Terminal 2 — run the agent

```bash
python run_llama_agent.py --city "London"
```

`--city` / `-c` defaults to `Pune` if omitted.

On the **first run**, a browser window opens for you to log in to Descope (the local OAuth flow uses a temporary callback server on `http://127.0.0.1:8765/callback`). After login, the token is cached in `.cache/descope_credentials.json` and silently refreshed on subsequent runs.

### First-run authorizations

The very first time, your third-party services won't be connected yet. The agent will surface the relevant links:

1. **Weather** — open the returned Descope flow link, sign in, and paste your WeatherAPI.com key.
2. **Google Calendar** — open the returned authorization URL and grant calendar read access.
3. **Notion** — open the returned authorization URL and grant access to the target workspace.

Re-run the agent after connecting each service. Once all three are connected, the agent completes end-to-end and prints the URL of the generated Notion page.

### Test just your access token (optional)

```bash
python get_user_token.py
```

Runs the auth flow standalone and prints a truncated access token — useful for verifying your Descope setup before involving the agent.

---

## What the output looks like

The agent produces a Notion page titled **"Plan for: \<today's date\>"** containing:

- **Weather** — current conditions for your city plus practical precautions (umbrella, hydration, etc.).
- **Today's Schedule** — a timeline of your calendar meetings/events with start times.
- **Focus Blocks** — suggested deep-work slots based on gaps between meetings.
- **Priority To-Do List** — a short, importance-ordered action list.

The page URL is printed to the console when done.

---

## Troubleshooting

- **`EnvironmentError: Please set DESCOPE_PROJECT_ID ...`** — required variables are missing from `.env`. Make sure the `.env` file is in the project root.
- **Browser doesn't open / login loops** — delete `.cache/descope_credentials.json` to force a fresh OAuth flow.
- **A tool keeps returning an authorization link** — the corresponding Descope Outbound App (`weather-api-key`, `google-calendar`, or `notion`) isn't connected for your user yet; follow the link and complete the connection, then re-run.
- **Model errors from OpenAI** — change the model name in [run_llama_agent.py](run_llama_agent.py) to one available on your account.
- **`Calendar API error` / `Weather API error`** — the stored token/key may be invalid or expired; reconnect the service.

---

## Security notes

- Third-party secrets (WeatherAPI key, Google/Notion OAuth tokens) are stored and managed by **Descope Outbound Apps** and fetched server-side at call time — they never live in this repo or pass through the agent prompt.
- Every MCP tool enforces a Descope **scope** (`require_scopes(...)`), so a token is only as powerful as the scopes it was granted.
- `.env` and `.cache/` are git-ignored. Do not commit credentials.

---

**Author:** Manish Hatwalne