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
import re
import subprocess
import sys
import urllib.error
import urllib.request

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
# Default: 7b abliterated qwen-coder (bygget med Modelfile.qwc-7b-8k, 8k kontekst).
# Mer pålitelig på tool-calling enn 1.5b/3b. Overstyr med miljøvariabel:
#   OLLAMA_MODEL=qwc-3b-8k python ollama_agent.py "..."   # lettere, mindre RAM
MODEL = os.environ.get("OLLAMA_MODEL", "qwc-7b-8k")  # abliterated qwen-coder 7b

SYSTEM = (
    "Du er en autonom kode-agent på en Linux-maskin. Verktøy: read_file, "
    "write_file (opprett/overskriv), edit_file (eksakt søk-og-erstatt), "
    "apply_patch (unified diff), list_dir og run_bash. Les alltid en fil før "
    "du redigerer den. Bruk edit_file for én liten endring, apply_patch for "
    "flere/større endringer i samme fil, og write_file for nye/hele filer. "
    "Bruk KUN verktøy når oppgaven faktisk krever det — hils tilbake og svar "
    "enkle spørsmål direkte, uten verktøy og uten å finne på filstier. "
    "Svar kort på norsk når oppgaven er løst."
)

# ── 1. Verktøy-implementasjoner (kjører i denne prosessen) ──────────────

def _atomic_write(p: str, text: str) -> None:
    """Skriv via temp-fil + fsync + os.replace: et krasj midt i skrivingen
    etterlater aldri en halv fil."""
    import tempfile
    d = os.path.dirname(os.path.abspath(p))
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".agent-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        try:
            mode = os.stat(p).st_mode & 0o777
        except FileNotFoundError:
            mode = 0o644
        os.chmod(tmp, mode)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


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
        _atomic_write(p, content)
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
        _atomic_write(p, text.replace(old, new, 1))
    except OSError as e:
        return f"FEIL: {e}"
    return f"OK: erstattet 1 forekomst i {path}"


def _parse_hunks(patch: str) -> list[tuple[list[str], list[str]]]:
    """Del en unified diff i (old_block, new_block)-par, ett per @@-hunk.

    old_block = kontekst + fjernede linjer ('-'/' '),
    new_block = kontekst + tillagte linjer ('+'/' ').
    ---/+++/diff-headere ignoreres; linjenumre i @@ brukes ikke (vi matcher
    på innhold i stedet, som tåler feil offset fra små modeller).
    """
    hunks: list[tuple[list[str], list[str]]] = []
    old_block: list[str] = []
    new_block: list[str] = []
    in_hunk = False

    for line in patch.splitlines(keepends=True):
        if line.rstrip("\n").startswith("@@"):
            if in_hunk:
                hunks.append((old_block, new_block))
            old_block, new_block, in_hunk = [], [], True
            continue
        if not in_hunk:
            continue  # hopp over header-linjer før første hunk
        tag = line[:1]
        if tag == "+":
            new_block.append(line[1:])
        elif tag == "-":
            old_block.append(line[1:])
        elif tag == " ":
            old_block.append(line[1:])
            new_block.append(line[1:])
        elif tag == "\\":
            continue  # "\ No newline at end of file"
        else:
            old_block.append(line)  # blank kontekstlinje uten prefiks
            new_block.append(line)

    if in_hunk:
        hunks.append((old_block, new_block))
    return hunks


def _find_block(lines: list[str], block: list[str], start: int = 0) -> int | None:
    """Finn `block` som en sammenhengende sekvens i `lines` fra og med `start`."""
    if not block:
        return start  # ren innsetting uten kontekst → sett inn ved cursor
    n = len(block)
    for i in range(start, len(lines) - n + 1):
        if lines[i:i + n] == block:
            return i
    return None


def apply_patch(path: str, patch: str) -> str:
    """Bruk en unified diff (git-stil, med @@-hunks) på en fil.

    Alt-eller-ingenting: hvis en hunk ikke matcher, skrives ingenting.
    """
    p = os.path.expanduser(path)
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.read().splitlines(keepends=True)
    except OSError as e:
        return f"FEIL: {e}"

    hunks = _parse_hunks(patch)
    if not hunks:
        return "FEIL: fant ingen @@-hunks i patchen"

    cursor = 0
    applied = 0
    for i, (old_block, new_block) in enumerate(hunks, 1):
        idx = _find_block(lines, old_block, start=cursor)
        if idx is None:  # prøv fra start i tilfelle rekkefølge/offset
            idx = _find_block(lines, old_block, start=0)
        if idx is None:
            return (f"FEIL: hunk #{i} passet ikke — fant ikke kontekst/gamle "
                    "linjer i fila (ingen endring gjort)")
        lines[idx:idx + len(old_block)] = new_block
        cursor = idx + len(new_block)
        applied += 1

    try:
        _atomic_write(p, "".join(lines))
    except OSError as e:
        return f"FEIL: {e}"
    return f"OK: brukte {applied} hunk(er) på {path}"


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
    "apply_patch": apply_patch, "run_bash": run_bash, "list_dir": list_dir,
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
        "name": "apply_patch",
        "description": ("Bruk en unified diff (git-stil, med @@-hunks) på en fil. "
                        "Matcher på innhold, så små feil i linjenumre tolereres. "
                        "Alt-eller-ingenting."),
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"},
            "patch": {"type": "string", "description": (
                "unified diff med '@@ ... @@'-hunks; linjer prefikset ' ' "
                "(kontekst), '-' (fjern), '+' (legg til)")}},
            "required": ["path", "patch"]}}},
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


# ── 2b. Bergingslogikk for modeller som skriver verktøykall som TEKST ───
# Små/lokale modeller bruker ofte ikke `tool_calls`-feltet, men skriver
# f.eks.  {"name": "read_file", "arguments": {...}}  i innholdet. Vi prøver
# å hente det ut og normalisere til samme form som ekte tool_calls.

_KNOWN_TOOLS = set(TOOLS_IMPL)  # gyldige verktøynavn (TOOLS_IMPL er definert over)


def _find_json_objects(text: str) -> list[str]:
    """Trekk ut topp-nivå {...}-substrenger via brace-teller (tåler prosa rundt)."""
    objs, depth, start, in_str, esc = [], 0, -1, False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start != -1:
                    objs.append(text[start:i + 1])
    return objs


def _normalize_toolcall(obj: dict) -> dict | None:
    """Godta ulike former: name/tool/function, arguments/parameters/args."""
    if not isinstance(obj, dict):
        return None
    name = obj.get("name") or obj.get("tool")
    if not name and isinstance(obj.get("function"), dict):
        name = obj["function"].get("name")
    if name not in _KNOWN_TOOLS:
        return None
    args = obj.get("arguments")
    if args is None:
        args = obj.get("parameters")
    if args is None:
        args = obj.get("args")
    if args is None and isinstance(obj.get("function"), dict):
        args = obj["function"].get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    if not isinstance(args, dict):
        args = {}
    return {"function": {"name": name, "arguments": args}}


def _salvage_toolcalls(content: str) -> list[dict]:
    """Finn verktøykall gjemt i tekst-innhold. Returnerer [] hvis ingen."""
    if not content or "{" not in content:
        return []
    text = re.sub(r"```[a-zA-Z]*", "", content).replace("```", "")  # fjern fences
    calls = []
    for chunk in _find_json_objects(text):
        try:
            obj = json.loads(chunk)
        except json.JSONDecodeError:
            continue
        norm = _normalize_toolcall(obj)
        if norm:
            calls.append(norm)
    return calls


# ── 3. Agent-løkka (kjernen — identisk mønster som Agent SDK-en driver) ──

def _run_tool(call: dict) -> str:
    """Kjør ett verktøykall. Feil går tilbake til modellen som tekst i stedet for å krasje."""
    try:
        fn = call["function"]
        name = fn["name"]
        args = fn.get("arguments", {})
        if isinstance(args, str):        # noen versjoner sender JSON-streng
            args = json.loads(args or "{}")
        if not isinstance(args, dict):
            return f"FEIL: argumenter til {name} må være et objekt"
    except (KeyError, TypeError, ValueError) as e:
        return f"FEIL: ugyldig verktøykall ({e})"
    print(f"  \033[36m[verktøy] {name}({args})\033[0m")
    impl = TOOLS_IMPL.get(name)
    if impl is None:
        return f"FEIL: ukjent verktøy {name!r}"
    try:
        return str(impl(**args))
    except TypeError as e:           # feil argumentnavn fra modellen
        return f"FEIL: ugyldige argumenter til {name}: {e}"
    except Exception as e:           # verktøyet skal aldri ta ned sesjonen
        return f"FEIL: {name} feilet: {e}"


def agent(user_input: str, max_steps: int = 12) -> str:
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": user_input}]

    for _ in range(max_steps):
        try:
            msg = _chat(messages)
        except urllib.error.URLError as e:
            return f"FEIL: får ikke kontakt med Ollama på {OLLAMA_URL} ({e.reason}). Kjører den?"
        except (OSError, ValueError) as e:   # timeout eller ugyldig JSON
            return f"FEIL: Ollama-kallet feilet ({e})"
        messages.append(msg)

        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:  # modellen brukte kanskje ikke tool_calls-feltet
            tool_calls = _salvage_toolcalls(msg.get("content", ""))
        if not tool_calls:
            return msg.get("content", "")

        for call in tool_calls:
            output = _run_tool(call)
            name = call.get("function", {}).get("name", "?")
            messages.append({"role": "tool", "tool_name": name, "content": output})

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
