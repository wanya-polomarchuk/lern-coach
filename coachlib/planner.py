"""Der Planer: feste, nachvollziehbare Regeln statt KI-Schätzung.

Reihenfolge der Wichtigkeit: Hausaufgaben > Klausur > Stochastik > Python > Abi.
Die Vorbereitung auf morgen wird abends reserviert.
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from . import config

BREAK = timedelta(minutes=10)
MINIMUM = 20  # kürzere Blöcke lohnen sich nicht

FREE_DAY_ABI = ["Analysis", "Informatik", "Analytische Geometrie", "Informatik",
                "Analysis", "Wettbewerb oder Projekt", "Analytische Geometrie"]


@dataclass
class Block:
    start: datetime
    end: datetime
    kind: str
    title: str
    detail: str = ""


@dataclass
class Wish:
    kind: str
    title: str
    minutes: int
    detail: str = ""
    earliest: str | None = None  # "HH:MM"
    task_id: int | None = None


@dataclass
class DayPlan:
    day: date
    school_day: bool
    school_end: datetime | None
    blocks: list[Block] = field(default_factory=list)
    unplaced: list[Wish] = field(default_factory=list)
    homework_ids: set = field(default_factory=set)  # hier eingeplante Hausaufgaben


def is_holiday(day: date, ranges) -> bool:
    iso = day.isoformat()
    return any(start <= iso <= end for start, end in ranges)


def school_info(cfg, store, day: date) -> tuple[bool, datetime | None, list[dict]]:
    """(Schultag?, Schulschluss, Stunden des Tages). Untis gilt, wenn der Tag abgedeckt ist."""
    covered = store.get("lessons_range")
    monday = day - timedelta(days=day.weekday())
    week = {(monday + timedelta(days=i)).isoformat() for i in range(7)}
    every = store.get("lessons", [])
    # Eine ganz leere Woche heißt meist: Plan noch nicht veröffentlicht. Dann gelten die Ferientermine.
    if covered and covered[0] <= day.isoformat() <= covered[1] and any(x["date"] in week for x in every):
        lessons = [x for x in every if x["date"] == day.isoformat()]
        held = [x for x in lessons if x["status"] != "entfällt"]
        if not held:
            return False, None, lessons
        return True, config.at(day, max(x["end"] for x in held)), lessons
    holidays = cfg["ferien"] + store.get("untis_holidays", [])
    if day.weekday() >= 5 or is_holiday(day, holidays):
        return False, None, []
    return True, config.at(day, cfg["schulende_ohne_untis"]), []


def wishes(cfg, day: date, school_day: bool, tomorrow_school: bool, tasks: list[dict]) -> list[Wish]:
    """Was an diesem Tag drankommen soll, wichtigstes zuerst."""
    light = config.WEEKDAYS[day.weekday()] == cfg["leichter_tag"]
    result = []

    # Fertig sein soll sie spätestens am Tag vor der Abgabe.
    homework = [t for t in tasks if t["kind"] == "hausaufgabe" and 1 <= (t["due"] - day).days <= 2]
    for task in homework[:3]:
        result.append(Wish("hausaufgabe", f"Hausaufgabe {task['subject']}", 30,
                           f"{task['title']} (bis {task['due']:%d.%m.})", task_id=task.get("id")))

    exams = [t for t in tasks if t["kind"] == "klausur" and 0 < (t["due"] - day).days <= 14]
    for task in exams[:1 if light else 2]:
        left = (task["due"] - day).days
        result.append(Wish("klausur", f"Klausur {task['subject']} in {left} T.",
                           60 if left <= 5 else 45, task["title"]))

    days_to_abi = (date.fromisoformat(cfg["abi_mathe"]) - day).days
    stochastik = Wish("stochastik", "Stochastik-Training", cfg["minuten_stochastik"], "./coach ueben")
    python = Wish("python", "Python & LeetCode", cfg["minuten_python"], "./coach python")

    if light:
        result.append(Wish("stochastik", "Stochastik wiederholen", 30, "./coach ueben"))
    elif school_day:
        if exams and (exams[0]["due"] - day).days <= 5:
            python.minutes = 25  # Klausurwoche: Training bleibt, aber kürzer
        if 0 < days_to_abi <= 60:
            python.minutes = min(python.minutes, 30)
            result += [stochastik, python,
                       Wish("abi", "Abi-Mathe: alte Aufgaben", 40, "Analysis / Geometrie")]
        else:
            result += [stochastik, python]
    else:
        topic = FREE_DAY_ABI[day.weekday()]
        title = topic if topic.startswith("Wettbewerb") else f"Abi: {topic}"
        result += [
            Wish("stochastik", "Stochastik-Training", 50, "./coach ueben"),
            Wish("python", "Python & LeetCode", 50, "./coach python"),
            Wish("stochastik", "Stochastik simulieren", 50, "./coach sim"),
            Wish("python", "LeetCode: zweite Runde", 50, "./coach python"),
            Wish("abi", title, 50),
        ]

    if tomorrow_school:
        # Vorn einsortieren, damit der Abendplatz sicher frei bleibt.
        result.insert(0, Wish("vorbereitung", "Morgen vorbereiten", cfg["minuten_vorbereitung"],
                              "./coach morgen", earliest="19:00"))
    return result


def free_intervals(start: datetime, end: datetime, busy) -> list[tuple[datetime, datetime]]:
    free, cursor = [], start
    for busy_start, busy_end in sorted((b[0], b[1]) for b in busy):
        if busy_end <= cursor or busy_start >= end:
            continue
        if busy_start > cursor:
            free.append((cursor, busy_start))
        cursor = max(cursor, busy_end)
    if cursor < end:
        free.append((cursor, end))
    return free


def round_up(moment: datetime) -> datetime:
    extra = (-moment.minute) % 5
    if extra == 0 and (moment.second or moment.microsecond):
        extra = 5
    return moment.replace(second=0, microsecond=0) + timedelta(minutes=extra)


def place(day: date, wanted: list[Wish], start: datetime, end: datetime, busy):
    """Verteilt die Wünsche der Reihe nach auf freie Zeiten; notfalls gekürzt."""
    taken = [(b[0], b[1]) for b in busy]
    blocks, unplaced = [], []
    for wish in wanted:
        from_ = max(start, config.at(day, wish.earliest)) if wish.earliest else start
        chosen = None
        gaps = free_intervals(from_, end, taken)
        minimum = min(wish.minutes, MINIMUM)
        for length in [wish.minutes] + [m for m in (45, 30, MINIMUM) if minimum <= m < wish.minutes]:
            duration = timedelta(minutes=length)
            chosen = next(((a, a + duration) for a, b in gaps if b - a >= duration), None)
            if chosen:
                break
        if not chosen and wish.earliest:  # Abend voll: dann eben früher
            duration = timedelta(minutes=wish.minutes)
            gaps = free_intervals(start, end, taken)
            chosen = next(((a, a + duration) for a, b in gaps if b - a >= duration), None)
        if not chosen:
            unplaced.append(wish)
            continue
        blocks.append(Block(chosen[0], chosen[1], wish.kind, wish.title, wish.detail))
        taken.append((chosen[0] - BREAK, chosen[1] + BREAK))
    return sorted(blocks, key=lambda b: b.start), unplaced


def plan_day(cfg, store, day: date, calendar_busy=(), now: datetime | None = None,
             running=(), skip_tasks=frozenset()) -> DayPlan:
    """`running` sind gerade laufende Coach-Blöcke: belegt und nicht nochmal einzuplanen."""
    now = now or config.now()
    school_day, school_end, lessons = school_info(cfg, store, day)
    tomorrow_school = school_info(cfg, store, day + timedelta(days=1))[0]
    if school_day:
        start = school_end + timedelta(minutes=cfg["heimweg_min"] + cfg["pause_nach_schule_min"])
    else:
        start = config.at(day, cfg["start_frei"])
    if day == now.date():
        start = max(start, round_up(now + timedelta(minutes=5)))
    end = config.at(day, cfg["feierabend"])

    plan = DayPlan(day, school_day, school_end)
    if day < now.date() or start >= end:
        return plan
    busy = list(calendar_busy)
    busy += [(config.at(day, a), config.at(day, b)) for a, b in cfg["essenspausen"]]
    tasks = [t for t in store.open_tasks() if t["id"] not in skip_tasks]
    wanted = wishes(cfg, day, school_day, tomorrow_school, tasks)
    if day == now.date():  # heute schon Geübtes nicht noch einmal einplanen
        done = store.practiced(day)
        for block_start, block_end, kind in running:
            done[kind] = done.get(kind, 0) + int((block_end - block_start).total_seconds() // 60)
            busy.append((block_start, block_end))
        remaining = []
        for wish in wanted:
            used = min(done.get(wish.kind, 0), wish.minutes)
            if used:
                done[wish.kind] -= used
                wish.minutes -= used
            if wish.minutes >= 10:
                remaining.append(wish)
        wanted = remaining
    plan.blocks, plan.unplaced = place(day, wanted, start, end, busy)
    plan.homework_ids = ({w.task_id for w in wanted if w.task_id}
                         - {w.task_id for w in plan.unplaced})
    return plan


TRACKED = {"stochastik", "python"}  # diese Übungszeit misst der Coach selbst


def already_planned(saved: list, now: datetime) -> list[tuple[datetime, datetime, str]]:
    """Blöcke von heute, die nicht erneut eingeplant werden: laufende und abgelaufene Handarbeit."""
    result = []
    for start, end, kind, *_ in saved:
        start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
        if start <= now and (now < end or kind not in TRACKED):
            result.append((start, end, kind))
    return result


def plan_days(cfg, store, days: int, calendar_busy=(), now: datetime | None = None,
              running=()) -> list[DayPlan]:
    """Plant ab heute; jede Hausaufgabe wird nur einmal eingeplant."""
    now = now or config.now()
    plans, planned = [], set()
    for offset in range(days):
        day = now.date() + timedelta(days=offset)
        plan = plan_day(cfg, store, day, calendar_busy, now, running if offset == 0 else (), planned)
        planned |= plan.homework_ids
        plans.append(plan)
    return plans
