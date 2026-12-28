"""Prüft jede Aufgabe unabhängig: durch Simulation oder vollständiges Abzählen."""

import itertools
import math
import random
import re
import unittest
from fractions import Fraction
from statistics import NormalDist

from coachlib import practice, stochastics as S

SLOW_TRIALS = {"bedingt2": 20_000, "bedingt3": 20_000, "vierfelder3": 40_000, "quant3": 40_000,
               "binomial3": 20_000, "kennzahlen3": 20_000, "kennzahlen1": 10_000,
               "hypothesen2": 20_000, "hypothesen3": 20_000}


class Exercises(unittest.TestCase):
    def test_all_generate_and_accept_their_own_answer(self):
        for topic in S.TOPICS:
            for level in (1, 2, 3):
                for seed in range(60):
                    with self.subTest(topic=topic, level=level, seed=seed):
                        ex = S.make(topic, level, seed)
                        value = float(ex.answer)
                        self.assertTrue(S.is_correct(ex, value))
                        self.assertFalse(S.is_correct(ex, value * 1.1 + 0.01 if ex.tol is None else value + 2 * ex.tol))
                        self.assertEqual(S.make(topic, level, seed).text, ex.text)  # reproduzierbar
                        shown = S.fmt(ex.answer).split(" ≈ ")[0]
                        if ex.tol is None and ("/" in shown or value == int(value) or abs(value) >= 0.01):
                            self.assertTrue(S.is_correct(ex, S.parse_number(shown)), shown)

    def test_answers_match_simulation(self):
        for topic in S.TOPICS:
            for level in (1, 2, 3):
                for seed in (1, 2, 3):
                    ex = S.make(topic, level, seed)
                    if not ex.trial:
                        continue
                    with self.subTest(topic=topic, level=level, seed=seed, text=ex.text):
                        n = SLOW_TRIALS.get(f"{topic}{level}", 60_000)
                        rng = random.Random(1000 + seed)
                        sample = [float(ex.trial(rng)) for _ in range(n)]
                        mean = sum(sample) / n
                        std = (sum((x - mean) ** 2 for x in sample) / n) ** 0.5
                        self.assertLess(abs(mean - float(ex.answer)), max(5 * std / n**0.5, 1e-9))

    def test_counting_by_brute_force(self):
        for seed in range(25):
            ex = S.make("kombinatorik", 1, seed)
            n, k = map(int, re.findall(r"\d+", ex.text))
            self.assertEqual(ex.answer, sum(1 for _ in itertools.combinations(range(n), k)))
            ex = S.make("kombinatorik", 2, seed)
            word = re.search(r"von (\w+) bilden", ex.text).group(1)
            if len(word) <= 9:
                self.assertEqual(ex.answer, len(set(itertools.permutations(word))))
            ex = S.make("kombinatorik", 3, seed)
            girls, boys, size = map(int, re.findall(r"\d+", ex.text)[:3])
            people = "M" * girls + "J" * boys
            self.assertEqual(ex.answer, sum(c.count("M") >= 2 for c in itertools.combinations(people, size)))

    def test_minimum_tries_and_critical_values(self):
        for seed in range(25):
            ex = S.make("gegen", 3, seed)
            q = float(re.search(r"≥ (\d+) %", ex.text).group(1)) / 100
            p = 1 / 6 if "Sechs" in ex.text else 0.1 if "0,1" in ex.text else 0.05
            self.assertGreaterEqual(1 - (1 - p) ** ex.answer, q)
            self.assertLess(1 - (1 - p) ** (ex.answer - 1), q)

            ex = S.make("hypothesen", 1, seed)
            p0 = float(re.search(r"p [≤≥] ([\d.]+)", ex.text).group(1))
            n = int(re.search(r"n = (\d+)", ex.text).group(1))
            prob = lambda lo, hi: sum(math.comb(n, i) * p0**i * (1 - p0) ** (n - i) for i in range(lo, hi + 1))
            if "Rechtsseitig" in ex.text:
                self.assertLessEqual(prob(ex.answer, n), 0.05)
                self.assertGreater(prob(ex.answer - 1, n), 0.05)
            else:
                self.assertLessEqual(prob(0, ex.answer), 0.05)
                self.assertGreater(prob(0, ex.answer + 1), 0.05)

    def test_formulas_without_trial(self):
        for seed in range(25):
            ex = S.make("kennzahlen", 2, seed)
            n, p = re.search(r"B\((\d+); ([\d./]+)\)", ex.text).groups()
            p = float(Fraction(p))
            self.assertAlmostEqual(ex.answer, (int(n) * p * (1 - p)) ** 0.5)
            ex = S.make("normal", 3, seed)
            mu, sigma, q = map(float, re.search(r"μ = (\d+), σ = (\d+).*= ([\d.]+)\?", ex.text).groups())
            self.assertAlmostEqual(NormalDist(mu, sigma).cdf(ex.answer), q, places=6)


class Parsing(unittest.TestCase):
    def test_formats(self):
        for text, value in [("1/6", 1 / 6), ("0,1667", 0.1667), ("16,7 %", 0.167), ("1-(5/6)^4", 1 - (5 / 6) ** 4),
                            ("comb(49,6)", 13983816), ("fak(5)", 120), ("wurzel(16)", 4), ("-0,5 €", -0.5)]:
            self.assertAlmostEqual(S.parse_number(text), value, places=6, msg=text)

    def test_no_code_execution(self):
        for text in ["__import__('os')", "open('x')", "a", "9**9**9", "fak(10**9)", "(1).real", "1/0", ""]:
            with self.assertRaises(ValueError, msg=text):
                S.parse_number(text)

    def test_leak_detection(self):
        ex = S.make("laplace", 2, 1)
        answer = float(ex.answer)
        self.assertTrue(practice.leaks(f"Also ist es {ex.answer}.", ex))
        self.assertTrue(practice.leaks(f"Etwa {answer:.4f}".replace(".", ","), ex))
        self.assertFalse(practice.leaks("Überlege, welche 2 Würfel zusammenpassen.", ex))


if __name__ == "__main__":
    unittest.main()
