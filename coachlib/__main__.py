"""Befehle des Coaches. Übersicht: ./coach --help"""

import argparse
import base64
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config, gcal, keychain, llm, macapp, planner, practice, stochastics, tutor, untis, web
from .actions import AREAS, auto_sync, day_blocks, label, make_plan
from .python_tasks import TASKS
from .store import Store



def parse_date(text: str, today: date | None = None) -> date:
    """'morgen', 'fr', 'freitag', '15.1.', '15.01.2027', '+3', '2027-01-15'."""
    today, t = today or config.today(), text.strip().lower()
    words = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2}
    if t in words:
        return today + timedelta(days=words[t])
    for number, name in enumerate(config.WEEKDAYS):
        if len(t) >= 2 and name.startswith(t):
            return today + timedelta(days=(number - today.weekday()) % 7 or 7)
    if re.fullmatch(r"\+\d+", t):
        return today + timedelta(days=int(t))
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.?(\d{4})?", t)
    if match:
        day, month, year = match.groups()
        result = date(int(year or today.year), int(month), int(day))
        if not year and result < today:
            result = result.replace(year=today.year + 1)
        return result
    return date.fromisoformat(t)


# --- Anzeigen ----------------------------------------------------------------
def day_text(cfg, store, day: date) -> str:
    school_day, _, lessons = planner.school_info(cfg, store, day)
    lines = [f"{label(day)} · Mathe-Abi in {(date.fromisoformat(cfg['abi_mathe']) - day).days} Tagen"]

    if lessons:
        lines.append("\nStundenplan:")
        for x in lessons:
            extra = "" if x["status"] == "normal" else f"  [{x['status'].upper()}]"
            info = f"  ({x['info']})" if x["info"] else ""
            lines.append(f"  {x['start']}-{x['end']}  {x['subject']} {x['room']}{extra}{info}")
    else:
        lines.append("\n" + ("Schultag (Stundenplan noch nicht von Untis geladen)." if school_day
                             else "Kein Unterricht."))

    blocks, current = day_blocks(cfg, store, day)
    if blocks:
        lines.append("\nLernblöcke:")
    for b in blocks:
        lines.append(f"  {'✓' if b['done'] else ' '} {b['start']:%H:%M}-{b['end']:%H:%M}  {b['title']}"
                     + (f"  · {b['detail']}" if b["detail"] else ""))
    if current is not None:
        b = blocks[current]
        lines.append(f"\n→ Als Nächstes ({b['start']:%H:%M}): {b['title']}"
                     + (f"  ({b['detail']})" if b["detail"] else ""))

    tasks = store.open_tasks()
    if tasks:
        lines.append("\nOffen:")
        for t in tasks[:8]:
            late = " ÜBERFÄLLIG" if t["due"] < config.today() else ""
            lines.append(f"  #{t['id']} {t['kind'].capitalize()} {t['subject']}: {t['title']} "
                         f"({label(t['due'])}){late}")
    return "\n".join(lines)


def cmd_heute(cfg, store, args):
    auto_sync(cfg, store)
    if not store.get("plan", {}).get(config.today().isoformat()):
        print(make_plan(cfg, store)[1])
    print(day_text(cfg, store, config.today()))
    if not store.get("placement_done"):
        print("\nStart: mach zuerst den Einstufungstest mit ./coach test")


def cmd_plan(cfg, store, args):
    auto_sync(cfg, store)
    plans, message = make_plan(cfg, store, args.tage, not args.ohne_kalender)
    for plan in plans:
        kind = f"Schule bis {plan.school_end:%H:%M}" if plan.school_day else "frei"
        print(f"\n{label(plan.day)} ({kind})")
        for b in plan.blocks:
            print(f"  {b.start:%H:%M}-{b.end:%H:%M}  {b.title}")
        if not plan.blocks:
            print("  nichts (mehr) eingeplant")
        if plan.unplaced:
            print("  passte nicht: " + ", ".join(w.title for w in plan.unplaced))
    print("\n" + message)


def cmd_morgen(cfg, store, args):
    auto_sync(cfg, store)
    day = config.today() + timedelta(days=1)
    school_day, _, lessons = planner.school_info(cfg, store, day)
    if not school_day:
        print(f"{label(day)}: kein Unterricht, nichts vorzubereiten.")
        return
    held = [x for x in lessons if x["status"] != "entfällt"]
    subjects = list(dict.fromkeys(x["subject"] for x in held))
    print(f"{label(day)}: " + (", ".join(subjects) or "Fächer unbekannt (Untis noch nicht verbunden)"))
    for x in lessons:
        if x["status"] != "normal":
            print(f"  Änderung: {x['start']} {x['subject']} {x['status']} {x['info']}")
    for t in store.open_tasks():
        if t["due"] == day:
            print(f"  Fällig: #{t['id']} {t['kind']} {t['subject']}: {t['title']}")
    with_notes = [s for s in subjects if store.notes(s)]
    for subject in with_notes[:3]:
        print(f"\n=== {subject} ===")
        try:
            tutor.prepare(cfg, subject, store.notes(subject))
        except llm.LLMError as error:
            print(error)
    missing = [s for s in subjects if s not in with_notes]
    if missing:
        print(f"\nKeine Notizen zu: {', '.join(missing)}. "
              'Nach der Stunde: ./coach notiz "Fach" "was dran war"')
    if sys.stdin.isatty() and input("\nVorbereitung erledigt? [j/N] ").strip().lower() == "j":
        store.add_practice("vorbereitung", cfg["minuten_vorbereitung"])


def cmd_hausaufgabe(cfg, store, args):
    number = store.add_task("hausaufgabe", args.fach, " ".join(args.text), parse_date(args.bis))
    print(f"Gespeichert als #{number}. Neu planen: ./coach plan")


def cmd_klausur(cfg, store, args):
    day = parse_date(args.datum)
    number = store.add_task("klausur", args.fach, " ".join(args.thema) or "Klausur", day)
    print(f"Gespeichert als #{number} am {label(day)}. Neu planen: ./coach plan")


def cmd_erledigt(cfg, store, args):
    print("Abgehakt." if store.finish_task(args.nummer) else "Diese Nummer gibt es nicht.")


def cmd_fertig(cfg, store, args):
    store.add_practice(args.art, args.minuten)
    print(f"{args.minuten} min {args.art} eingetragen.")


def photo_base64(path: str) -> str:
    """iPhone-Fotos (auch HEIC) mit macOS-Bordmitteln zu kleinem JPEG machen."""
    with tempfile.TemporaryDirectory() as folder:
        target = os.path.join(folder, "foto.jpg")
        subprocess.run(["sips", "-s", "format", "jpeg", "-Z", "1600", path, "--out", target],
                       check=True, capture_output=True)
        return base64.b64encode(Path(target).read_bytes()).decode()


def cmd_notiz(cfg, store, args):
    text = " ".join(args.text)
    if args.foto:
        print("Lese das Foto ...")
        summary = llm.ask(cfg, tutor.system(cfg), "Schreibe die wichtigsten Inhalte dieses Heft- oder "
                          "Tafelfotos als knappe Stichpunkte ab. Erfinde nichts dazu.",
                          images=[photo_base64(args.foto)])
        text = (text + "\n" + summary).strip()
    if not text:
        print("Gib einen Text oder --foto an.")
        return
    store.add_note(args.fach, text)
    print(f"Notiz zu {args.fach} gespeichert.")


def cmd_test(cfg, store, args):
    practice.placement(cfg, store)


def cmd_ueben(cfg, store, args):
    if args.thema and args.thema not in stochastics.TOPICS:
        print("Themen: " + ", ".join(stochastics.TOPICS))
        return
    practice.session(cfg, store, args.thema, args.n)


def cmd_sim(cfg, store, args):
    practice.check_sim(store) if args.aktion == "check" else practice.new_sim(store)


def cmd_python(cfg, store, args):
    if args.aktion == "check":
        practice.check_task(cfg, store, args.id)
    elif args.aktion == "review":
        practice.review(cfg, store, args.id)
    elif args.aktion == "liste":
        solved = store.get("solved", [])
        for task in sorted(TASKS.values(), key=lambda t: t.level):
            print(f"  {'✓' if task.id in solved else ' '} {task.id:12} Stufe {task.level}  {task.title}")
    else:  # "neu" oder eine Aufgaben-ID
        practice.open_task(store, args.id or (args.aktion if args.aktion in TASKS else None))


def cmd_stand(cfg, store, args):
    print(f"Mathe-Abi in {(date.fromisoformat(cfg['abi_mathe']) - config.today()).days} Tagen\n")
    practice.show_skills(store)
    print(f"\nPython-Aufgaben gelöst: {len(store.get('solved', []))}/{len(TASKS)}")
    print("\nÜbungszeit der letzten 7 Tage:")
    for offset in range(6, -1, -1):
        day = config.today() - timedelta(days=offset)
        spent = store.practiced(day)
        print(f"  {label(day)}  {sum(spent.values()):4} min  "
              + ", ".join(f"{k} {v}" for k, v in spent.items()))


def chat_actions(cfg, store):
    def hausaufgabe(fach, text, bis):
        return f"gespeichert als #{store.add_task('hausaufgabe', fach, text, parse_date(bis))}"

    def klausur(fach, datum, thema):
        return f"gespeichert als #{store.add_task('klausur', fach, thema, parse_date(datum))}"

    def notiz(fach, text):
        store.add_note(fach, text)
        return "gespeichert"

    def overview(tag="heute"):
        return day_text(cfg, store, parse_date(tag))

    def replan():
        return make_plan(cfg, store)[1]

    return {"uebersicht": overview, "hausaufgabe_eintragen": hausaufgabe,
            "klausur_eintragen": klausur, "notiz_speichern": notiz, "neu_planen": replan}


def cmd_chat(cfg, store, args):
    if cfg["ki"] == "claude":
        if not shutil.which("claude"):
            print("Claude Code ist nicht installiert.")
            return
        os.chdir(config.ROOT)  # dort liegt CLAUDE.md mit den Coach-Regeln
        os.execvp("claude", ["claude", "Sei mein Coach. Was steht heute an?"])
    weak = [stochastics.TOPICS[t] for t in stochastics.TOPICS
            if (store.skill(t) or {}).get("mastery", 1) < 0.5]
    context = day_text(cfg, store, config.today()) + "\nSchwache Themen: " + (", ".join(weak) or "noch unbekannt")
    try:
        tutor.chat(cfg, context, chat_actions(cfg, store))
    except llm.LLMError as error:
        print(error)


# --- Einrichtung -------------------------------------------------------------
def setup_untis(cfg, store):
    print("WebUntis im Browser: Profil → Freigaben → Untis Mobile → Anzeigen.")
    qr = getpass.getpass("untis://-Adresse aus dem QR-Code (unsichtbar; oder nur Enter): ").strip()
    if qr:
        data = untis.parse_qr(qr)
    else:
        data = {"server": input("URL / Server (z.B. xyz.webuntis.com): "),
                "school": input("Schule (genau wie angezeigt): ").strip(),
                "user": input("Benutzer: ").strip(),
                "secret": getpass.getpass("Schlüssel (Eingabe bleibt unsichtbar): ").strip()}
    server = untis.clean_server(data["server"])
    client = untis.Untis(server, data["school"], data["user"], data["secret"])
    client.login()  # erst speichern, wenn die Anmeldung wirklich klappt
    client.logout()
    keychain.set_secret("untis-secret", data["secret"])
    cfg.update(untis_server=server, untis_schule=data["school"], untis_benutzer=data["user"])
    cfg.save()
    print("Anmeldung klappt. Lade Stundenplan ...")
    auto_sync(cfg, store, force=True)


def setup_google(cfg, store, client_file=None):
    if not client_file:
        found = sorted(Path.home().joinpath("Downloads").glob("client_secret*.json"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        client_file = str(found[0]) if found else input("Pfad zur heruntergeladenen JSON-Datei: ").strip()
    print(f"Benutze {client_file}")
    gcal.login(cfg, client_file)
    gcal.Calendar(cfg).coach_calendar()
    print(f"Verbunden. Der Kalender '{cfg['kalender_name']}' ist angelegt.\n"
          "Die JSON-Datei brauchst du nicht mehr. Jetzt: ./coach plan")


def setup_check(cfg, store):
    def check(name, function):
        try:
            print(f"  ✓ {name}: {function()}")
        except Exception as error:
            print(f"  ✗ {name}: {error}")

    def ollama():
        with urllib.request.urlopen(cfg["ollama_url"] + "/api/tags", timeout=5) as response:
            names = [m["name"] for m in json.load(response)["models"]]
        if cfg["modell"] not in names:
            raise RuntimeError(f"Modell fehlt: ollama pull {cfg['modell']}")
        return cfg["modell"]

    def untis_check():
        client = untis.Untis.from_config(cfg)
        client.login()
        client.logout()
        return "Anmeldung klappt"

    def google():
        calendar = gcal.Calendar(cfg)
        calendar.coach_calendar()
        return "Kalender erreichbar"

    check("Ollama", ollama)
    check("Untis", untis_check)
    check("Google Kalender", google)
    print(f"  {'✓' if macapp.APP.exists() else '–'} Mac-App, startet beim Anmelden: "
          f"{'ja' if macapp.AGENT.exists() else 'nein (./coach setup automatik)'}")
    print(f"  {'✓' if shutil.which('claude') else '–'} Claude Code (optional, KI eingestellt: {cfg['ki']})")


def setup_automation(cfg, store, off=False):
    """Die App beim Anmelden starten; sie plant selbst und öffnet sich nach der Schule."""
    if off:
        macapp.uninstall()
        print("Automatik ist aus. Die App kannst du weiter mit ./coach app öffnen.")
        return
    macapp.install()
    print(f"Fertig. Die App liegt in {macapp.APP} und startet ab jetzt beim Anmelden.\n"
          "Sie plant um 06:30, 13:00 und 21:30 neu und öffnet sich, wenn du aus der Schule kommst\n"
          f"(an freien Tagen um {cfg['start_frei']}).\n"
          "Fragt macOS, ob 'Coach' auf den Ordner 'Dokumente' zugreifen darf: Erlauben.")


def cmd_app(cfg, store, args):
    macapp.launch()


def cmd_web(cfg, store, args):
    web.serve(app_mode=args.app, open_browser=not args.ohne_browser)


def cmd_setup(cfg, store, args):
    try:
        if args.was == "untis":
            setup_untis(cfg, store)
        elif args.was == "google":
            setup_google(cfg, store, args.wert)
        elif args.was == "automatik":
            setup_automation(cfg, store, args.wert == "aus")
        else:
            setup_check(cfg, store)
    except (untis.UntisError, gcal.CalendarError, macapp.AppError, OSError,
            subprocess.CalledProcessError) as error:
        print(f"Das hat nicht geklappt: {error}")
        sys.exit(1)


def cmd_einstellung(cfg, store, args):
    if not args.name:
        for key in config.DEFAULTS:
            print(f"  {key} = {cfg[key]}")
        return
    if args.name not in config.DEFAULTS or args.wert is None:
        print("Aufruf: ./coach einstellung NAME WERT  (Namen: ./coach einstellung)")
        return
    default, value = config.DEFAULTS[args.name], args.wert
    if isinstance(default, int):
        value = int(value)
    elif isinstance(default, list):
        value = json.loads(value)
    if args.name == "ki" and value not in ("ollama", "claude"):
        raise ValueError("ki muss 'ollama' oder 'claude' sein")
    if args.name == "app_automatisch" and value not in ("ja", "nein"):
        raise ValueError("app_automatisch muss 'ja' oder 'nein' sein")
    if args.name == "leichter_tag" and value not in [*config.WEEKDAYS, ""]:
        raise ValueError("Wochentag ausschreiben, z.B. sonntag")
    if args.name in ("feierabend", "start_frei", "schulende_ohne_untis"):
        config.at(config.today(), value)  # prüft das Format HH:MM
    if args.name == "abi_mathe":
        date.fromisoformat(value)
    cfg[args.name] = value
    cfg.save()
    print(f"{args.name} = {value}")


def build_parser():
    parser = argparse.ArgumentParser(prog="./coach", description="Dein Lern-Coach.")
    sub = parser.add_subparsers(dest="command")

    def add(name, function, help_):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(function=function)
        return p

    add("heute", cmd_heute, "Tagesübersicht (Standard)")
    add("app", cmd_app, "die Mac-App öffnen")
    p = add("web", cmd_web, "Oberfläche im Browser")
    p.add_argument("--ohne-browser", action="store_true")
    p.add_argument("--app", action="store_true", help=argparse.SUPPRESS)
    p = add("plan", cmd_plan, "Lernblöcke neu planen und in den Kalender schreiben")
    p.add_argument("--tage", type=int, default=7)
    p.add_argument("--ohne-kalender", action="store_true")
    add("morgen", cmd_morgen, "auf den nächsten Tag vorbereiten")
    add("test", cmd_test, "Einstufungstest Stochastik")
    p = add("ueben", cmd_ueben, "Stochastik trainieren")
    p.add_argument("thema", nargs="?")
    p.add_argument("-n", type=int, default=6, help="Anzahl Aufgaben")
    p = add("sim", cmd_sim, "letzte Aufgabe in Python simulieren")
    p.add_argument("aktion", nargs="?", choices=["check"])
    p = add("python", cmd_python, "Programmieraufgaben: [neu|check|review|liste] [id]")
    p.add_argument("aktion", nargs="?", default="neu")
    p.add_argument("id", nargs="?")
    add("chat", cmd_chat, "mit dem Coach reden")
    p = add("hausaufgabe", cmd_hausaufgabe, "Hausaufgabe eintragen")
    p.add_argument("fach")
    p.add_argument("text", nargs="+")
    p.add_argument("--bis", required=True)
    p = add("klausur", cmd_klausur, "Klausur eintragen")
    p.add_argument("fach")
    p.add_argument("datum")
    p.add_argument("thema", nargs="*")
    p = add("notiz", cmd_notiz, "festhalten, was im Unterricht dran war")
    p.add_argument("fach")
    p.add_argument("text", nargs="*")
    p.add_argument("--foto")
    p = add("erledigt", cmd_erledigt, "Aufgabe abhaken (Nummer)")
    p.add_argument("nummer", type=int)
    p = add("fertig", cmd_fertig, "Lernzeit von Hand eintragen")
    p.add_argument("art", choices=AREAS)
    p.add_argument("minuten", type=int, nargs="?", default=30)
    add("stand", cmd_stand, "Fortschritt")
    p = add("setup", cmd_setup, "einrichten: untis | google | automatik [aus] | pruefen")
    p.add_argument("was", choices=["untis", "google", "automatik", "pruefen"])
    p.add_argument("wert", nargs="?")
    p = add("einstellung", cmd_einstellung, "Einstellungen ansehen oder ändern")
    p.add_argument("name", nargs="?")
    p.add_argument("wert", nargs="?")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    function = getattr(args, "function", cmd_heute)
    try:
        function(config.load(), Store(), args)
    except (KeyboardInterrupt, EOFError):
        print()
    except (ValueError, llm.LLMError, macapp.AppError) as error:
        print(f"Fehler: {error}")
        sys.exit(1)


if __name__ == "__main__":
    main()
