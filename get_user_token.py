import asyncio
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import httpx
from authlib.integrations.httpx_client import AsyncOAuth2Client
from dotenv import load_dotenv

from settings import DESCOPE_MCP_SERVER_CONFIG_URL, REDIRECT_URI, RESOURCE

load_dotenv()


if not DESCOPE_MCP_SERVER_CONFIG_URL:
   raise EnvironmentError("Please set DESCOPE_MCP_SERVER_CONFIG_URL in your environment variables.")

CACHE_FILE = ".cache/descope_credentials.json"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _load_cache() -> dict:
    if os.path.exists(CACHE_FILE):
        with open(CACHE_FILE) as f:
            return json.load(f)
    return {}


def _save_cache(data: dict):
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    with open(CACHE_FILE, "w") as f:
        json.dump(data, f, indent=2)


async def _discover() -> dict:
    """Fetch and cache OIDC endpoints from discovery URL."""
    cache = _load_cache()
    if "endpoints" in cache:
        return cache["endpoints"]

    async with httpx.AsyncClient() as client:
        resp = await client.get(DESCOPE_MCP_SERVER_CONFIG_URL)
    resp.raise_for_status()
    config = resp.json()

    endpoints = {
        "authorization_endpoint": config["authorization_endpoint"],
        "token_endpoint":         config["token_endpoint"],
        "registration_endpoint":  config["registration_endpoint"],
    }

    cache["endpoints"] = endpoints
    _save_cache(cache)
    return endpoints


async def _get_or_register_client(registration_endpoint: str) -> str:
    cache = _load_cache()
    if "client_id" in cache:
        return cache["client_id"]

    async with httpx.AsyncClient() as http:
        resp = await http.post(
            registration_endpoint,
            json={
                "client_name":                "MH-llama-descope-MCP-client",
                "redirect_uris":              [REDIRECT_URI],
                "token_endpoint_auth_method": "none",
                "grant_types":                ["authorization_code", "refresh_token"],
                "response_types":             ["code"],
            },
        )
    resp.raise_for_status()
    client_id = resp.json()["client_id"]

    cache["client_id"] = client_id
    _save_cache(cache)
    print(f"Registered new DCR client: {client_id[:12]}...")
    return client_id


def _catch_redirect_code() -> str:
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            result["code"] = parse_qs(urlparse(self.path).query)["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Login complete, you can close this tab.")

        def log_message(self, *a):
            pass

    HTTPServer(("127.0.0.1", 8765), Handler).handle_request()
    return result["code"]


def _cache_token(token: dict):
    cache = _load_cache()
    cache.update({
        "access_token":  token["access_token"],
        "refresh_token": token.get("refresh_token", cache.get("refresh_token")),
        "expires_at":    time.time() + token.get("expires_in", 3600),
    })
    _save_cache(cache)


async def _full_browser_flow(client_id: str, auth_endpoint: str, token_endpoint: str) -> str:
    code_verifier = secrets.token_urlsafe(64)
    client = AsyncOAuth2Client(
        client_id=client_id,
        redirect_uri=REDIRECT_URI,
        code_challenge_method="S256",
    )
    uri, _ = client.create_authorization_url(
        auth_endpoint,
        code_verifier=code_verifier,
        resource=RESOURCE,
    )
    print("Authorizing (see your browser)...")
    webbrowser.open(uri)

    code = await asyncio.get_event_loop().run_in_executor(None, _catch_redirect_code)
    token = await client.fetch_token(
        token_endpoint,
        code=code,
        code_verifier=code_verifier,
        resource=RESOURCE,
        include_client_id=True,
    )
    _cache_token(token)
    return token["access_token"]


async def _refresh_flow(client_id: str, token_endpoint: str, refresh_token: str) -> str:
    client = AsyncOAuth2Client(client_id=client_id)
    token = await client.refresh_token(
        token_endpoint,
        refresh_token=refresh_token,
    )
    _cache_token(token)
    print("Token refreshed silently.")
    return token["access_token"]


# ── Public API ────────────────────────────────────────────────────────────────

async def get_access_token() -> str:
    cache     = _load_cache()
    endpoints = await _discover()

    # 1. Return cached token if still valid (with 60s buffer)
    if cache.get("access_token") and cache.get("expires_at", 0) > time.time() + 60:
        print("Using cached access token.")
        return cache["access_token"]

    client_id = await _get_or_register_client(endpoints["registration_endpoint"])

    # 2. Try silent refresh if we have a refresh token
    if cache.get("refresh_token"):
        try:
            return await _refresh_flow(client_id, endpoints["token_endpoint"], cache["refresh_token"])
        except Exception as e:
            print(f"Refresh failed ({e}), falling back to browser flow...")

    # 3. Full browser-based OAuth flow
    return await _full_browser_flow(client_id, endpoints["authorization_endpoint"], endpoints["token_endpoint"])


if __name__ == "__main__":
    token = asyncio.run(get_access_token())
    print(f"Access token: {token[:12]}...")