"""ollama_agent.py — samme agent-løkke, men mot din LOKALE Ollama-modell.

Kjør:  python ollama_agent.py            # interaktiv
       python ollama_agent.py "oppgave" # engangs

Dette er motstykket til Agent SDK-en: her er DU harnesset. Løkka
(request -> kjør verktøy -> loop) er den samme som i mitt første svar, men
pekt mot Ollamas native /api/chat med tool-calling. Ingen Anthropic, ingen
sky, ingen modell-guardrails utover det modellen din selv har (abliterated
qwen-coder her). Kun stdlib (urllib) — matcher yeetuz-ai-stilen din.

Krav: `ollama serve` kjører på :11434 og modellen har "tools"-kapabilitet.
"""

import json
import os
import subprocess
import sys
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
# Tips: 1.5b-modeller er upålitelige på STRUKTURERT tool-calling (emitterer ofte
# verktøykallet som tekst i stedet for tool_calls-feltet). Bruk 3b+ for verktøy:
#   OLLAMA_MODEL=qwc-3b-8k python ollama_agent.py "..."
MODEL = os.environ.get("OLLAMA_MODEL", "qwc-3b-8k")  # abliterated qwen-coder

SYSTEM = (
    "Du er en autonom kode-agent på en Linux-maskin. Verktøy: read_file, "
    "write_file (opprett/overskriv), edit_file (eksakt søk-og-erstatt), "
    "list_dir og run_bash. Les alltid en fil før du redigerer den. Bruk "
    "edit_file for små endringer og write_file for nye/hele filer. Svar kort "
    "på norsk når oppgaven er løst."
)

# ── 1. Verktøy-implementasjoner (kjører i denne prosessen) ──────────────

def read_file(path: str) -> str:
    try:
        with open(os.path.expanduser(path), encoding="utf-8", errors="replace") as f:
            return f.read()[:8000]
    except OSError as e:
        return f"FEIL: {e}"


def write_file(path: str, content: str) -> str:
    """Opprett eller overskriv en fil med nytt innhold."""
    p = os.path.expanduser(path)
    try:
        parent = os.path.dirname(p)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(content)
        return f"OK: skrev {len(content)} tegn til {path}"
    except OSError as e:
        return f"FEIL: {e}"


def edit_file(path: str, old: str, new: str) -> str:
    """Bytt ut EN forekomst av `old` med `new` (eksakt tekst-match).

    Krever at `old` finnes nøyaktig én gang — ellers feil, så ingen
    utilsiktede endringer (samme semantikk som Edit-verktøyet).
    """
    p = os.path.expanduser(path)
    try:
        with open(p, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        return f"FEIL: {e}"

    count = text.count(old)
    if count == 0:
        return f"FEIL: fant ikke teksten i {path} (sjekk eksakt match/innrykk)"
    if count > 1:
        return f"FEIL: teksten finnes {count} ganger i {path} — gjør `old` unik"

    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new, 1))
    except OSError as e:
        return f"FEIL: {e}"
    return f"OK: erstattet 1 forekomst i {path}"


def run_bash(command: str) -> str:
    # Uovervåket, med vilje (dette er den "unrestricted" lokale varianten).
    print(f"    \033[33m$ {command}\033[0m")
    try:
        r = subprocess.run(command, shell=True, capture_output=True,
                           text=True, timeout=60)
        return (r.stdout + r.stderr)[:8000] or "(ingen utdata)"
    except subprocess.TimeoutExpired:
        return "FEIL: kommandoen brukte for lang tid (>60s)"


def list_dir(path: str = ".") -> str:
    try:
        return "\n".join(sorted(os.listdir(os.path.expanduser(path)))) or "(tom mappe)"
    except OSError as e:
        return f"FEIL: {e}"


TOOLS_IMPL = {
    "read_file": read_file, "write_file": write_file, "edit_file": edit_file,
    "run_bash": run_bash, "list_dir": list_dir,
}

# ── 2. Verktøy-skjema modellen får se (OpenAI/Ollama function-format) ───

TOOLS = [
    {"type": "function", "function": {
        "name": "read_file", "description": "Les innholdet i en fil",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "write_file", "description": "Opprett eller overskriv en fil med nytt innhold",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "content": {"type": "string"}}, "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "edit_file",
        "description": "Bytt ut EN eksakt forekomst av 'old' med 'new' i en fil",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "old": {"type": "string", "description": "eksakt tekst som skal erstattes (må være unik)"},
            "new": {"type": "string", "description": "ny tekst"}},
            "required": ["path", "old", "new"]}}},
    {"type": "function", "function": {
        "name": "run_bash", "description": "Kjør en shell-kommando og få utdata",
        "parameters": {"type": "object", "properties": {
            "command": {"type": "string"}}, "required": ["command"]}}},
    {"type": "function", "function": {
        "name": "list_dir", "description": "List filer i en mappe",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": []}}},
]


def _chat(messages: list[dict]) -> dict:
    """Ett kall til Ollama /api/chat. Returnerer message-objektet."""
    body = json.dumps({
        "model": MODEL, "messages": messages,
        "tools": TOOLS, "stream": False,
    }).encode()
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat", data=body,
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.load(resp)["message"]


# ── 3. Agent-løkka (kjernen — identisk mønster som Agent SDK-en driver) ──

def agent(user_input: str, max_steps: int = 12) -> str:
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": user_input}]

    for _ in range(max_steps):
        msg = _chat(messages)
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return msg.get("content", "")

        for call in tool_calls:
            fn = call["function"]
            name = fn["name"]
            args = fn.get("arguments", {})
            if isinstance(args, str):        # noen versjoner sender JSON-streng
                args = json.loads(args or "{}")
            print(f"  \033[36m[verktøy] {name}({args})\033[0m")

            impl = TOOLS_IMPL.get(name)
            output = impl(**args) if impl else f"FEIL: ukjent verktøy {name!r}"
            messages.append({"role": "tool", "tool_name": name, "content": str(output)})

    return "(nådde maks antall steg uten å bli ferdig)"


def main() -> None:
    if len(sys.argv) > 1:                      # engangs-modus
        print(agent(" ".join(sys.argv[1:])))
        return

    print(f"Lokal agent på \033[1m{MODEL}\033[0m via Ollama. Skriv 'exit'.\n")
    while True:
        try:
            q = input("\033[1mdu>\033[0m ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if q.lower() in {"exit", "quit", "q"}:
            break
        if q:
            print(agent(q) + "\n")


if __name__ == "__main__":
    main()
