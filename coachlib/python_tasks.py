"""Python-Aufgaben mit automatischen Tests. Du schreibst den Code, die Tests urteilen."""

import math
import random
from dataclasses import dataclass
from itertools import product
from typing import Callable


@dataclass
class Task:
    id: str
    level: int
    title: str
    signature: str
    description: str
    test: Callable


def call(function, args):
    return f"{function.__name__}({', '.join(map(repr, args))})"


def eq(function, *args, expected):
    got = function(*args)
    assert got == expected, f"{call(function, args)} ergab {got!r}, erwartet {expected!r}"


def near(function, *args, expected, tol):
    got = function(*args)
    assert isinstance(got, (int, float)) and abs(got - expected) <= tol, (
        f"{call(function, args)} ergab {got!r}, erwartet etwa {expected:.4f}")


def t_summe(m):
    eq(m.summe_gerade, [1, 2, 3, 4], expected=6)
    eq(m.summe_gerade, [], expected=0)
    eq(m.summe_gerade, [-2, 7, 10], expected=8)


def t_vokale(m):
    eq(m.zaehle_vokale, "Stochastik", expected=3)
    eq(m.zaehle_vokale, "AEIOU xyz", expected=5)
    eq(m.zaehle_vokale, "", expected=0)


def t_haeufigkeit(m):
    eq(m.haeufigkeiten, ["a", "b", "a"], expected={"a": 2, "b": 1})
    eq(m.haeufigkeiten, [], expected={})


def t_zweit(m):
    eq(m.zweitgroesste, [3, 1, 4, 1, 5], expected=4)
    eq(m.zweitgroesste, [5, 5, 2], expected=2)
    eq(m.zweitgroesste, [7, 7], expected=None)


def t_primzahlen(m):
    eq(m.primzahlen, 30, expected=[2, 3, 5, 7, 11, 13, 17, 19, 23, 29])
    eq(m.primzahlen, 1, expected=[])
    assert len(m.primzahlen(200_000)) == 17984, "Zu viele oder zu wenige Primzahlen bis 200000"


def t_suche(m):
    data = [1, 3, 5, 7, 9, 11]
    for i, x in enumerate(data):
        eq(m.binaere_suche, data, x, expected=i)
    eq(m.binaere_suche, data, 4, expected=-1)
    eq(m.binaere_suche, [], 1, expected=-1)

    class Counting(list):
        reads = 0

        def __getitem__(self, i):
            Counting.reads += 1
            return super().__getitem__(i)

    m.binaere_suche(Counting(range(100_000)), 99_999)
    assert 0 < Counting.reads <= 60, "Das war keine binäre Suche (zu viele oder keine Indexzugriffe)"


def t_binom(m):
    near(m.binomial, 5, 2, 0.5, expected=0.3125, tol=1e-9)
    near(m.binomial, 100, 0, 0.01, expected=0.99**100, tol=1e-9)
    near(m.binomial, 10, 10, 0.3, expected=0.3**10, tol=1e-12)


def t_augensumme(m):
    def expected(n):
        result = {}
        for roll in product(range(1, 7), repeat=n):
            result[sum(roll)] = result.get(sum(roll), 0) + 1
        return result

    eq(m.augensummen, 1, expected=expected(1))
    eq(m.augensummen, 3, expected=expected(3))
    big = m.augensummen(30)  # mit Ausprobieren aller Würfe unmöglich
    assert sum(big.values()) == 6**30, "Für n = 30 stimmt die Gesamtzahl nicht"


def t_monty(m):
    random.seed(1)
    near(m.monty_hall, 100_000, True, expected=2 / 3, tol=0.01)
    near(m.monty_hall, 100_000, False, expected=1 / 3, tol=0.01)


def t_geburtstag(m):
    random.seed(2)
    near(m.geburtstag, 23, 40_000, expected=0.5073, tol=0.012)
    near(m.geburtstag, 50, 40_000, expected=0.9704, tol=0.008)


def t_ruin(m):
    random.seed(3)
    near(m.ruin, 3, 10, 0.5, 40_000, expected=0.7, tol=0.012)
    q = 0.55 / 0.45
    near(m.ruin, 5, 10, 0.45, 40_000, expected=(q**10 - q**5) / (q**10 - 1), tol=0.012)


def t_statistik(m):
    s = m.LaufendeStatistik()
    for x in [2, 4, 4, 4, 5, 5, 7, 9]:
        s.add(x)
    near(s.mittelwert, expected=5, tol=1e-9)
    near(s.varianz, expected=4, tol=1e-9)
    big = m.LaufendeStatistik()
    for x in [1e9 + 1, 1e9 + 2, 1e9 + 3]:
        big.add(x)
    near(big.varianz, expected=2 / 3, tol=1e-6)


def t_markow(m):
    matrix = [[0.9, 0.1], [0.5, 0.5]]
    got = m.nach_schritten([1.0, 0.0], matrix, 2)
    assert len(got) == 2 and math.isclose(got[0], 0.86) and math.isclose(got[1], 0.14), f"2 Schritte: {got}"
    got = m.nach_schritten([0.0, 1.0], matrix, 200)
    assert math.isclose(got[0], 5 / 6, abs_tol=1e-9), f"Langfristig: {got}"


TASKS = {t.id: t for t in [
    Task("summe", 1, "Summe der geraden Zahlen", "def summe_gerade(zahlen: list[int]) -> int:",
         "Gib die Summe aller geraden Zahlen zurück.", t_summe),
    Task("vokale", 1, "Vokale zählen", "def zaehle_vokale(text: str) -> int:",
         "Zähle a, e, i, o, u (groß und klein).", t_vokale),
    Task("haeufigkeit", 1, "Häufigkeiten", "def haeufigkeiten(werte: list) -> dict:",
         "Gib ein Dictionary Wert -> Anzahl zurück.", t_haeufigkeit),
    Task("zweit", 2, "Zweitgrößte Zahl", "def zweitgroesste(zahlen: list[int]):",
         "Zweitgrößter VERSCHIEDENER Wert, sonst None.", t_zweit),
    Task("primzahlen", 2, "Sieb des Eratosthenes", "def primzahlen(n: int) -> list[int]:",
         "Alle Primzahlen bis einschließlich n. Muss auch für n = 200000 schnell sein.", t_primzahlen),
    Task("suche", 2, "Binäre Suche", "def binaere_suche(liste: list[int], x: int) -> int:",
         "Index von x in der sortierten Liste, sonst -1. Laufzeit O(log n), Zugriff per liste[i].", t_suche),
    Task("binomial", 2, "Binomialverteilung", "def binomial(n: int, k: int, p: float) -> float:",
         "P(X = k). Schreibe den Binomialkoeffizienten selbst.", t_binom),
    Task("monty", 2, "Ziegenproblem simulieren", "def monty_hall(versuche: int, wechseln: bool) -> float:",
         "Anteil der Gewinne beim Ziegenproblem, mit dem Modul random.", t_monty),
    Task("geburtstag", 2, "Geburtstagsproblem", "def geburtstag(personen: int, versuche: int) -> float:",
         "Simuliere P(mindestens zwei haben am selben von 365 Tagen Geburtstag).", t_geburtstag),
    Task("augensumme", 3, "Augensummen per DP", "def augensummen(n: int) -> dict[int, int]:",
         "Für n Würfel: Summe -> Anzahl der Würfe. Muss auch für n = 30 gehen.", t_augensumme),
    Task("ruin", 3, "Spielerruin", "def ruin(start: int, ziel: int, p: float, versuche: int) -> float:",
         "Du setzt je 1 und gewinnst mit p. Simuliere P(du erreichst 0, bevor du 'ziel' erreichst).", t_ruin),
    Task("statistik", 3, "Laufende Statistik (Klasse)", "class LaufendeStatistik:",
         "Methoden add(x), mittelwert(), varianz() (durch n). Ohne alle Werte zu speichern und numerisch "
         "stabil auch bei sehr großen Werten (Stichwort: Welford).", t_statistik),
    Task("markow", 3, "Markow-Kette", "def nach_schritten(verteilung: list, matrix: list, schritte: int) -> list:",
         "matrix[i][j] = P(von i nach j). Gib die Verteilung nach den Schritten zurück, ohne numpy.", t_markow),
]}


def starter(task: Task) -> str:
    body = "    pass"
    return f'"""{task.title} (Stufe {task.level})\n\n{task.description}\n"""\n\n\n{task.signature}\n{body}\n'
