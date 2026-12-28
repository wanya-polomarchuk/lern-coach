"""Abläufe, die Terminal und App gemeinsam benutzen: synchronisieren, planen, Tagesblöcke."""

from datetime import date, datetime, timedelta

from . import config, gcal, planner, untis

DAY_NAMES = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
AREAS = ["stochastik", "python", "vorbereitung", "hausaufgabe", "klausur", "abi"]


def label(day: date) -> str:
    return f"{DAY_NAMES[day.weekday()]} {day:%d.%m.}"


def auto_sync(cfg, store, force=False):
    if not cfg["untis_server"]:
        return
    last = store.get("last_sync")
    if not force and last and config.now() - datetime.fromisoformat(last) < timedelta(hours=3):
        return
    try:
        for line in untis.sync(cfg, store):
            if force or "nicht" in line:
                print("Untis -", line)
    except untis.UntisError as error:
        print(f"Untis: {error}")


def make_plan(cfg, store, days=7, use_calendar=True):
    """Plant, merkt sich den Plan und gleicht ihn mit dem Kalender ab."""
    now = config.now()
    calendar, busy = None, []
    saved = store.get("plan", {})
    running = planner.already_planned(saved.get(now.date().isoformat(), []), now)
    if use_calendar:
        candidate = gcal.Calendar(cfg)
        if candidate.configured():
            try:
                start = config.at(now.date(), "00:00")
                busy = candidate.busy(start, start + timedelta(days=days))
                calendar = candidate
            except gcal.CalendarError as error:
                print(f"Kalender: {error}")
    plans = planner.plan_days(cfg, store, days, busy, now, running)
    blocks = [b for p in plans for b in p.blocks]

    for plan in plans:
        key = plan.day.isoformat()
        earlier = [b for b in saved.get(key, []) if datetime.fromisoformat(b[0]) <= now]
        saved[key] = earlier + [[b.start.isoformat(), b.end.isoformat(), b.kind, b.title, b.detail]
                                for b in plan.blocks]
    cutoff = (now.date() - timedelta(days=14)).isoformat()
    store.set("plan", {k: v for k, v in saved.items() if k >= cutoff})

    if calendar:
        try:
            end = config.at(now.date() + timedelta(days=days), "00:00")
            added, removed = calendar.sync(blocks, now, end)
            message = f"Kalender '{cfg['kalender_name']}': {added} neu, {removed} entfernt."
        except gcal.CalendarError as error:
            message = f"Kalender nicht aktualisiert: {error}"
    else:
        gcal.write_ics(blocks, config.DATA / "plan.ics")
        message = f"Ohne Google Kalender. Plan als Datei: {config.DATA / 'plan.ics'}"
    return plans, message


def day_blocks(cfg, store, day: date) -> tuple[list[dict], int | None]:
    """Die Lernblöcke eines Tages mit Haken, und der Index des nächsten offenen Blocks."""
    saved = store.get("plan", {}).get(day.isoformat())
    if saved is None:
        plan = planner.plan_day(cfg, store, day)
        saved = [[b.start.isoformat(), b.end.isoformat(), b.kind, b.title, b.detail] for b in plan.blocks]
    practiced, now = store.practiced(day), config.now()
    blocks, current = [], None
    for start, end, kind, title, detail in saved:
        start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
        minutes = (end - start).total_seconds() / 60
        done = practiced.get(kind, 0) >= minutes * 0.6
        if done:
            practiced[kind] -= minutes
        elif current is None and end > now and day == now.date():
            current = len(blocks)
        blocks.append({"start": start, "end": end, "kind": kind, "title": title,
                       "detail": detail, "done": done})
    return blocks, current
