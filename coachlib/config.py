"""Pfade und Einstellungen. Alles Persönliche liegt in data/, Geheimnisse im Schlüsselbund."""

import copy
import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("COACH_DATA", ROOT / "data"))
EXERCISES = Path(os.environ.get("COACH_UEBUNGEN", ROOT / "uebungen"))
TZ = ZoneInfo("Europe/Berlin")

WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]

DEFAULTS = {
    "heimweg_min": 30,
    "pause_nach_schule_min": 30,
    "schulende_ohne_untis": "15:30",
    "start_frei": "10:00",
    "feierabend": "21:00",
    "essenspausen": [["13:00", "14:00"], ["18:30", "19:00"]],
    "leichter_tag": "sonntag",
    "minuten_stochastik": 60,
    "minuten_python": 45,
    "minuten_vorbereitung": 20,
    "abi_mathe": "2027-05-05",
    # Berliner Ferien und schulfreie Tage 2026/27. Untis hat Vorrang, sobald verbunden.
    "ferien": [
        ["2026-12-23", "2027-01-02"],
        ["2027-02-01", "2027-02-06"],
        ["2027-03-08", "2027-03-08"],
        ["2027-03-22", "2027-04-02"],
        ["2027-05-06", "2027-05-07"],
        ["2027-05-17", "2027-05-19"],
        ["2027-07-01", "2027-08-14"],
    ],
    "ki": "ollama",  # "ollama" (lokal, kostenlos) oder "claude" (Claude Code CLI)
    "modell": "gemma4:12b",
    "ollama_url": "http://127.0.0.1:11434",
    "ziel_min": 120,  # Mindestziel pro Tag, für die Anzeige
    "app_automatisch": "ja",  # App nach der Schule nach vorn holen
    "editor": "",  # leer = VS Code oder Cursor, falls installiert
    "profil": "Die Person: in der gymnasialen Oberstufe und will Software entwickeln.",
    "kalender_name": "Coach",
    "kalender_id": "",
    "untis_server": "",
    "untis_schule": "",
    "untis_benutzer": "",
    "google_client_id": "",
}


class Config(dict):
    path: Path

    def save(self) -> None:
        """Speichert nur, was vom Standard abweicht."""
        changed = {k: v for k, v in self.items() if DEFAULTS.get(k) != v}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(changed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load() -> Config:
    cfg = Config(copy.deepcopy(DEFAULTS))
    cfg.path = DATA / "einstellungen.json"
    if cfg.path.exists():
        cfg.update(json.loads(cfg.path.read_text(encoding="utf-8")))
    return cfg


def now() -> datetime:
    """Aktuelle Berliner Zeit. COACH_NOW=2027-01-05T08:00 überschreibt sie zum Testen."""
    fake = os.environ.get("COACH_NOW")
    if fake:
        return datetime.fromisoformat(fake).replace(tzinfo=TZ)
    return datetime.now(TZ)


def today() -> date:
    return now().date()


def at(day: date, hhmm: str) -> datetime:
    hours, minutes = hhmm.split(":")
    return datetime(day.year, day.month, day.day, int(hours), int(minutes), tzinfo=TZ)
