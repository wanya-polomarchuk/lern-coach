"""Stochastik-Aufgaben mit im Code berechneter Lösung. Die KI rechnet hier nie selbst.

Jede Aufgabe entsteht aus (Thema, Stufe, seed) und ist damit reproduzierbar.
`trial` ist EIN Zufallsversuch; sein Mittelwert ist die Lösung (für Tests und `coach sim`).
"""

import ast
import math
import operator
import random
import re
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product
from statistics import NormalDist
from typing import Callable


@dataclass
class Exercise:
    text: str
    answer: object  # Fraction | int | float
    hints: list[str]
    solution: str
    trial: Callable | None = None
    tol: float | None = None  # erlaubte absolute Abweichung
    topic: str = ""
    level: int = 0
    seed: int = 0


def fmt(value) -> str:
    if isinstance(value, int):
        return str(value)
    if isinstance(value, F):
        if value.denominator == 1:
            return str(value.numerator)
        if value.denominator <= 100_000:
            return f"{value.numerator}/{value.denominator} ≈ {float(value):.4f}"
    return f"{float(value):.6g}" if abs(float(value)) < 0.001 else f"{float(value):.4f}"


def pmf(n, k, p):
    return math.comb(n, k) * p**k * (1 - p) ** (n - k)


def cdf(n, k, p):
    return sum(pmf(n, i, p) for i in range(0, k + 1))


def hits(r, n, p):
    """Ein binomialverteilter Zufallswert."""
    p = float(p)
    return sum(r.random() < p for _ in range(n))


def pct(x) -> str:
    return f"{float(x) * 100:g} %"


# --- Laplace --------------------------------------------------------------
def laplace1(r):
    k = r.randint(3, 5)
    return Exercise(
        f"Du würfelst einmal mit einem fairen Würfel. P(Augenzahl mindestens {k})?",
        F(7 - k, 6), ["Zähle die günstigen Ergebnisse.", "Laplace: günstige / mögliche."],
        f"Günstig sind {k} bis 6, also {7 - k} von 6.",
        lambda g: g.randint(1, 6) >= k)


def _dice_sum(r, dice, low, high):
    s = r.randint(low, high)
    count = sum(sum(roll) == s for roll in product(range(1, 7), repeat=dice))
    return Exercise(
        f"Du würfelst mit {dice} fairen Würfeln. P(Augensumme = {s})?",
        F(count, 6**dice),
        [f"Wie viele Ergebnisse gibt es insgesamt? Die Würfel sind unterscheidbar.",
         "Liste die Zerlegungen der Summe systematisch auf und zähle alle Reihenfolgen."],
        f"{count} von {6**dice} Ergebnissen haben die Summe {s}.",
        lambda g: sum(g.randint(1, 6) for _ in range(dice)) == s)


def laplace2(r):
    return _dice_sum(r, 2, 4, 10)


def laplace3(r):
    return _dice_sum(r, 3, 7, 14)


# --- Kombinatorik ---------------------------------------------------------
def kombinatorik1(r):
    n = r.randint(8, 14)
    k = r.randint(3, 5)
    return Exercise(
        f"Aus {n} Personen wird ein Team aus {k} Personen gewählt (ohne Rollen). Wie viele Teams gibt es?",
        math.comb(n, k), ["Spielt die Reihenfolge eine Rolle?", "Binomialkoeffizient."],
        f"comb({n},{k}) = {math.comb(n, k)}")


def kombinatorik2(r):
    word = r.choice(["ANNA", "LEMMA", "BANANE", "STATISTIK", "KAKAO", "MISSISSIPPI", "RADAR"])
    counts = [word.count(c) for c in sorted(set(word))]
    answer = math.factorial(len(word))
    for c in counts:
        answer //= math.factorial(c)
    return Exercise(
        f"Wie viele verschiedene Buchstabenfolgen lassen sich aus allen Buchstaben von {word} bilden?",
        answer,
        ["Tu erst so, als wären alle Buchstaben verschieden.",
         "Gleiche Buchstaben zu vertauschen ändert nichts: durch ihre Fakultäten teilen."],
        f"{len(word)}! / Produkt der Fakultäten der Häufigkeiten {counts} = {answer}")


def kombinatorik3(r):
    girls, boys, size = r.randint(5, 7), r.randint(6, 9), r.randint(4, 5)
    answer = sum(math.comb(girls, g) * math.comb(boys, size - g) for g in range(2, size + 1))
    return Exercise(
        f"Aus {girls} Mädchen und {boys} Jungen wird ein Ausschuss mit {size} Personen gewählt. "
        "Wie viele Ausschüsse enthalten mindestens 2 Mädchen?",
        answer,
        ["Fallunterscheidung nach der Anzahl der Mädchen (oder Gegenereignis).",
         "Für g Mädchen: comb(Mädchen, g) * comb(Jungen, Rest)."],
        f"Summe über g = 2..{size} von comb({girls},g)*comb({boys},{size}-g) = {answer}")


# --- Pfadregeln -----------------------------------------------------------
def pfad1(r):
    red, blue = r.randint(2, 6), r.randint(2, 6)
    p = F(red, red + blue)
    return Exercise(
        f"Urne mit {red} roten und {blue} blauen Kugeln. Zweimal ziehen MIT Zurücklegen. P(beide rot)?",
        p * p, ["Zeichne das Baumdiagramm.", "Entlang eines Pfades wird multipliziert."],
        f"({p})² = {p * p}", lambda g: g.random() < float(p) and g.random() < float(p))


def _urn(red, blue):
    return ["R"] * red + ["B"] * blue


def pfad2(r):
    red, blue = r.randint(3, 6), r.randint(3, 6)
    n = red + blue
    answer = F(2 * red * blue, n * (n - 1))
    return Exercise(
        f"Urne mit {red} roten und {blue} blauen Kugeln. Zweimal ziehen OHNE Zurücklegen. P(genau eine rot)?",
        answer, ["Welche Pfade gehören dazu?", "Es sind zwei Pfade: RB und BR."],
        f"2 · {red}/{n} · {blue}/{n - 1} = {answer}",
        lambda g: g.sample(_urn(red, blue), 2).count("R") == 1)


def pfad3(r):
    red, blue = r.randint(3, 6), r.randint(3, 6)
    answer = F(math.comb(red, 2) * blue + math.comb(red, 3), math.comb(red + blue, 3))
    return Exercise(
        f"Urne mit {red} roten und {blue} blauen Kugeln. Drei Kugeln ohne Zurücklegen. P(mindestens 2 rot)?",
        answer, ["'Mindestens 2' heißt genau 2 oder genau 3.", "Hypergeometrisch: mit comb zählen."],
        f"(comb({red},2)·{blue} + comb({red},3)) / comb({red + blue},3) = {answer}",
        lambda g: g.sample(_urn(red, blue), 3).count("R") >= 2)


# --- Gegenereignis --------------------------------------------------------
def gegen1(r):
    n = r.randint(3, 6)
    answer = 1 - F(5, 6) ** n
    return Exercise(
        f"Du würfelst {n}-mal. P(mindestens eine Sechs)?",
        answer, ["Direkt zählen ist mühsam. Was ist das Gegenteil?", "Gegenereignis: gar keine Sechs."],
        f"1 - (5/6)^{n} = {fmt(answer)}",
        lambda g: any(g.randint(1, 6) == 6 for _ in range(n)))


def gegen2(r):
    p, n = F(r.choice([2, 3, 5, 8, 10]), 100), r.randint(10, 20)
    answer = 1 - (1 - p) ** n
    return Exercise(
        f"Jedes Bauteil ist unabhängig mit {pct(p)} defekt. P(unter {n} Teilen mindestens ein defektes)?",
        answer, ["Gegenereignis benutzen.", "Alle Teile in Ordnung: (1-p)^n."],
        f"1 - {float(1 - p):g}^{n} ≈ {float(answer):.4f}", lambda g: hits(g, n, p) >= 1)


def gegen3(r):
    name, p = r.choice([("eine Sechs beim Würfeln", F(1, 6)), ("ein Treffer mit p = 0,1", F(1, 10)),
                        ("ein Gewinnlos (5 % Gewinnchance)", F(1, 20))])
    q = r.choice([0.9, 0.95, 0.99])
    n = 1
    while 1 - (1 - p) ** n < q:
        n += 1
    return Exercise(
        f"Wie viele Versuche braucht man mindestens, damit mit Wahrscheinlichkeit ≥ {pct(q)} "
        f"mindestens einmal {name} dabei ist?",
        n, ["Stelle eine Ungleichung mit dem Gegenereignis auf.",
            "Logarithmieren. Vorsicht: ln einer Zahl unter 1 ist negativ, das Zeichen dreht sich."],
        f"1 - (1-p)^n ≥ {q:g}  ⇒  n ≥ ln({1 - q:.2g}) / ln({float(1 - p):.4f}), also n = {n}")


# --- Bedingte Wahrscheinlichkeit ------------------------------------------
def bedingt1(r):
    chess = r.randint(12, 30)
    both = r.randint(3, chess - 4)
    tennis, total = both + r.randint(5, 20), 90
    return Exercise(
        f"Von {total} Personen spielen {chess} Schach, {tennis} Tennis und {both} beides. "
        "Eine zufällige Person spielt Schach. Wie wahrscheinlich spielt sie auch Tennis?",
        F(both, chess), ["Die Bedingung legt die Grundmenge fest.", "Nur noch die Schachspielenden zählen."],
        f"{both}/{chess}", lambda g: g.randrange(chess) < both)


def bedingt2(r):
    prev = F(r.choice([5, 10, 20]), 1000)
    sens = F(r.choice([95, 99]), 100)
    spec = F(r.choice([90, 95, 98]), 100)
    answer = prev * sens / (prev * sens + (1 - prev) * (1 - spec))

    def trial(g):
        while True:  # nur positiv Getestete zählen
            sick = g.random() < float(prev)
            if g.random() < float(sens if sick else 1 - spec):
                return sick

    return Exercise(
        f"{pct(prev)} sind krank. Der Test erkennt Kranke zu {pct(sens)} richtig und Gesunde zu {pct(spec)}. "
        "Jemand wird positiv getestet. P(wirklich krank)?",
        answer, ["Zeichne Baum oder Vierfeldertafel. Rechne notfalls mit 100 000 Personen.",
                 "Bayes: richtig positive / alle positiven."],
        f"{float(prev * sens):.5f} / ({float(prev * sens):.5f} + {float((1 - prev) * (1 - spec)):.5f}) "
        f"≈ {float(answer):.4f}", trial)


def bedingt3(r):
    share = F(r.choice([30, 40, 60, 70]), 100)
    err_a, err_b = F(r.randint(1, 4), 100), F(r.randint(5, 9), 100)
    answer = share * err_a / (share * err_a + (1 - share) * err_b)

    def trial(g):
        while True:  # nur defekte Teile zählen
            from_a = g.random() < float(share)
            if g.random() < float(err_a if from_a else err_b):
                return from_a

    return Exercise(
        f"Maschine A produziert {pct(share)} aller Teile (Ausschuss {pct(err_a)}), Maschine B den Rest "
        f"(Ausschuss {pct(err_b)}). Ein Teil ist defekt. P(es stammt von A)?",
        answer, ["Gesucht ist die umgekehrte Bedingung.", "Totale Wahrscheinlichkeit für 'defekt' in den Nenner."],
        f"Bayes: {float(share * err_a):.4f} / {float(share * err_a + (1 - share) * err_b):.4f}", trial)


# --- Ereignisse verknüpfen ------------------------------------------------
def vierfelder1(r):
    a, b = r.randint(3, 6), r.randint(3, 6)
    both = r.randint(max(1, a + b - 10), min(a, b) - 1)
    pa, pb, pab = F(a, 10), F(b, 10), F(both, 10)
    return Exercise(
        f"P(A) = {float(pa)}, P(B) = {float(pb)}, P(A∩B) = {float(pab)}. P(A∪B)?",
        pa + pb - pab, ["Male ein Venn-Diagramm.", "Der Schnitt wird sonst doppelt gezählt."],
        f"{float(pa)} + {float(pb)} - {float(pab)} = {float(pa + pb - pab)}")


def vierfelder2(r):
    pa, pb = F(r.randint(2, 8), 10), F(r.randint(2, 8), 10)
    answer = pa * (1 - pb) + pb * (1 - pa)
    return Exercise(
        f"A und B sind unabhängig mit P(A) = {float(pa)} und P(B) = {float(pb)}. P(genau eines tritt ein)?",
        answer, ["Unabhängig heißt: P(A∩B) = P(A)·P(B).", "A ohne B plus B ohne A."],
        f"P(A)(1-P(B)) + P(B)(1-P(A)) = {float(answer)}",
        lambda g: (g.random() < float(pa)) != (g.random() < float(pb)))


def vierfelder3(r):
    a, x, y = F(r.randint(2, 7), 10), F(r.randint(6, 9), 10), F(r.randint(1, 4), 10)
    answer = a * (1 - x) / (a * (1 - x) + (1 - a) * (1 - y))

    def trial(g):
        while True:  # nur Fälle ohne B zählen
            in_a = g.random() < float(a)
            if not g.random() < float(x if in_a else y):
                return in_a

    return Exercise(
        f"P(A) = {float(a)}. Falls A eintritt, tritt B mit {float(x)} ein, sonst mit {float(y)}. "
        "B ist NICHT eingetreten. Wie wahrscheinlich war A?",
        answer, ["Vierfeldertafel aufstellen.", "Gesucht: P(A∩nicht B) / P(nicht B)."],
        f"{float(a * (1 - x)):.3f} / {float(a * (1 - x) + (1 - a) * (1 - y)):.3f}", trial)


# --- Erwartungswert und Varianz -------------------------------------------
def erwartung1(r):
    stake, win6, win5 = r.randint(1, 3), r.randint(5, 12), r.randint(1, 4)
    answer = F(win6 + win5, 6) - stake
    pay = {6: win6, 5: win5}
    return Exercise(
        f"Einsatz {stake} €. Du würfelst einmal: Bei 6 bekommst du {win6} €, bei 5 bekommst du {win5} €, "
        "sonst nichts. Erwarteter Gewinn (Auszahlung minus Einsatz) in €? (kann negativ sein)",
        answer, ["E(X) = Summe aus Wert mal Wahrscheinlichkeit.", "Den Einsatz nicht vergessen."],
        f"({win6} + {win5})/6 - {stake} = {fmt(answer)}",
        lambda g: pay.get(g.randint(1, 6), 0) - stake)


def erwartung2(r):
    a, b = r.randint(2, 6), r.randint(8, 20)
    answer = F(3, 10) * a + F(1, 5) * b
    return Exercise(
        f"Glücksrad: mit 50 % 0 €, mit 30 % {a} €, mit 20 % {b} €. Bei welchem Einsatz ist das Spiel fair?",
        answer, ["Fair heißt: erwarteter Gewinn = 0.", "Einsatz = erwartete Auszahlung."],
        f"0,3·{a} + 0,2·{b} = {float(answer)}",
        lambda g: g.choices([0, a, b], weights=[5, 3, 2])[0])


def erwartung3(r):
    values = sorted(r.sample(range(0, 11), 3))
    weights = r.choice([(2, 1, 1), (1, 2, 2), (1, 2, 1), (3, 1, 1)])
    total = sum(weights)
    mu = sum(F(w, total) * v for v, w in zip(values, weights))
    var = sum(F(w, total) * (v - mu) ** 2 for v, w in zip(values, weights))
    table = ", ".join(f"P(X={v}) = {w}/{total}" for v, w in zip(values, weights))
    return Exercise(
        f"{table}. Berechne die Varianz Var(X).",
        var, ["Zuerst den Erwartungswert.", "Var(X) = E((X-μ)²) = E(X²) - μ²."],
        f"μ = {mu}, Var(X) = {fmt(var)}",
        lambda g: (g.choices(values, weights=weights)[0] - mu) ** 2)


# --- Binomialverteilung ---------------------------------------------------
def binomial1(r):
    n, k = r.randint(5, 8), r.randint(1, 3)
    p = r.choice([F(1, 6), F(1, 2), F(1, 4)])
    answer = pmf(n, k, p)
    return Exercise(
        f"X ist binomialverteilt mit n = {n}, p = {p}. P(X = {k})?",
        answer, ["Bernoulli-Formel.", "comb(n,k) · p^k · (1-p)^(n-k)"],
        f"comb({n},{k})·({p})^{k}·({1 - p})^{n - k} ≈ {float(answer):.4f}",
        lambda g: hits(g, n, p) == k)


def binomial2(r):
    n, p = r.choice([10, 12, 15, 20]), r.choice([F(1, 5), F(3, 10), F(2, 5)])
    k = max(1, int(n * p) + r.randint(-1, 1))
    answer = cdf(n, k, p)
    return Exercise(
        f"Eine Trefferwahrscheinlichkeit von {pct(p)}, {n} unabhängige Versuche. P(höchstens {k} Treffer)?",
        answer, ["Welche Verteilung ist das?", "Kumuliert: P(X=0) + ... + P(X=k), am Taschenrechner binomCdf."],
        f"P(X ≤ {k}) ≈ {float(answer):.4f}", lambda g: hits(g, n, p) <= k)


def binomial3(r):
    n, p = r.choice([50, 80, 100]), r.choice([F(1, 5), F(2, 5), F(1, 2)])
    mu, d = int(n * p), r.randint(3, 6)
    answer = cdf(n, mu + d, p) - cdf(n, mu - d - 1, p)
    return Exercise(
        f"X ~ B({n}; {float(p)}). P({mu - d} ≤ X ≤ {mu + d})?",
        float(answer), ["Als Differenz zweier kumulierter Wahrscheinlichkeiten.",
                        "Die untere Grenze gehört dazu: abziehen nur bis Grenze minus 1."],
        f"P(X ≤ {mu + d}) - P(X ≤ {mu - d - 1}) ≈ {float(answer):.4f}",
        lambda g: mu - d <= hits(g, n, p) <= mu + d)


# --- Kennzahlen -----------------------------------------------------------
def kennzahlen1(r):
    n, p = r.choice([50, 80, 120, 200]), r.choice([F(1, 5), F(1, 4), F(2, 5), F(1, 2)])
    return Exercise(
        f"Erwartungswert einer binomialverteilten Größe mit n = {n} und p = {float(p)}?",
        n * p, ["Was passiert im Mittel bei jedem einzelnen Versuch?", "μ = n·p"],
        f"{n}·{float(p)} = {float(n * p)}", lambda g: hits(g, n, p))


def kennzahlen2(r):
    n, p = r.choice([60, 90, 150, 240]), r.choice([F(1, 6), F(3, 10), F(1, 2), F(3, 5)])
    var = n * p * (1 - p)
    return Exercise(
        f"Standardabweichung σ von B({n}; {p})?",
        math.sqrt(var), ["Erst die Varianz.", "σ = √(n·p·(1-p))"],
        f"√{float(var):g} ≈ {math.sqrt(var):.4f}")


def kennzahlen3(r):
    n, p = r.choice([50, 100]), r.choice([F(1, 4), F(2, 5), F(1, 2)])
    mu, sigma = float(n * p), math.sqrt(n * p * (1 - p))
    low, high = math.ceil(mu - sigma), math.floor(mu + sigma)
    answer = float(cdf(n, high, p) - cdf(n, low - 1, p))
    return Exercise(
        f"X ~ B({n}; {float(p)}). Berechne exakt P(μ-σ ≤ X ≤ μ+σ).",
        answer, ["Berechne μ und σ.", "X ist ganzzahlig: Grenzen nach innen runden."],
        f"μ={mu:g}, σ={sigma:.3f}, also P({low} ≤ X ≤ {high}) ≈ {answer:.4f}",
        lambda g: low <= hits(g, n, p) <= high)


# --- Hypothesentests ------------------------------------------------------
def _critical_right(n, p0, alpha=F(5, 100)):
    k = 0
    while 1 - cdf(n, k - 1, p0) > alpha:
        k += 1
    return k


def hypothesen1(r):
    n, p0 = r.choice([50, 100]), r.choice([F(1, 5), F(3, 10), F(1, 2)])
    if r.random() < 0.5:
        k = _critical_right(n, p0)
        return Exercise(
            f"Rechtsseitiger Test: H0: p ≤ {float(p0)}, n = {n}, α = 5 %. "
            "Ab welcher Trefferzahl k wird H0 abgelehnt? (kleinstes k)",
            k, ["Gesucht: P(X ≥ k) ≤ 0,05 unter p0.", "Umschreiben: P(X ≤ k-1) ≥ 0,95."],
            f"Kleinstes k mit P(X ≥ k) ≤ 0,05 ist k = {k}.")
    k = 0
    while cdf(n, k + 1, p0) <= F(5, 100):
        k += 1
    return Exercise(
        f"Linksseitiger Test: H0: p ≥ {float(p0)}, n = {n}, α = 5 %. "
        "Bis zu welcher Trefferzahl k wird H0 abgelehnt? (größtes k)",
        k, ["Gesucht: P(X ≤ k) ≤ 0,05 unter p0.", "Taste dich an die Grenze heran."],
        f"Größtes k mit P(X ≤ k) ≤ 0,05 ist k = {k}.")


def _test_setup(r):
    n, p0 = r.choice([50, 100]), r.choice([F(1, 5), F(3, 10), F(2, 5)])
    k = _critical_right(n, p0)
    return n, p0, k


def hypothesen2(r):
    n, p0, k = _test_setup(r)
    answer = float(1 - cdf(n, k - 1, p0))
    return Exercise(
        f"H0: p = {float(p0)}, n = {n}, Ablehnungsbereich X ≥ {k}. Wahrscheinlichkeit für den Fehler 1. Art?",
        answer, ["Fehler 1. Art: H0 stimmt, wird aber abgelehnt.", "Also P(X ≥ k) mit p0."],
        f"P(X ≥ {k}) = 1 - P(X ≤ {k - 1}) ≈ {answer:.4f}", lambda g: hits(g, n, p0) >= k)


def hypothesen3(r):
    n, p0, k = _test_setup(r)
    p1 = p0 + F(15, 100)
    answer = float(cdf(n, k - 1, p1))
    return Exercise(
        f"H0: p = {float(p0)}, n = {n}, Ablehnungsbereich X ≥ {k}. Tatsächlich ist p = {float(p1)}. "
        "Wahrscheinlichkeit für den Fehler 2. Art?",
        answer, ["Fehler 2. Art: H0 ist falsch, wird aber nicht abgelehnt.",
                 "Also P(X ≤ k-1), jetzt mit dem wahren p."],
        f"P(X ≤ {k - 1}) mit p = {float(p1)} ≈ {answer:.4f}", lambda g: hits(g, n, p1) < k)


# --- Normalverteilung -----------------------------------------------------
def _normal(r):
    mu, sigma = r.choice([(100, 15), (170, 10), (500, 5), (50, 8)])
    return mu, sigma, NormalDist(mu, sigma)


def normal1(r):
    mu, sigma, dist = _normal(r)
    x = mu + sigma * r.choice([-1.5, -1, -0.5, 0.5, 1, 1.5, 2])
    answer = dist.cdf(x)
    return Exercise(
        f"X ist normalverteilt mit μ = {mu}, σ = {sigma}. P(X ≤ {x:g})?",
        answer, ["Standardisiere: z = (x-μ)/σ.", "Dann Φ(z) (Tabelle oder normCdf)."],
        f"Φ({(x - mu) / sigma:g}) ≈ {answer:.4f}", lambda g: g.gauss(mu, sigma) <= x)


def normal2(r):
    mu, sigma, dist = _normal(r)
    a, b = mu - sigma * r.choice([0.5, 1, 2]), mu + sigma * r.choice([0.5, 1.5, 2])
    answer = dist.cdf(b) - dist.cdf(a)
    return Exercise(
        f"X ist normalverteilt mit μ = {mu}, σ = {sigma}. P({a:g} ≤ X ≤ {b:g})?",
        answer, ["Differenz zweier Werte der Verteilungsfunktion.", "Φ(z_oben) - Φ(z_unten)"],
        f"≈ {answer:.4f}", lambda g: a <= g.gauss(mu, sigma) <= b)


def normal3(r):
    mu, sigma, dist = _normal(r)
    q = r.choice([0.9, 0.95, 0.99])
    answer = dist.inv_cdf(q)
    return Exercise(
        f"X ist normalverteilt mit μ = {mu}, σ = {sigma}. Welches x erfüllt P(X ≤ x) = {q:g}? (2 Nachkommastellen)",
        answer, ["Rückwärts: erst z mit Φ(z) = q suchen.", "x = μ + z·σ"],
        f"z ≈ {(answer - mu) / sigma:.4f}, also x ≈ {answer:.2f}", tol=sigma * 0.01)


# --- Knobeln wie im Quant-Interview ---------------------------------------
def quant1(r):
    name, p = r.choice([("eine 6", F(1, 6)), ("eine 5 oder 6", F(1, 3)), ("eine gerade Zahl", F(1, 2))])

    def trial(g):
        n = 1
        while g.random() >= float(p):
            n += 1
        return n

    return Exercise(
        f"Du würfelst, bis zum ersten Mal {name} kommt. Wie viele Würfe brauchst du im Mittel?",
        1 / p, ["Nenne den gesuchten Erwartungswert E und überlege, was nach dem 1. Wurf passiert.",
                "E = 1 + (1-p)·E"],
        f"E = 1/p = {1 / p}", trial)


def quant2(r):
    n = r.randint(3, 8)
    answer = 6 * (1 - F(5, 6) ** n)
    return Exercise(
        f"Du würfelst {n}-mal. Wie viele VERSCHIEDENE Augenzahlen siehst du im Erwartungswert?",
        answer, ["Zerlege die Anzahl in eine Summe von 0/1-Variablen, eine pro Augenzahl.",
                 "Linearität: 6 · P(die 1 kommt mindestens einmal vor)."],
        f"6·(1 - (5/6)^{n}) ≈ {float(answer):.4f}",
        lambda g: len({g.randint(1, 6) for _ in range(n)}))


def quant3(r):
    pattern, answer, path = r.choice([("KK", 6, "Zustände: nichts, K"), ("KZ", 4, "Zustände: nichts, K"),
                                      ("KKK", 14, "Zustände: nichts, K, KK"), ("KZK", 10, "Zustände: nichts, K, KZ")])

    def trial(g):
        seen, n = "", 0
        while not seen.endswith(pattern):
            seen = (seen + g.choice("KZ"))[-len(pattern):]
            n += 1
        return n

    return Exercise(
        f"Faire Münze (K/Z). Wie viele Würfe brauchst du im Mittel, bis zum ersten Mal '{pattern}' "
        "direkt hintereinander erscheint?",
        answer, ["Markow-Kette: Zustand = wie viel vom Muster du schon hast.",
                 f"{path}. Stelle je Zustand E = 1 + ... auf und löse das Gleichungssystem."],
        f"Das Gleichungssystem über die Zustände ergibt {answer}.", trial)


TOPICS = {
    "laplace": "Laplace",
    "kombinatorik": "Kombinatorik",
    "pfad": "Pfadregeln",
    "gegen": "Gegenereignis",
    "bedingt": "Bedingte Wahrscheinlichkeit",
    "vierfelder": "Ereignisse und Unabhängigkeit",
    "erwartung": "Erwartungswert und Varianz",
    "binomial": "Binomialverteilung",
    "kennzahlen": "μ, σ und Sigma-Umgebung",
    "hypothesen": "Hypothesentests",
    "normal": "Normalverteilung",
    "quant": "Quant-Knobeln",
}


def make(topic: str, level: int, seed: int | None = None) -> Exercise:
    seed = random.randrange(10**9) if seed is None else seed
    exercise = globals()[f"{topic}{level}"](random.Random(seed))
    exercise.topic, exercise.level, exercise.seed = topic, level, seed
    return exercise


# --- Antworten prüfen -----------------------------------------------------
def _limited_pow(a, b):
    if abs(b) > 2000 or abs(a) > 10**6:
        raise ValueError("Zahl zu groß")
    return a**b


def _limited_factorial(n):
    if not 0 <= n <= 500:
        raise ValueError("Fakultät außerhalb des Bereichs")
    return math.factorial(int(n))


def _comb(n, k):
    if not 0 <= n <= 5000:
        raise ValueError("Zahl zu groß")
    return math.comb(int(n), int(k))


OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Pow: _limited_pow}
FUNCTIONS = {"comb": _comb, "binom": _comb, "fak": _limited_factorial, "factorial": _limited_factorial,
             "sqrt": math.sqrt, "wurzel": math.sqrt, "ln": math.log, "log": math.log, "exp": math.exp,
             "phi": NormalDist().cdf}


def _evaluate(node):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
        return OPERATORS[type(node.op)](_evaluate(node.left), _evaluate(node.right))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _evaluate(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS:
        return FUNCTIONS[node.func.id](*[_evaluate(a) for a in node.args])
    raise ValueError("Nicht erlaubter Ausdruck")


def parse_number(text: str) -> float:
    """Versteht '1/6', '0,1667', '16,7 %', '1-(5/6)^4', 'comb(49,6)'. Kein eval()."""
    s = text.strip().lower().replace("€", "").replace("^", "**").replace("−", "-")
    percent = s.endswith("%")
    s = s.rstrip("% ")
    if not re.search(r"(comb|binom)\s*\(", s):  # sonst ist das Komma ein Trennzeichen
        s = re.sub(r"(?<=\d),(?=\d)", ".", s)
    try:
        value = float(_evaluate(ast.parse(s, mode="eval").body))
    except (SyntaxError, TypeError, ValueError, ZeroDivisionError, OverflowError) as error:
        raise ValueError("Das kann ich nicht als Zahl lesen.") from error
    return value / 100 if percent else value


def is_correct(exercise: Exercise, value: float) -> bool:
    expected = float(exercise.answer)
    if exercise.tol is not None:
        return abs(value - expected) <= exercise.tol
    if isinstance(exercise.answer, int):
        return value == expected
    if math.isclose(value, expected, rel_tol=0.005, abs_tol=1e-12):
        return True
    # Sauber gerundete Dezimalzahlen zählen auch.
    if abs(expected) >= 0.01:
        return abs(value - expected) <= 0.0005
    return abs(expected) >= 0.001 and abs(value - expected) <= 0.00005
