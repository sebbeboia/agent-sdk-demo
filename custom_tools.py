"""custom_tools.py — gi agenten dine EGNE verktøy (in-process MCP-server).

Kjør:  python custom_tools.py

Med @tool + create_sdk_mcp_server lager du verktøy som kjører i samme
Python-prosess (ingen subprosess, ingen nettverk). Agenten velger selv når
den skal kalle dem. Her: et lite "KV-lager" i minnet + en tidsfunksjon.
"""

import asyncio
from datetime import datetime, timezone
from typing import Any

from claude_agent_sdk import (
    query,
    tool,
    create_sdk_mcp_server,
    ClaudeAgentOptions,
    AssistantMessage,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
)

MODEL = "claude-opus-5-5"

# --- Enkel tilstand verktøyene deler ---
_STORE: dict[str, str] = {}


@tool("kv_set", "Lagre en verdi under en nøkkel", {"key": str, "value": str})
async def kv_set(args: dict[str, Any]) -> dict[str, Any]:
    _STORE[args["key"]] = args["value"]
    return {"content": [{"type": "text", "text": f"Lagret {args['key']!r}."}]}


@tool("kv_get", "Hent verdien for en nøkkel", {"key": str})
async def kv_get(args: dict[str, Any]) -> dict[str, Any]:
    value = _STORE.get(args["key"])
    text = value if value is not None else f"(ingen verdi for {args['key']!r})"
    return {"content": [{"type": "text", "text": text}]}


@tool("now", "Returner gjeldende UTC-tid i ISO-format", {})
async def now(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": datetime.now(timezone.utc).isoformat()}]}


# Pakk verktøyene i en in-process MCP-server
memory_server = create_sdk_mcp_server(
    name="memory",
    version="1.0.0",
    tools=[kv_set, kv_get, now],
)


async def main() -> None:
    options = ClaudeAgentOptions(
        model=MODEL,
        mcp_servers={"memory": memory_server},
        # Verktøynavn får prefikset mcp__<servernavn>__<verktøynavn>
        allowed_tools=[
            "mcp__memory__kv_set",
            "mcp__memory__kv_get",
            "mcp__memory__now",
        ],
    )

    prompt = (
        "Lagre 'prosjekt' = 'agent-sdk-demo'. "
        "Hent den deretter, og fortell meg hva klokka er i UTC. "
        "Bruk verktøyene dine."
    )

    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text)
                elif isinstance(block, ToolUseBlock):
                    print(f"  [verktøy] {block.name} {block.input}")
        elif isinstance(message, ResultMessage):
            print(f"\n— ferdig: {message.subtype}")


if __name__ == "__main__":
    asyncio.run(main())
