"""LeetCode: eine feste Reihenfolge von Aufgaben und wann du sie wiederholen solltest.

Der Coach liest nichts von LeetCode. Du sagst ihm in der App, wie es lief.
"""

from datetime import date, timedelta

from . import config

# (Kurzname in der Adresse, Titel, Stufe, Thema) - vom Einfachen zum Schwereren,
# dazwischen immer wieder Zufall und Wahrscheinlichkeit für Quant.
PROBLEMS = [
    ("two-sum", "Two Sum", "leicht", "Hashmap"),
    ("contains-duplicate", "Contains Duplicate", "leicht", "Hashmap"),
    ("valid-anagram", "Valid Anagram", "leicht", "Zählen"),
    ("best-time-to-buy-and-sell-stock", "Best Time to Buy and Sell Stock", "leicht", "Arrays"),
    ("binary-search", "Binary Search", "leicht", "Binäre Suche"),
    ("majority-element", "Majority Element", "leicht", "Zählen"),
    ("valid-parentheses", "Valid Parentheses", "leicht", "Stack"),
    ("move-zeroes", "Move Zeroes", "leicht", "Zwei Zeiger"),
    ("climbing-stairs", "Climbing Stairs", "leicht", "Dynamische Programmierung"),
    ("search-insert-position", "Search Insert Position", "leicht", "Binäre Suche"),
    ("pascals-triangle", "Pascal's Triangle", "leicht", "Kombinatorik"),
    ("missing-number", "Missing Number", "leicht", "Mathe"),
    ("sqrtx", "Sqrt(x)", "leicht", "Numerik"),
    ("maximum-subarray", "Maximum Subarray", "mittel", "Dynamische Programmierung"),
    ("group-anagrams", "Group Anagrams", "mittel", "Hashmap"),
    ("shuffle-an-array", "Shuffle an Array", "mittel", "Zufall"),
    ("product-of-array-except-self", "Product of Array Except Self", "mittel", "Arrays"),
    ("unique-paths", "Unique Paths", "mittel", "Kombinatorik"),
    ("top-k-frequent-elements", "Top K Frequent Elements", "mittel", "Heap"),
    ("powx-n", "Pow(x, n)", "mittel", "Numerik"),
    ("implement-rand10-using-rand7", "Implement Rand10() Using Rand7()", "mittel", "Wahrscheinlichkeit"),
    ("longest-substring-without-repeating-characters",
     "Longest Substring Without Repeating Characters", "mittel", "Sliding Window"),
    ("house-robber", "House Robber", "mittel", "Dynamische Programmierung"),
    ("random-pick-with-weight", "Random Pick with Weight", "mittel", "Zufall"),
    ("3sum", "3Sum", "mittel", "Zwei Zeiger"),
    ("coin-change", "Coin Change", "mittel", "Dynamische Programmierung"),
    ("linked-list-random-node", "Linked List Random Node", "mittel", "Zufall"),
    ("merge-intervals", "Merge Intervals", "mittel", "Sortieren"),
    ("knight-probability-in-chessboard", "Knight Probability in Chessboard", "mittel",
     "Wahrscheinlichkeit"),
    ("kth-largest-element-in-an-array", "Kth Largest Element in an Array", "mittel", "Heap"),
    ("number-of-islands", "Number of Islands", "mittel", "Graphen"),
    ("new-21-game", "New 21 Game", "mittel", "Wahrscheinlichkeit"),
    ("course-schedule", "Course Schedule", "mittel", "Graphen"),
    ("soup-servings", "Soup Servings", "mittel", "Wahrscheinlichkeit"),
    ("find-median-from-data-stream", "Find Median from Data Stream", "schwer", "Statistik"),
]

SLUGS = {p[0]: p for p in PROBLEMS}
RATINGS = ("allein", "hilfe", "nicht")


def url(slug: str) -> str:
    return f"https://leetcode.com/problems/{slug}/"


def next_problem(store):
    """(Aufgabe, Wiederholung?) - fällige Wiederholungen vor neuen Aufgaben."""
    progress, today = store.get("leetcode", {}), config.today().isoformat()
    due = sorted((e["due"], slug) for slug, e in progress.items()
                 if slug in SLUGS and e.get("due") and e["due"] <= today)
    if due:
        return SLUGS[due[0][1]], True
    return next((p for p in PROBLEMS if p[0] not in progress), None), False


def rate(store, slug: str, rating: str) -> date | None:
    """Merkt sich, wie es lief. Gibt den Wiederholungstermin zurück (None = sitzt)."""
    if slug not in SLUGS or rating not in RATINGS:
        raise ValueError("Unbekannte Aufgabe oder Bewertung.")
    progress = store.get("leetcode", {})
    entry = progress.get(slug, {"solo": 0})
    if rating == "allein":
        # Einmal allein gelöst: in drei Wochen nochmal. Zweimal: fertig.
        days = None if entry["solo"] else 21
        entry["solo"] += 1
    else:
        entry["solo"] = 0
        days = 4 if rating == "hilfe" else 2
    due = config.today() + timedelta(days=days) if days else None
    entry.update(rating=rating, due=due.isoformat() if due else None)
    progress[slug] = entry
    store.set("leetcode", progress)
    return due


def status(store) -> dict:
    progress = store.get("leetcode", {})
    problem, repeat = next_problem(store)
    result = {"geloest": sum(e["rating"] != "nicht" for e in progress.values()),
              "gesamt": len(PROBLEMS), "naechste": None}
    if problem:
        slug, title, level, topic = problem
        result["naechste"] = {"slug": slug, "titel": title, "stufe": level, "thema": topic,
                              "url": url(slug), "wiederholung": repeat}
    return result
