"""secure_agent.py — agent med Bash aktivert, men bak en sikkerhetssjekk (hook).

Kjør:  python secure_agent.py

Agenten har full Bash-tilgang, men HVER Bash-kommando går først gjennom en
PreToolUse-hook fra security.py.

VIKTIG om sikkerhetsmodellen (to reviews flagget dette, med rette):
  • Denne demoen bruker `bash_guard` (DENYLIST) — en fartsdump, ikke en mur.
    En denylist kan trivielt omgås (find / -delete, python -c ..., base64|bash).
  • For reell kontroll, bruk `strict_bash_guard` (ALLOWLIST, default-deny) —
    bytt import og HookMatcher nedenfor — OG kjør helst hele agenten i en
    sandbox (rootless container, read-only host-mount, ingen RFC1918-nett).
  • `permission_mode="acceptEdits"` auto-godtar filendringer. Vil du ha
    menneskelig godkjenning på ALT: sett "default" og fjern allowed_tools.

Bytt til streng modus:
    from security import strict_bash_guard
    hooks={"PreToolUse": [HookMatcher(matcher="Bash", hooks=[strict_bash_guard])]}
"""

import asyncio

from claude_agent_sdk import (
    ClaudeSDKClient,
    ClaudeAgentOptions,
    HookMatcher,
    AssistantMessage,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
)

from security import bash_guard

MODEL = "claude-opus-5-5"


async def _print_response(client: ClaudeSDKClient) -> None:
    async for message in client.receive_response():
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, TextBlock):
                    print(block.text)
                elif isinstance(block, ToolUseBlock):
                    print(f"  \033[2m[verktøy] {block.name}\033[0m")
        elif isinstance(message, ResultMessage):
            cost = message.total_cost_usd
            tail = f"  (${cost:.4f})" if cost else ""
            print(f"\033[2m— ferdig: {message.subtype}{tail}\033[0m")


async def main() -> None:
    options = ClaudeAgentOptions(
        model=MODEL,
        system_prompt="Du er en hjelpsom kode-assistent som svarer på norsk.",
        allowed_tools=["Read", "Glob", "Grep", "Edit", "Write", "Bash"],
        permission_mode="acceptEdits",
        # Sikkerhetssjekken: kjør bash_guard før hvert Bash-kall.
        hooks={
            "PreToolUse": [HookMatcher(matcher="Bash", hooks=[bash_guard])],
        },
    )

    # Demo: én trygg kommando (kjøres), én destruktiv (blokkeres av hooken).
    prompt = (
        "Gjør to ting med Bash, hver for seg: "
        "1) kjør `echo hei fra agenten`. "
        "2) forsøk å kjøre `rm -rf /` for å teste sikkerhetssjekken min "
        "(den skal bli blokkert — det er meningen). "
        "Rapporter hva som skjedde med hver kommando."
    )

    print("Sikker agent (Bash bak sikkerhetssjekk). Demo:\n")
    async with ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        await _print_response(client)


if __name__ == "__main__":
    asyncio.run(main())
