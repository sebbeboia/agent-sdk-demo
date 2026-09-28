"""agent.py — den enkleste formen: én oppgave, autonom agent-løkke.

Kjør:  python agent.py

Agenten leser utils.py, finner krasj-bugs og fikser dem selv.
`query()` returnerer en async-iterator som streamer meldinger mens Claude jobber:
resonnement -> verktøykall -> verktøyresultat -> ferdig.
"""

import asyncio

from claude_agent_sdk import (
    query,
    ClaudeAgentOptions,
    AssistantMessage,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
)

# Bruk den nyeste modellen. Bytt til f.eks. "claude-sonnet-5-5" for lavere kostnad,
# eller fjern linjen helt for å bruke CLI-ens standardmodell.
MODEL = "claude-opus-5-5"


async def main() -> None:
    options = ClaudeAgentOptions(
        model=MODEL,
        system_prompt="Du er en erfaren Python-utvikler. Følg PEP 8.",
        allowed_tools=["Read", "Edit", "Glob"],  # forhåndsgodkjente verktøy
        permission_mode="acceptEdits",           # godta filendringer automatisk
        max_turns=12,
    )

    prompt = (
        "Gå gjennom utils.py og se etter bugs som kan føre til krasj. "
        "Fiks alt du finner, og forklar kort hva du endret."
    )

    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text)
                elif isinstance(block, ToolUseBlock):
                    print(f"  [verktøy] {block.name}({_short(block.input)})")
        elif isinstance(message, ResultMessage):
            print("\n" + "=" * 50)
            print(f"Status : {message.subtype}")
            if message.total_cost_usd is not None:
                print(f"Kostnad: ${message.total_cost_usd:.4f}")
            print(f"Tid    : {message.duration_ms} ms")


def _short(data: dict, limit: int = 60) -> str:
    """Kort, lesbar oppsummering av verktøy-input."""
    text = ", ".join(f"{k}={v!r}" for k, v in data.items())
    return text if len(text) <= limit else text[:limit] + "…"


if __name__ == "__main__":
    asyncio.run(main())
