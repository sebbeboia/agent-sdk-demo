# agent-sdk-demo

En liten, kjørbar «AI som meg», bygget på **Claude Agent SDK** (`claude-agent-sdk`)
— altså Claude Code pakket som et Python-bibliotek. SDK-en gir deg den samme
agent-løkken, de innebygde verktøyene (Read/Write/Edit/Bash/Glob/Grep/WebSearch),
kontekst-håndteringen og permission-systemet som driver Claude Code.

## Hva er forskjellen fra den rå API-en?

| Nivå | Hva du skriver | Løkke + verktøy |
|------|----------------|-----------------|
| Rå Claude API | while-løkken selv + hvert verktøy | du eier alt |
| **Claude Agent SDK (dette)** | en prompt + options | SDK-en gir løkke **og** innebygde verktøy |

Du kaller `query(prompt, options)` og SDK-en driver alt: planlegging,
verktøykjøring, kontekst og retries.

## Forutsetninger

- **Node.js 18+** og **Python 3.10+** (SDK-en kjører en `claude`-binærfil under panseret)
- Du er allerede logget inn i Claude Code (`claude` på PATH) — da fungerer demoene
  lokalt uten API-nøkkel. Alternativt: sett `export ANTHROPIC_API_KEY=...`

## Oppsett

```bash
cd ~/agent-sdk-demo
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Filene

| Fil | Hva den viser | Kjør |
|-----|---------------|------|
| `agent.py` | Enkleste form: én oppgave, autonom løkke. Leser `utils.py`, finner og fikser bugs. | `python agent.py` |
| `chat.py` | Interaktiv flerturns-agent med minne (`ClaudeSDKClient`). Ligner mest på «meg». | `python chat.py` |
| `custom_tools.py` | Dine egne verktøy via `@tool` + `create_sdk_mcp_server` (in-process MCP). | `python custom_tools.py` |
| `utils.py` | Mål-fil med to bevisste bugs som `agent.py` fikser. | — |

> Tips: kjør `git init && git commit` FØR `agent.py`, så ser du diffen agenten lager i `utils.py`.

## Sentrale `ClaudeAgentOptions`

```python
ClaudeAgentOptions(
    model="claude-opus-5-5",           # eller claude-sonnet-5-5 for lavere kostnad
    system_prompt="...",                # personligheten/reglene
    allowed_tools=["Read", "Edit"],     # forhåndsgodkjente verktøy
    permission_mode="acceptEdits",      # default | acceptEdits | plan | bypassPermissions | auto
    mcp_servers={...},                  # dine egne verktøy
    max_turns=12,                       # tak på antall agent-runder
    cwd="/sti/til/prosjekt",            # arbeidsmappe
)
```

**Permission-modus** styrer hvor mye tilsyn du vil ha:
`default` (spør), `acceptEdits` (godta filendringer), `plan` (utforsk uten å endre),
`bypassPermissions` (hopp over alt), `auto` (modellen klassifiserer selv).

## Sikkerhet (les før du gir agenten Bash)

`secure_agent.py` viser en **hook** (`PreToolUse`) som sjekker hver Bash-kommando.
Men vær ærlig om lagene:

| Lag | Fil | Styrke |
|-----|-----|--------|
| Denylist (`bash_guard`) | `security.py` | **Fartsdump.** Trivielt å omgå (`find / -delete`, `python -c ...`, `base64\|bash`). Kun ekstra lag. |
| Allowlist (`strict_bash_guard`) | `security.py` | **Default-deny.** Kun godkjente programmer, ingen shell-metategn. Mye tryggere, men strengere. |
| Sandbox | (container/VM) | **Den eneste ekte grensen.** Rootless container, read-only host-mount, ingen RFC1918-nett. |

Kjør `python security.py` for å se testene som beviser forskjellen. Bruk
`strict_bash_guard` + sandbox hvis agenten skal kjøre uovervåket.

## Neste steg

- Hooks (kjør egen kode før/etter verktøykall)
- Subagenter (egne spesialiserte deloppgaver)
- Sessions (gjenoppta/forgren tidligere økter)
- Ekte eksterne MCP-servere (database, nettleser, API-er)

Docs: https://code.claude.com/docs/en/agent-sdk

## Tester

```sh
pip install pytest
pytest -q tests
```

Verktøyfeil og Ollama-timeouts sendes tilbake som tekst, de krasjer ikke sesjonen.
