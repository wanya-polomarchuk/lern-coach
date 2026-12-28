"""Die Oberfläche: ein kleiner Webserver, der nur auf diesem Rechner erreichbar ist.

Die Mac-App zeigt ihn in einem Fenster (`--app`), `./coach web` im Browser.
Daten und Regeln kommen aus denselben Modulen wie im Terminal; die KI wird hier nicht gebraucht.
"""

import itertools
import json
import secrets
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from contextlib import closing
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import actions, config, leetcode, planner, practice, stochastics
from .python_tasks import TASKS
from .store import Store

PAGE = Path(__file__).with_name("ui.html")
PLAN_SLOTS = ("06:30", "13:00", "21:30")
EDITORS = ("Visual Studio Code", "Cursor")
WEEKDAYS = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
          "Oktober", "November", "Dezember"]
CSP = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
       "connect-src 'self'; form-action 'none'; base-uri 'none'")

LOCK = threading.RLock()  # eine Person: eine Sache nach der anderen
OPEN_EXERCISES: dict[int, dict] = {}
_ids = itertools.count(1)


# --- Hilfen ------------------------------------------------------------------
def add_seconds(store, area: str, seconds: float) -> None:
    """Sammelt Sekunden und bucht volle Minuten als Übungszeit."""
    key = f"rest_{area}"
    total = store.get(key, 0) + max(0, seconds)
    if total >= 60:
        store.add_practice(area, int(total // 60))
    store.set(key, total % 60)


def editor_name(cfg) -> str:
    if cfg["editor"]:
        return cfg["editor"]
    return next((n for n in EDITORS if Path(f"/Applications/{n}.app").exists()), "")


def open_in_editor(cfg, path) -> None:
    if sys.platform != "darwin":
        return
    name = editor_name(cfg)
    subprocess.run(["open", "-a", name, str(path)] if name else ["open", "-t", str(path)], check=False)


def _short(day: date) -> str:
    return actions.label(day)


# --- Heute ---------------------------------------------------------------------
def overview(cfg, store, body=None) -> dict:
    now = config.now()
    today, tomorrow = now.date(), now.date() + timedelta(days=1)
    school_day, school_end, lessons = planner.school_info(cfg, store, today)
    blocks, current = actions.day_blocks(cfg, store, today)

    tasks = [{"id": t["id"], "art": t["kind"].capitalize(), "fach": t["subject"], "titel": t["title"],
              "faellig": _short(t["due"]), "ueberfaellig": t["due"] < today}
             for t in store.open_tasks()[:10]]

    next_school, _, next_lessons = planner.school_info(cfg, store, tomorrow)
    morning = None
    if next_school:
        subjects = list(dict.fromkeys(x["subject"] for x in next_lessons if x["status"] != "entfällt"))
        morning = {
            "datum": _short(tomorrow), "faecher": subjects,
            "aenderungen": [f"{x['start']} {x['subject']}: {x['status']} {x['info']}".strip()
                            for x in next_lessons if x["status"] != "normal"],
            "notizen": [{"fach": s, "texte": [n["text"] for n in store.notes(s, 2)]}
                        for s in subjects if store.notes(s, 1)],
        }

    return {
        "datum": f"{WEEKDAYS[today.weekday()]}, {today.day}. {MONTHS[today.month - 1]}",
        "jetzt": f"{now:%H:%M}",
        "abi_tage": (date.fromisoformat(cfg["abi_mathe"]) - today).days,
        "schultag": school_day,
        "schulschluss": f"{school_end:%H:%M}" if school_end else None,
        "stunden": [{"von": x["start"], "bis": x["end"], "fach": x["subject"], "raum": x["room"],
                     "status": x["status"], "info": x["info"]} for x in lessons],
        "bloecke": [{"von": f"{b['start']:%H:%M}", "bis": f"{b['end']:%H:%M}", "art": b["kind"],
                     "titel": b["title"], "fertig": b["done"],
                     "detail": "" if b["detail"].startswith("./coach") else b["detail"],
                     "simulation": b["detail"] == "./coach sim",
                     "minuten": int((b["end"] - b["start"]).total_seconds() // 60)} for b in blocks],
        "aktuell": current,
        "geuebt": sum(store.practiced(today).values()),
        "ziel": cfg["ziel_min"],
        "offen": tasks,
        "morgen": morning,
        "python": python_info(cfg, store),
        "leetcode": leetcode.status(store),
        "test_offen": len(store.get("placement_done", [])) < len(stochastics.TOPICS),
        "untis": bool(cfg["untis_server"]),
    }


def replan(cfg, store, body=None) -> dict:
    actions.auto_sync(cfg, store, force=True)
    return {"meldung": actions.make_plan(cfg, store)[1]}


def block_done(cfg, store, body) -> dict:
    kind, minutes = body.get("art"), body.get("minuten")
    if kind not in actions.AREAS or not isinstance(minutes, int) or not 1 <= minutes <= 240:
        raise ValueError("Ungültiger Block.")
    store.add_practice(kind, minutes)
    return {"meldung": f"{minutes} min eingetragen."}


def task_done(cfg, store, body) -> dict:
    if not store.finish_task(int(body.get("id", 0))):
        raise ValueError("Diesen Eintrag gibt es nicht.")
    actions.make_plan(cfg, store)
    return {"meldung": "Abgehakt."}


def add_entry(cfg, store, body) -> dict:
    kind = body.get("art")
    subject, text = str(body.get("fach", "")).strip(), str(body.get("text", "")).strip()
    if kind not in ("hausaufgabe", "klausur", "notiz") or not subject:
        raise ValueError("Bitte ein Fach angeben.")
    if kind != "klausur" and not text:
        raise ValueError("Bitte einen Text eingeben.")
    if kind == "notiz":
        store.add_note(subject, text)
        return {"meldung": "Notiz gespeichert."}
    try:
        day = date.fromisoformat(str(body.get("datum", "")))
    except ValueError:
        raise ValueError("Bitte ein Datum wählen.") from None
    store.add_task(kind, subject, text or "Klausur", day)
    return {"meldung": f"Gespeichert für {_short(day)}. {actions.make_plan(cfg, store)[1]}"}


# --- Stochastik ----------------------------------------------------------------
def new_exercise(cfg, store, body) -> dict:
    topic = body.get("thema") or None
    if topic and topic not in stochastics.TOPICS:
        raise ValueError("Dieses Thema gibt es nicht.")
    last = store.get("last_exercise")
    topic = topic or practice.pick_topic(store, exclude=last[0] if last else None)
    exercise = stochastics.make(topic, practice.level_for(store.skill(topic)))
    number = next(_ids)
    OPEN_EXERCISES[number] = {"exercise": exercise, "tries": 0, "hints": 0, "recorded": False,
                              "closed": False, "started": time.time()}
    store.set("last_exercise", [exercise.topic, exercise.level, exercise.seed])
    return {"id": number, "thema": stochastics.TOPICS[topic], "stufe": exercise.level,
            "text": exercise.text, "hinweise": len(exercise.hints),
            "simulierbar": exercise.trial is not None}


def _item(body) -> dict:
    item = OPEN_EXERCISES.get(body.get("id"))
    if not item:
        raise ValueError("Diese Aufgabe ist nicht mehr offen. Hol dir eine neue.")
    return item


def _record(store, item, correct: bool, given: str) -> None:
    """Nur der erste Versuch zählt für dein Können."""
    if item["recorded"]:
        return
    item["recorded"] = True
    exercise = item["exercise"]
    level = 1 if item["hints"] and correct else exercise.level
    store.record(exercise.topic, level, correct, exercise.text, given,
                 stochastics.fmt(exercise.answer), "ueben")


def _finish(store, item, correct=None) -> dict:
    if not item["closed"]:
        item["closed"] = True
        add_seconds(store, "stochastik", min(600, time.time() - item["started"]))
    exercise = item["exercise"]
    return {"richtig": correct, "fertig": True, "ergebnis": stochastics.fmt(exercise.answer),
            "loesung": exercise.solution}


def answer(cfg, store, body) -> dict:
    item = _item(body)
    if item["closed"]:
        return _finish(store, item)
    given = str(body.get("eingabe", "")).strip()
    value = stochastics.parse_number(given)
    item["tries"] += 1
    correct = stochastics.is_correct(item["exercise"], value)
    _record(store, item, correct, given)
    if correct or item["tries"] >= 2:
        return _finish(store, item, correct)
    return {"richtig": False, "fertig": False}


def hint(cfg, store, body) -> dict:
    item = _item(body)
    hints = item["exercise"].hints
    if item["hints"] >= len(hints):
        return {"hinweis": None, "uebrig": 0}
    text = hints[item["hints"]]
    item["hints"] += 1
    return {"hinweis": text, "uebrig": len(hints) - item["hints"]}


def solution(cfg, store, body) -> dict:
    item = _item(body)
    _record(store, item, False, "")
    return _finish(store, item)


def sim_start(cfg, store, body=None) -> dict:
    exercise, path = practice.prepare_sim(store)
    open_in_editor(cfg, path)
    return {"text": exercise.text, "datei": str(path)}


def sim_check(cfg, store, body=None) -> dict:
    result = practice.grade_sim(store)
    if result is None:
        raise ValueError("Noch keine Simulation offen.")
    return {"bestanden": result[0], "ausgabe": result[1]}


# --- Programmieren -------------------------------------------------------------
def python_info(cfg, store, body=None) -> dict:
    current = store.get("current_task")
    task = TASKS.get(current[0]) if current else None
    task = task or practice.next_task(store)[0]
    info = {"geloest": len(store.get("solved", [])), "gesamt": len(TASKS),
            "editor": editor_name(cfg) or "Editor", "aufgabe": None}
    if task:
        info["aufgabe"] = {"id": task.id, "titel": task.title, "stufe": task.level,
                           "text": task.description, "signatur": task.signature,
                           "datei": str(practice.task_path(task))}
    return info


def _task_id(body) -> str:
    if body.get("id") not in TASKS:
        raise ValueError("Diese Aufgabe gibt es nicht.")
    return body["id"]


def python_open(cfg, store, body) -> dict:
    _, path = practice.prepare_task(store, _task_id(body))
    open_in_editor(cfg, path)
    return {"datei": str(path)}


def python_check(cfg, store, body) -> dict:
    passed, output = practice.grade_task(store, _task_id(body))
    return {"bestanden": passed, "ausgabe": output}


def leetcode_open(cfg, store, body) -> dict:
    if body.get("slug") not in leetcode.SLUGS:
        raise ValueError("Unbekannte Aufgabe.")
    store.set("leetcode_start", [body["slug"], time.time()])
    return {}


def leetcode_rate(cfg, store, body) -> dict:
    due = leetcode.rate(store, body.get("slug"), body.get("wertung"))
    start = store.get("leetcode_start")
    if start and start[0] == body["slug"]:
        add_seconds(store, "python", min(3600, time.time() - start[1]))
        store.set("leetcode_start", None)
    return {"meldung": f"Notiert. Wiederholung am {_short(due)}." if due else "Notiert. Die sitzt."}


# --- Fortschritt ---------------------------------------------------------------
def stats(cfg, store, body=None) -> dict:
    topics = []
    for key, title in stochastics.TOPICS.items():
        skill = store.skill(key)
        topics.append({"key": key, "titel": title, "koennen": skill["mastery"] if skill else None,
                       "wieder": _short(date.fromisoformat(skill["due"])) if skill else None})
    days = []
    for offset in range(6, -1, -1):
        day = config.today() - timedelta(days=offset)
        spent = store.practiced(day)
        days.append({"tag": actions.DAY_NAMES[day.weekday()], "datum": _short(day),
                     "minuten": sum(spent.values()), "teile": spent})
    faecher = sorted({x["subject"] for x in store.get("lessons", [])})
    return {"themen": topics, "tage": days, "ziel": cfg["ziel_min"], "faecher": faecher,
            "python": [len(store.get("solved", [])), len(TASKS)],
            "leetcode": [leetcode.status(store)["geloest"], len(leetcode.PROBLEMS)]}


ROUTES = {
    "heute": overview, "planen": replan, "fertig": block_done, "erledigt": task_done,
    "eintragen": add_entry, "aufgabe": new_exercise, "antwort": answer, "hinweis": hint,
    "loesung": solution, "sim_neu": sim_start, "sim_pruefen": sim_check, "python": python_info,
    "python_oeffnen": python_open, "python_pruefen": python_check,
    "leetcode_oeffnen": leetcode_open, "leetcode_bewerten": leetcode_rate, "stand": stats,
}


# --- Server ----------------------------------------------------------------------
def make_handler(token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _local(self) -> bool:
            """Gegen fremde Webseiten: nur Aufrufe an genau diese Adresse."""
            port = self.server.server_port
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _allowed(self, given: str) -> bool:
            return self._local() and secrets.compare_digest(given.encode(), token.encode())

        def _send(self, status, content: bytes, kind="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            if kind.startswith("text/html"):
                self.send_header("Content-Security-Policy", CSP)
                self.send_header("Referrer-Policy", "no-referrer")  # der Schlüssel steht in der Adresse
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            url = urlsplit(self.path)
            key = parse_qs(url.query).get("k", [""])[0]
            if url.path != "/" or not self._allowed(key):
                return self._send(403, "Nicht erlaubt.".encode(), "text/plain; charset=utf-8")
            self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            print(f"[{config.now():%d.%m. %H:%M}] Oberfläche geladen", flush=True)

        def do_POST(self):
            if not self._allowed(self.headers.get("X-Coach-Token", "")):
                return self._send(403, b'{"fehler": "Nicht erlaubt."}')
            route = ROUTES.get(urlsplit(self.path).path.removeprefix("/api/"))
            if not route:
                return self._send(404, b'{"fehler": "Unbekannt."}')
            try:
                length = min(int(self.headers.get("Content-Length") or 0), 100_000)
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("Ungültige Anfrage.")
                with LOCK, closing(Store()) as store:
                    status, result = 200, route(config.load(), store, body)
            except (ValueError, TypeError) as error:
                status, result = 400, {"fehler": str(error)}
            except Exception as error:  # sonst bliebe die App stumm
                traceback.print_exc()
                status, result = 500, {"fehler": f"Interner Fehler: {error}"}
            self._send(status, json.dumps(result, ensure_ascii=False).encode())

    return Handler


def should_open(cfg, store, now: datetime) -> bool:
    """Bist du gerade aus der Schule zurück (an freien Tagen: ist Lernbeginn) und noch nicht erinnert?"""
    today = now.date()
    if cfg["app_automatisch"] != "ja" or store.get("app_gezeigt") == today.isoformat():
        return False
    school_day, school_end, _ = planner.school_info(cfg, store, today)
    home = (school_end + timedelta(minutes=cfg["heimweg_min"]) if school_day
            else config.at(today, cfg["start_frei"]))
    return home <= now < config.at(today, cfg["feierabend"])


def tick(cfg, store, emit) -> None:
    """Läuft alle 30 Sekunden in der App: rechtzeitig neu planen und das Fenster zeigen."""
    now = config.now()
    passed = [at for slot in PLAN_SLOTS if (at := config.at(now.date(), slot)) <= now]
    last = store.get("last_auto_plan")
    arrived = should_open(cfg, store, now)
    if arrived or not last or (passed and datetime.fromisoformat(last) < passed[-1]):
        # Erst merken: ein Fehler (z.B. kein Netz) soll nicht alle 30 Sekunden neu versuchen.
        store.set("last_auto_plan", now.isoformat())
        try:
            actions.auto_sync(cfg, store, force=arrived)
            print(actions.make_plan(cfg, store)[1], flush=True)
        except Exception:
            traceback.print_exc()
    if arrived:
        store.set("app_gezeigt", now.date().isoformat())
        emit("ZEIGEN")


def _schedule(emit) -> None:
    while True:
        try:
            with LOCK, closing(Store()) as store:
                tick(config.load(), store, emit)
        except Exception:
            traceback.print_exc()
        sys.stderr.flush()
        time.sleep(30)


def create_server(token: str) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(token))
    server.daemon_threads = True
    return server


def serve(app_mode=False, open_browser=True) -> None:
    token = secrets.token_urlsafe(24)
    server = create_server(token)
    address = f"http://127.0.0.1:{server.server_port}/?k={token}"
    if app_mode:
        # Die normale Ausgabe gehört der App; alles andere geht ins Protokoll (stderr).
        channel, sys.stdout = sys.stdout, sys.stderr

        def emit(line):
            print(line, file=channel, flush=True)

        def watch():  # Ende der App = Ende der Eingabe = Ende des Servers
            sys.stdin.buffer.read()
            server.shutdown()

        emit(f"URL {address}")
        print(f"[{config.now():%d.%m. %H:%M}] App gestartet, Port {server.server_port}", flush=True)
        threading.Thread(target=watch, daemon=True).start()
        threading.Thread(target=_schedule, args=(emit,), daemon=True).start()
    else:
        print(f"Coach läuft: {address}\nBeenden mit Ctrl+C.", flush=True)
        if open_browser:
            webbrowser.open(address)
    try:
        server.serve_forever()
    finally:
        server.server_close()
