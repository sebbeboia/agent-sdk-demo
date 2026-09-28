"""chat.py — interaktiv, flerturns-agent (det som ligner mest på "meg").

Kjør:  python chat.py

Bruker ClaudeSDKClient, som holder på én økt (session) på tvers av spørsmål,
slik at agenten husker konteksten. Skriv 'exit' eller 'quit' for å avslutte.
Agenten kan lese, søke i og redigere filer i denne mappa.
"""

import asyncio

from claude_agent_sdk import (
    ClaudeSDKClient,
    ClaudeAgentOptions,
    AssistantMessage,
    ResultMessage,
    TextBlock,
    ThinkingBlock,
    ToolUseBlock,
)

MODEL = "claude-opus-5-5"


async def _print_response(client: ClaudeSDKClient) -> None:
    """Skriv ut alt agenten produserer fram til den er ferdig med turen."""
    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text, end="", flush=True)
                elif isinstance(block, ThinkingBlock):
                    pass  # bytt til print for å se resonnementet
                elif isinstance(block, ToolUseBlock):
                    print(f"\n  \033[2m[verktøy] {block.name}\033[0m")
        elif isinstance(message, ResultMessage):
            cost = message.total_cost_usd
            tail = f"  (${cost:.4f})" if cost else ""
            print(f"\n\033[2m— ferdig: {message.subtype}{tail}\033[0m")


async def main() -> None:
    options = ClaudeAgentOptions(
        model=MODEL,
        system_prompt="Du er en hjelpsom kode-assistent som svarer på norsk.",
        allowed_tools=["Read", "Glob", "Grep", "Edit", "Write", "Bash"],
        permission_mode="acceptEdits",
    )

    print("Kode-agent klar. Skriv 'exit' for å avslutte.\n")

    async with ClaudeSDKClient(options=options) as client:
        while True:
            try:
                user_input = input("\033[1mdu>\033[0m ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if user_input.lower() in {"exit", "quit", "q"}:
                break
            if not user_input:
                continue

            await client.query(user_input)
            await _print_response(client)
            print()


if __name__ == "__main__":
    asyncio.run(main())
