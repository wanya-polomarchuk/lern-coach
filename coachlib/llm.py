"""Austauschbares KI-Modell: "ollama" (lokal, kostenlos) oder "claude" (Claude Code CLI).

Alles Wichtige (Plan, Aufgaben, Bewertung) funktioniert auch ganz ohne KI.
"""

import json
import shutil
import subprocess
import urllib.error
import urllib.request


class LLMError(Exception):
    pass


STILL_AFTER = 30  # Sekunden ohne jede Ausgabe, dann gilt der schnelle Versuch als hängengeblieben


def warm_up(cfg) -> None:
    """Lädt das Modell vorab, damit die Ladezeit nicht als Hänger zählt."""
    body = {"model": cfg["modell"], "messages": [], "keep_alive": "10m", "options": {"num_ctx": 8192}}
    request = urllib.request.Request(cfg["ollama_url"] + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            response.read()
    except (urllib.error.URLError, TimeoutError) as error:
        raise LLMError(f"Ollama nicht erreichbar. Öffne die Ollama-App. ({error})") from None


def ollama_chat(cfg, messages, tools=None, echo=True) -> dict:
    """Eine Antwort von Ollama. Gibt {'content', 'tool_calls'} zurück.

    Erst schnell ohne "Nachdenken". gemma4 liefert so manchmal gar nichts, obwohl ein Werkzeug
    nötig wäre; dann genau ein zweiter Versuch mit Nachdenken. Nach einem Werkzeugergebnis wird
    nicht wiederholt, damit nichts doppelt gespeichert wird.
    """
    answer = _ollama_once(cfg, messages, tools, echo, think=False, limit=900)
    empty = not answer["content"].strip() and not answer["tool_calls"]
    if empty and messages[-1]["role"] == "user":
        if echo:
            print("  (Moment, ich muss nachdenken ...)", flush=True)
        answer = _ollama_once(cfg, messages, tools, echo, think=True, limit=1500)
    return answer


def _ollama_once(cfg, messages, tools, echo, think, limit) -> dict:
    body = {"model": cfg["modell"], "messages": messages, "stream": True, "think": think,
            "keep_alive": "10m",
            # num_predict begrenzt Endlosschleifen, die kleine Modelle gelegentlich haben.
            "options": {"num_ctx": 8192, "temperature": 0.3, "num_predict": limit}}
    if tools:
        body["tools"] = tools
    request = urllib.request.Request(cfg["ollama_url"] + "/api/chat", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
    content, calls = [], []
    try:
        with urllib.request.urlopen(request, timeout=300 if think else STILL_AFTER) as response:
            for line in response:
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise LLMError(chunk["error"])
                message = chunk.get("message", {})
                if message.get("content"):
                    content.append(message["content"])
                    if echo:
                        print(message["content"], end="", flush=True)
                calls += message.get("tool_calls") or []
    except urllib.error.HTTPError as error:
        raise LLMError(f"Ollama: {error.read().decode('utf-8', 'replace')[:200]}") from None
    except (urllib.error.URLError, TimeoutError) as error:
        stalled = isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)
        if not (stalled and not think and not content and not calls):
            raise LLMError(f"Ollama antwortet nicht. Läuft die Ollama-App? ({error})") from None
    if echo and content:
        print()
    return {"role": "assistant", "content": "".join(content), "tool_calls": calls}


def claude_ask(system: str, prompt: str) -> str:
    """Einzelne Frage an Claude Code, ohne Werkzeuge (nutzt dein eigenes Claude-Konto)."""
    if not shutil.which("claude"):
        raise LLMError("Claude Code ist nicht installiert.")
    result = subprocess.run(["claude", "-p", "--tools", "", "--system-prompt", system],
                            input=prompt, capture_output=True, text=True, timeout=300)
    if result.returncode != 0:
        raise LLMError("Claude Code: " + (result.stderr or result.stdout).strip()[:300])
    return result.stdout.strip()


def ask(cfg, system: str, prompt: str, images: list[str] | None = None, echo: bool = True) -> str:
    """Frage an das eingestellte Modell; mit echo=True wird die Antwort gleich ausgegeben."""
    if cfg["ki"] == "claude":
        if images:
            raise LLMError("Fotos lese ich derzeit nur mit dem lokalen Modell.")
        answer = claude_ask(system, prompt)
        if echo:
            print(answer)
        return answer
    user = {"role": "user", "content": prompt}
    if images:
        user["images"] = images
    return ollama_chat(cfg, [{"role": "system", "content": system}, user], echo=echo)["content"]
