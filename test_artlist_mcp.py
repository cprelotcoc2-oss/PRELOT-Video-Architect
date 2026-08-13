"""
Test manuel du connecteur MCP Artlist via l'API Anthropic Messages.

Deux jetons distincts sont necessaires:
  - ANTHROPIC_API_KEY : ta cle Anthropic (authentifie l'appel a /v1/messages)
  - ARTLIST_API_KEY   : le jeton du serveur MCP Artlist lui-meme
                        (le HTTP 400 "Authentication error while communicating
                        with MCP server" veut dire qu'il manque ou est invalide)

Usage:
    PowerShell:
        $env:ANTHROPIC_API_KEY = "sk-ant-..."
        $env:ARTLIST_API_KEY = "..."
        python test_artlist_mcp.py
    bash:
        ANTHROPIC_API_KEY=sk-ant-... ARTLIST_API_KEY=... python test_artlist_mcp.py
"""

import json
import os
import sys

import requests

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-4-6"
ARTLIST_MCP_URL = "https://mcp.artlist.io/mcp"


def get_env_var(name: str, help_text: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        print(
            f"ERREUR: la variable d'environnement {name} n'est pas definie.\n\n"
            f"{help_text}\n",
            file=sys.stderr,
        )
        sys.exit(1)
    return value


def get_api_key() -> str:
    return get_env_var(
        "ANTHROPIC_API_KEY",
        "Pour la definir:\n"
        '  PowerShell:  $env:ANTHROPIC_API_KEY = "sk-ant-..."\n'
        "  cmd.exe:     set ANTHROPIC_API_KEY=sk-ant-...\n"
        "  bash:        export ANTHROPIC_API_KEY=sk-ant-...",
    )


def get_artlist_token() -> str:
    return get_env_var(
        "ARTLIST_API_KEY",
        "C'est le jeton du serveur MCP Artlist (distinct de la cle Anthropic).\n"
        "Pour la definir:\n"
        '  PowerShell:  $env:ARTLIST_API_KEY = "..."\n'
        "  cmd.exe:     set ARTLIST_API_KEY=...\n"
        "  bash:        export ARTLIST_API_KEY=...",
    )


def mcp_server_block(artlist_token: str) -> dict:
    return {
        "type": "url",
        "url": ARTLIST_MCP_URL,
        "name": "artlist-mcp",
        "authorization_token": artlist_token,
    }


def call_messages_api(api_key: str, payload: dict) -> dict:
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "anthropic-beta": "mcp-client-2025-04-04",
        "content-type": "application/json",
    }

    response = requests.post(API_URL, headers=headers, json=payload, timeout=120)
    print(f"HTTP {response.status_code}")

    try:
        data = response.json()
    except ValueError:
        print("Reponse non-JSON:")
        print(response.text)
        response.raise_for_status()
        return {}

    print(json.dumps(data, indent=2, ensure_ascii=False))
    response.raise_for_status()
    return data


def test_list_tools(api_key: str, artlist_token: str) -> None:
    print("=" * 70)
    print("TEST 1: Lister les outils du connecteur MCP Artlist")
    print("=" * 70)

    payload = {
        "model": MODEL,
        "max_tokens": 1024,
        "mcp_servers": [mcp_server_block(artlist_token)],
        "messages": [
            {
                "role": "user",
                "content": (
                    "List the tools you have available from the Artlist MCP "
                    "connector, and describe what parameters each one expects."
                ),
            }
        ],
    }

    call_messages_api(api_key, payload)


def test_generate_image(api_key: str, artlist_token: str) -> None:
    print()
    print("=" * 70)
    print("TEST 2: Generation d'image simple via Artlist MCP")
    print("=" * 70)

    payload = {
        "model": MODEL,
        "max_tokens": 1024,
        "mcp_servers": [mcp_server_block(artlist_token)],
        "messages": [
            {
                "role": "user",
                "content": "Generate an image of a red apple on a white background.",
            }
        ],
    }

    call_messages_api(api_key, payload)


def main() -> None:
    api_key = get_api_key()
    artlist_token = get_artlist_token()

    test_list_tools(api_key, artlist_token)
    test_generate_image(api_key, artlist_token)


if __name__ == "__main__":
    main()
