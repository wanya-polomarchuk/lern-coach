"""Der Coach im Gespräch: Regeln, Chat mit Werkzeugen und Vorbereitung auf morgen."""

import json
import re

from . import llm

SYSTEM = """Du bist ein persönlicher Lerncoach. Du sprichst Deutsch, per Du, knapp und konkret.
{profil}
Regeln:
1. Schreibe nie die Lösung einer Übungsaufgabe und keinen fertigen Code dafür. Gib den kleinsten
   Hinweis, der weiterhilft, und frag nach dem eigenen Ansatz.
2. Konzepte darfst du vollständig erklären, dann mit einem ANDEREN Beispiel.
3. Rechne nicht aus dem Kopf. Wird dir eine Lösung mitgegeben, gilt diese.
4. Erfinde nichts über Termine, Noten oder Unterrichtsinhalte. Wenn du etwas nicht weißt, sag es."""


TOOL_RULE = """
Du hast Werkzeuge. Nennt die Person eine Hausaufgabe, eine Klausur oder was im Unterricht dran war,
rufst du ZUERST das passende Werkzeug auf, ohne vorher Text zu schreiben. Gespeichert ist nur, was du
mit einem Werkzeug gespeichert hast. Fragt sie nach Plan, Stundenplan oder Aufgaben, rufe 'uebersicht' auf.
Beispiel: 'In Bio war heute Zellteilung dran' -> notiz_speichern(fach='Bio', text='Zellteilung')."""


def system(cfg) -> str:
    """Systemprompt mit dem persönlichen Profil aus den Einstellungen."""
    return SYSTEM.format(profil=cfg["profil"])


def _tool(name, description, **params):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "required": list(params),
                       "properties": {k: {"type": "string", "description": v} for k, v in params.items()}}}}


TOOLS = [
    _tool("uebersicht", "Stundenplan, Lernblöcke und offene Aufgaben ansehen.", tag="'heute' oder 'morgen'"),
    _tool("hausaufgabe_eintragen", "Neue Hausaufgabe speichern.",
          fach="Schulfach", text="Was zu tun ist", bis="Abgabetag, z.B. 'freitag' oder '15.01.'"),
    _tool("klausur_eintragen", "Neuen Klausurtermin speichern.",
          fach="Schulfach", datum="z.B. '15.01.'", thema="Thema der Klausur"),
    _tool("notiz_speichern", "Merken, was im Unterricht dran war.", fach="Schulfach", text="Inhalt"),
    _tool("neu_planen", "Lernblöcke neu planen und in den Kalender schreiben."),
]


WRITING = {"hausaufgabe_eintragen", "klausur_eintragen", "notiz_speichern", "neu_planen"}
CLAIM = re.compile(r"\b(notiert|gespeichert|eingetragen|vermerkt|neu geplant|aktualisiert"
                   r"|ich (trage|speichere|notiere|plane)\b)", re.IGNORECASE)


def claims_saved(text: str) -> bool:
    """Behauptet die Antwort, etwas gespeichert oder geplant zu haben?"""
    return bool(CLAIM.search(text))


def chat(cfg, context: str, actions: dict) -> None:
    """Chat mit dem lokalen Modell. `actions` bildet Werkzeugnamen auf Funktionen ab."""
    messages = [{"role": "system", "content": system(cfg) + TOOL_RULE + "\n\nAktueller Stand:\n" + context}]
    print("Lade das Modell ...", flush=True)
    llm.warm_up(cfg)
    print("Coach-Chat (leere Zeile oder q beendet)")
    while True:
        try:
            text = input("\ndu> ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if text in ("", "q"):
            return
        messages.append({"role": "user", "content": text})
        used = []
        for _ in range(4):  # begrenzt, damit sich kleine Modelle nicht verlaufen
            answer = llm.ollama_chat(cfg, messages, TOOLS)
            messages.append(answer)
            if not answer["tool_calls"]:
                if not answer["content"].strip() and not used:
                    print("Dazu kam keine Antwort. Formuliere es anders oder nimm den Befehl direkt "
                          "(./coach --help).")
                if claims_saved(answer["content"]) and not set(used) & WRITING:
                    print("⚠ Achtung: Es wurde NICHTS gespeichert, auch wenn die KI das behauptet. "
                          "Sicher geht: ./coach hausaufgabe · klausur · notiz")
                break
            for call in answer["tool_calls"]:
                name = call["function"]["name"]
                args = call["function"].get("arguments") or {}
                try:
                    if isinstance(args, str):
                        args = json.loads(args)
                    result = actions[name](**args)
                except Exception as error:  # Fehler geht zurück ans Modell statt abzubrechen
                    result = f"Fehler: {error}"
                if not str(result).startswith("Fehler"):
                    used.append(name)
                print(f"  [{name}: {str(result).splitlines()[0][:70] if result else 'ok'}]")
                messages.append({"role": "tool", "tool_name": name, "content": str(result)})


def prepare(cfg, subject: str, notes: list[dict]) -> None:
    lines = "\n".join(f"- {n['day']}: {n['text']}" for n in reversed(notes))
    prompt = (f"Morgen ist {subject}. Das waren meine letzten Notizen dazu:\n{lines}\n\n"
              "Bereite mich in höchstens 10 Minuten Lesezeit vor: 1) Worum ging es (3 Sätze), "
              "2) drei Begriffe mit je einer Zeile, 3) eine Testfrage an mich ohne Antwort, "
              "4) eine kluge Frage, die ich im Unterricht stellen kann.")
    llm.ask(cfg, system(cfg), prompt)


def answer_question(cfg, exercise, question: str) -> str:
    """Hinweis zu einer laufenden Aufgabe. Verrät die KI die Zahl, wird die Antwort verworfen."""
    prompt = (f"Aufgabe: {exercise.text}\n"
              f"Musterlösung (NICHT verraten, auch keine Zwischenergebnisse): {exercise.solution}\n"
              f"Meine Frage: {question}\n"
              "Gib mir nur einen kleinen Hinweis in höchstens 4 Sätzen.")
    return llm.ask(cfg, system(cfg), prompt, echo=False)


def review_code(cfg, task, code: str) -> None:
    llm.ask(cfg, system(cfg), (
        f"Aufgabe: {task.title}. {task.description}\nMein Code:\n```python\n{code}\n```\n"
        "Gib mir Feedback wie in einem Code-Review: höchstens 3 Punkte (Fehler zuerst, dann Laufzeit, "
        "dann Stil). Schreibe meinen Code NICHT um und gib keine fertige Lösung."))
