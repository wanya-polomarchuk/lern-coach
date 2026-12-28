"""Die Übungsabläufe im Terminal: Einstufungstest, Stochastik, Simulationen, Python."""

import math
import random
import re
import subprocess
import sys
import time

from . import config, llm, stochastics, tutor
from .python_tasks import TASKS, starter


def level_for(skill) -> int:
    mastery = skill["mastery"] if skill else 0.3
    return 1 if mastery < 0.45 else 2 if mastery < 0.75 else 3


def pick_topic(store, rng=random, exclude=None) -> str:
    """Fällige Wiederholungen zuerst, sonst bevorzugt das, was noch schwach ist."""
    due = [t for t in store.due_topics() if t in stochastics.TOPICS and t != exclude]
    if due:
        return due[0]
    topics = [t for t in stochastics.TOPICS if t != exclude]
    weights = [(1.05 - (store.skill(t) or {"mastery": 0.3})["mastery"]) ** 2 for t in topics]
    return rng.choices(topics, weights=weights)[0]


def leaks(text: str, exercise) -> bool:
    """Steht das Ergebnis schon in der Antwort der KI?"""
    value = float(exercise.answer)
    for match in re.finditer(r"(\d+)\s*/\s*(\d+)|\d+(?:[.,]\d+)?\s*%?", text):
        if match.group(1):
            found = int(match.group(1)) / max(int(match.group(2)), 1)
        else:
            raw = match.group(0).replace(",", ".").strip()
            found = float(raw.rstrip("% ")) / (100 if raw.endswith("%") else 1)
        # Kleine ganze Zahlen (2 Würfel, 3 Züge) kommen ständig vor und zählen nicht.
        if value == int(value) and abs(value) <= 10:
            continue
        if math.isclose(found, value, rel_tol=0.002):
            return True
    return False


def ask_exercise(cfg, store, exercise, mode="ueben") -> bool | None:
    """Stellt eine Aufgabe. True/False = richtig/falsch beim ersten Mal, None = Abbruch."""
    testing = mode == "test"
    print(f"\n[{stochastics.TOPICS[exercise.topic]} · Stufe {exercise.level}]\n{exercise.text}")
    store.set("last_exercise", [exercise.topic, exercise.level, exercise.seed])
    hints, result, tries = 0, None, 0

    def remember(correct, given):
        nonlocal result
        if result is None:
            result = correct
            # Mit Hinweisen gelöst zählt, hebt das Können aber nur wie eine leichte Aufgabe.
            level = 1 if hints and correct else exercise.level
            store.record(exercise.topic, level, correct, exercise.text, given,
                         stochastics.fmt(exercise.answer), mode)

    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if not line:
            continue
        if line == "q":
            return None
        if line in ("s", "w"):
            remember(False, "")
            print(f"Lösung: {stochastics.fmt(exercise.answer)}\n{exercise.solution}")
            return result
        if line == "h" and not testing:
            if hints < len(exercise.hints):
                print("Hinweis:", exercise.hints[hints])
                hints += 1
            else:
                print("Keine weiteren Hinweise. Mit ?deine Frage kannst du den Coach fragen.")
            continue
        if line.startswith("?") and not testing:
            try:
                reply = tutor.answer_question(cfg, exercise, line[1:].strip() or "Ich komme nicht weiter.")
            except llm.LLMError as error:
                print(error)
                continue
            hints += 1
            print("Die KI wollte das Ergebnis verraten. Nimm lieber h." if leaks(reply, exercise) else reply)
            continue
        try:
            value = stochastics.parse_number(line)
        except ValueError as error:
            print(error)
            continue
        tries += 1
        if stochastics.is_correct(exercise, value):
            remember(True, line)
            if not testing:
                print(f"Richtig. {exercise.solution}")
            return result
        remember(False, line)
        if testing:
            return result
        if tries >= 2:
            print(f"Leider nein. Lösung: {stochastics.fmt(exercise.answer)}\n{exercise.solution}")
            return result
        print("Noch nicht. Ein Versuch noch (h = Hinweis).")


def _log(store, area, started):
    minutes = min(60, math.ceil((time.time() - started) / 60))
    store.add_practice(area, minutes)
    return minutes


def session(cfg, store, topic=None, count=6):
    print("Antwort als Bruch, Dezimalzahl (4 Stellen) oder Term. h Hinweis · ?Frage · s Lösung · q Ende")
    started, done, right, previous = time.time(), 0, 0, None
    for _ in range(count):
        chosen = topic or pick_topic(store, exclude=previous)
        exercise = stochastics.make(chosen, level_for(store.skill(chosen)))
        outcome = ask_exercise(cfg, store, exercise)
        if outcome is None:
            break
        done, right, previous = done + 1, right + outcome, chosen
    if done:
        minutes = _log(store, "stochastik", started)
        print(f"\n{right} von {done} beim ersten Versuch · {minutes} min. Falsche kommen morgen wieder.")
        print("Idee: ./coach sim prüft die letzte Aufgabe mit deiner eigenen Simulation.")


def placement(cfg, store):
    print("Einstufungstest: eine Aufgabe pro Thema, ein Versuch, keine Hinweise.\n"
          "w = weiß nicht (völlig okay), q = später weitermachen. Taschenrechner ist erlaubt.")
    started = time.time()
    done = set(store.get("placement_done", []))
    for topic in stochastics.TOPICS:
        if topic in done:
            continue
        if ask_exercise(cfg, store, stochastics.make(topic, 2), "test") is None:
            break
        done.add(topic)
        store.set("placement_done", sorted(done))
    _log(store, "stochastik", started)
    if len(done) == len(stochastics.TOPICS):
        print("\nFertig. Dein Stand:")
        show_skills(store)


def show_skills(store):
    for topic, title in stochastics.TOPICS.items():
        skill = store.skill(topic)
        if skill:
            filled = round(skill["mastery"] * 10)
            print(f"  {title:32} {'█' * filled}{'·' * (10 - filled)}  wieder am {skill['due']}")
        else:
            print(f"  {title:32} noch nicht geübt")


def run_runner(args, timeout) -> tuple[bool, str]:
    """Führt deinen Code in einem eigenen Prozess aus: (bestanden?, Ausgabe)."""
    command = [sys.executable, "-m", "coachlib.runner", *map(str, args)]
    try:
        result = subprocess.run(command, cwd=config.ROOT, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"Abgebrochen nach {timeout} s: Endlosschleife oder viel zu langsam."
    return result.returncode == 0, (result.stdout + result.stderr).strip()


# --- Simulationen ---------------------------------------------------------
def prepare_sim(store):
    """Legt die Datei für eine Simulation der letzten Aufgabe an: (Aufgabe, Pfad)."""
    last = store.get("last_exercise")
    exercise = stochastics.make(*last) if last else None
    while exercise is None or exercise.trial is None:
        exercise = stochastics.make(pick_topic(store), 1)
    path = config.EXERCISES / "simulationen" / f"{exercise.topic}{exercise.level}_{exercise.seed}.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(
            f'''"""{exercise.text}\n\nGib die geschätzte Wahrscheinlichkeit bzw. den Mittelwert zurück.\n'''
            'Prüfen: in der App oder mit ./coach sim check\n"""\n\nimport random\n\n\n'
            "def simuliere(versuche: int) -> float:\n    pass\n", encoding="utf-8")
    store.set("current_sim", [str(path), exercise.topic, exercise.level, exercise.seed, time.time()])
    return exercise, path


def grade_sim(store):
    """(bestanden?, Ausgabe) oder None, wenn keine Simulation offen ist."""
    current = store.get("current_sim")
    if not current:
        return None
    path, topic, level, seed, started = current
    passed, output = run_runner(["sim", path, topic, level, seed], timeout=90)
    if passed:
        _log(store, "stochastik", started)
        store.set("current_sim", None)
    return passed, output


def new_sim(store):
    exercise, path = prepare_sim(store)
    print(f"{exercise.text}\n\nSchreibe die Simulation in:\n  {path}\nDann: ./coach sim check")


def check_sim(store):
    result = grade_sim(store)
    print(result[1] if result else "Noch keine Simulation offen: ./coach sim")


# --- Python ---------------------------------------------------------------
def task_path(task):
    return config.EXERCISES / "python" / f"{task.id}.py"


def next_task(store):
    """Die leichteste ungelöste Aufgabe, danach fällige Wiederholungen."""
    solved = store.get("solved", [])
    for task in sorted(TASKS.values(), key=lambda t: t.level):
        if task.id not in solved:
            return task, False
    due = [t for t in store.due_topics() if t.startswith("py-")]
    return (TASKS[due[0][3:]], True) if due else (None, False)


def prepare_task(store, task_id=None):
    """Legt die Datei zur Aufgabe an: (Aufgabe, Pfad) oder (None, None)."""
    task = TASKS.get(task_id) if task_id else next_task(store)[0]
    if not task:
        return None, None
    path = task_path(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    current = store.get("current_task")
    started = bool(current) and current[0] == task.id
    repeat = task.id in store.get("solved", []) and "py-" + task.id in store.due_topics()
    # Wiederholung: einmal von vorn beginnen, die alte Lösung bleibt erhalten.
    if repeat and not started and path.exists():
        path.replace(path.with_suffix(f".{config.today().isoformat()}.alt"))
    if not path.exists():
        path.write_text(starter(task), encoding="utf-8")
    if not started:
        store.set("current_task", [task.id, time.time()])
    return task, path


def open_task(store, task_id=None):
    task, path = prepare_task(store, task_id)
    if not task:
        print("Unbekannte Aufgabe." if task_id else "Alles gelöst und nichts fällig. Stark.")
        return
    print(f"{task.title} (Stufe {task.level})\n{task.description}\n\nDatei: {path}\nPrüfen: ./coach python check")


def grade_task(store, task_id) -> tuple[bool, str]:
    task, path = TASKS[task_id], task_path(TASKS[task_id])
    if not path.exists():
        return False, f"Datei fehlt: {path}"
    passed, output = run_runner(["aufgabe", path, task_id], timeout=30)
    store.record("py-" + task_id, task.level, passed, task.title, "", "Tests bestanden", "python")
    if passed:
        store.set("solved", sorted(set(store.get("solved", [])) | {task_id}))
        current = store.get("current_task")
        if current and current[0] == task_id:
            _log(store, "python", current[1])
            store.set("current_task", None)
    return passed, output


def check_task(cfg, store, task_id=None):
    current = store.get("current_task")
    task_id = task_id or (current and current[0])
    if task_id not in TASKS:
        print("Keine offene Aufgabe: ./coach python")
        return
    passed, output = grade_task(store, task_id)
    print(output)
    if passed:
        print("Weiter: ./coach python · Feedback zum Stil: ./coach python review " + task_id)


def review(cfg, store, task_id=None):
    solved = store.get("solved", [])
    task_id = task_id or (store.get("current_task") or [None])[0] or (solved[-1] if solved else None)
    if task_id not in TASKS or not task_path(TASKS[task_id]).exists():
        print("Welche Aufgabe? ./coach python review <id>")
        return
    tutor.review_code(cfg, TASKS[task_id], task_path(TASKS[task_id]).read_text(encoding="utf-8"))
