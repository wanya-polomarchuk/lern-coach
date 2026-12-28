"""Führt deine Lösung in einem eigenen Prozess aus (mit Zeitlimit).

Aufruf: python -m coachlib.runner aufgabe <datei> <id>
        python -m coachlib.runner sim <datei> <thema> <stufe> <seed>
"""

import importlib.util
import random
import sys
import traceback


def load(path):
    spec = importlib.util.spec_from_file_location("loesung", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_task(path, task_id):
    from .python_tasks import TASKS
    TASKS[task_id].test(load(path))
    print("Alle Tests bestanden.")


def check_sim(path, topic, level, seed, trials=200_000):
    from . import stochastics
    exercise = stochastics.make(topic, int(level), int(seed))
    expected = float(exercise.answer)
    random.seed(0)
    got = load(path).simuliere(trials)
    # Toleranz aus der Streuung einer Referenzsimulation (etwa 5 Standardfehler).
    reference = random.Random(1)
    sample = [float(exercise.trial(reference)) for _ in range(4000)]
    mean = sum(sample) / len(sample)
    std = (sum((x - mean) ** 2 for x in sample) / len(sample)) ** 0.5
    tol = max(5 * std / trials**0.5, 0.002)
    assert isinstance(got, (int, float)), "simuliere() muss eine Zahl zurückgeben."
    assert abs(got - expected) <= tol, f"Deine Simulation: {got:.4f}, exakt: {expected:.4f} (Toleranz {tol:.4f})"
    print(f"Passt: Simulation {got:.4f}, exakt {expected:.4f}.")


def main():
    mode, path, *args = sys.argv[1:]
    try:
        {"aufgabe": check_task, "sim": check_sim}[mode](path, *args)
    except AssertionError as error:
        print(f"Noch nicht richtig: {error}")
        sys.exit(1)
    except Exception:
        lines = traceback.format_exc().strip().splitlines()
        print("Fehler in deinem Code:\n" + "\n".join(lines[-6:]))
        sys.exit(1)


if __name__ == "__main__":
    main()
