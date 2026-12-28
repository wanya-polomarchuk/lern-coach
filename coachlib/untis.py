"""WebUntis-Zugriff (nur lesend) über den Schlüssel aus dem Untis-Mobile-QR-Code.

Das ist die Schnittstelle der App "Untis Mobile", nicht offiziell dokumentiert.
Protokoll nachvollzogen anhand der MIT-Bibliothek github.com/SchoolUtils/WebUntis.
"""

import base64
import hashlib
import hmac
import json
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

from . import config, keychain


class UntisError(Exception):
    pass


def totp(secret: str, when: float | None = None, digits: int = 6, step: int = 30) -> str:
    """Zeitbasierter Einmalcode nach RFC 6238 (SHA-1)."""
    cleaned = secret.replace(" ", "").upper()
    key = base64.b32decode(cleaned + "=" * (-len(cleaned) % 8))
    counter = int((time.time() if when is None else when) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def parse_qr(text: str) -> dict:
    """Liest eine untis://setschool?... Adresse, wie sie im QR-Code steckt."""
    parts = urllib.parse.urlparse(text.strip())
    query = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
    if parts.scheme != "untis" or not {"url", "school", "user", "key"} <= query.keys():
        raise UntisError("Das ist keine vollständige untis://setschool-Adresse.")
    return {"server": query["url"], "school": query["school"],
            "user": query["user"], "secret": query["key"]}


def clean_server(server: str) -> str:
    """Nur *.webuntis.com zulassen, damit der Schlüssel nirgendwo anders landet."""
    host = re.sub(r"^https?://", "", server.strip().lower()).split("/")[0]
    if not re.fullmatch(r"[a-z0-9-]+\.webuntis\.com", host):
        raise UntisError(f"Unerwarteter Server '{server}' (erwartet: etwas.webuntis.com).")
    return host


def _date(number) -> str:
    s = str(number)
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"


def _time(number) -> str:
    s = str(number).zfill(4)
    return f"{s[:2]}:{s[2:]}"


def _names(items) -> str:
    return ", ".join(i.get("longname") or i.get("longName") or i.get("name", "") for i in items or [])


def normalize_lesson(raw: dict) -> dict:
    code = raw.get("code")
    return {
        "date": _date(raw["date"]),
        "start": _time(raw["startTime"]),
        "end": _time(raw["endTime"]),
        "subject": _names(raw.get("su")) or raw.get("lstext") or "?",
        "room": ", ".join(r.get("name", "") for r in raw.get("ro") or []),
        "status": {"cancelled": "entfällt", "irregular": "Vertretung"}.get(code, "normal"),
        "info": " ".join(x for x in (raw.get("lstext"), raw.get("substText"), raw.get("info")) if x),
    }


class Untis:
    def __init__(self, server: str, school: str, user: str, secret: str):
        self.base = f"https://{clean_server(server)}/WebUntis"
        self.school, self.user, self.secret = school, user, secret
        self.session = None
        self.person_id = None
        self.person_type = 5  # Schüler

    @classmethod
    def from_config(cls, cfg):
        secret = keychain.get_secret("untis-secret")
        if not (cfg["untis_server"] and secret):
            raise UntisError("Untis ist noch nicht eingerichtet: ./coach setup untis")
        return cls(cfg["untis_server"], cfg["untis_schule"], cfg["untis_benutzer"], secret)

    # --- HTTP -------------------------------------------------------------
    def _request(self, path, params=None, body=None):
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"Accept": "application/json", "User-Agent": "lern-coach"}
        if self.session:
            school = "_" + base64.b64encode(self.school.encode()).decode()
            headers["Cookie"] = f"JSESSIONID={self.session}; schoolname={urllib.parse.quote(school, safe='')}"
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        try:
            with urllib.request.urlopen(
                    urllib.request.Request(url, data=data, headers=headers), timeout=20) as response:
                cookies = response.headers.get_all("Set-Cookie") or []
                text = response.read().decode("utf-8", "replace")
        except (urllib.error.URLError, TimeoutError) as error:
            raise UntisError(f"Untis nicht erreichbar ({path}): {error}") from None
        try:
            return json.loads(text), cookies
        except json.JSONDecodeError:
            raise UntisError(f"Untis antwortet nicht mit JSON ({path}).") from None

    def _rpc(self, method, params):
        answer, _ = self._request("/jsonrpc.do", {"school": self.school},
                                  {"id": "coach", "method": method, "params": params, "jsonrpc": "2.0"})
        if "error" in answer:
            raise UntisError(f"{method}: {answer['error'].get('message', answer['error'])}")
        return answer.get("result")

    # --- Anmeldung --------------------------------------------------------
    def login(self):
        now_ms = int(time.time() * 1000)
        answer, cookies = self._request(
            "/jsonrpc_intern.do", {"m": "getUserData2017", "school": self.school, "v": "i2.2"},
            {"id": "coach", "method": "getUserData2017", "jsonrpc": "2.0",
             "params": [{"auth": {"clientTime": now_ms, "user": self.user, "otp": totp(self.secret)}}]})
        if answer.get("error"):
            raise UntisError("Anmeldung fehlgeschlagen: " + answer["error"].get("message", "unbekannt")
                             + " (Stimmen Schlüssel, Benutzer und die Uhrzeit deines Macs?)")
        for cookie in cookies:
            match = re.match(r"JSESSIONID=([^;]+)", cookie)
            if match:
                self.session = match.group(1)
        if not self.session:
            raise UntisError("Anmeldung fehlgeschlagen: keine Sitzung erhalten.")
        self._find_person((answer.get("result") or {}).get("userData") or {})

    def _find_person(self, user_data):
        try:
            answer, _ = self._request("/api/app/config")
            user = answer["data"]["loginServiceConfig"]["user"]
            person = next(p for p in user["persons"] if p["id"] == user["personId"])
            self.person_id, self.person_type = person["id"], person["type"]
        except (UntisError, KeyError, TypeError, StopIteration):
            if not user_data.get("elemId"):
                raise UntisError("Angemeldet, aber deine Person wurde nicht gefunden.") from None
            self.person_id = user_data["elemId"]

    def logout(self):
        try:
            self._rpc("logout", {})
        except UntisError:
            pass

    # --- Daten ------------------------------------------------------------
    def timetable(self, start: date, end: date) -> list[dict]:
        fields = ["id", "name", "longname"]
        options = {
            "element": {"id": self.person_id, "type": self.person_type},
            "startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d"),
            "showLsText": True, "showSubstText": True, "showInfo": True,
            "subjectFields": fields, "roomFields": fields,
        }
        try:
            raw = self._rpc("getTimetable", {"options": options})
        except UntisError:  # z.B. "no allowed date": ein Teil des Zeitraums ist gesperrt
            raw = None
        if not raw:
            return self._weekly_timetable(start, end)
        return sorted((normalize_lesson(r) for r in raw), key=lambda x: (x["date"], x["start"]))

    def _weekly_timetable(self, start, end):
        """Ausweichweg für Schulen, die die klassische Schnittstelle abgeschaltet haben."""
        lessons, day, allowed = [], start - timedelta(days=start.weekday()), 0
        while day <= end:
            answer, _ = self._request("/api/public/timetable/weekly/data", {
                "elementType": self.person_type, "elementId": self.person_id,
                "date": day.isoformat(), "formatId": 1})
            # Manche Schulen geben nur einzelne Wochen frei: gesperrte überspringen, Rest behalten.
            error = (answer.get("data") or {}).get("error") or {}
            if (error.get("data") or {}).get("messageKey") == "ERR_TTVIEW_NOTALLOWED_ONDATE":
                day += timedelta(days=7)
                continue
            try:
                data = answer["data"]["result"]["data"]
                elements = {(e["type"], e["id"]): e for e in data["elements"]}
                for period in data["elementPeriods"].get(str(self.person_id), []):
                    refs = period.get("elements", [])
                    state = period.get("cellState", "")
                    lesson = normalize_lesson({
                        "date": period["date"], "startTime": period["startTime"],
                        "endTime": period["endTime"], "lstext": period.get("lessonText"),
                        "substText": period.get("substText"),
                        "su": [elements.get((3, r["id"]), {}) for r in refs if r["type"] == 3],
                        "ro": [elements.get((4, r["id"]), {}) for r in refs if r["type"] == 4],
                        "code": "cancelled" if state == "CANCEL" else
                                "irregular" if state == "SUBSTITUTION" else None,
                    })
                    if start.isoformat() <= lesson["date"] <= end.isoformat():
                        lessons.append(lesson)
            except (KeyError, TypeError):
                raise UntisError("Stundenplan hat ein unbekanntes Format.") from None
            allowed += 1
            day += timedelta(days=7)
        if not allowed:
            raise UntisError("Die Schule gibt für diesen Zeitraum keinen Stundenplan frei.")
        return sorted(lessons, key=lambda x: (x["date"], x["start"]))

    def _rest(self, path, start, end, **extra):
        answer, _ = self._request(path, {
            "startDate": start.strftime("%Y%m%d"), "endDate": end.strftime("%Y%m%d"), **extra})
        if not isinstance(answer.get("data"), dict):
            raise UntisError(f"Keine Daten von {path}.")
        return answer["data"]

    def exams(self, start: date, end: date) -> list[dict]:
        data = self._rest("/api/exams", start, end, klasseId=-1, withGrades="false")
        return [{
            "id": str(e.get("id") or f"{e.get('examDate')}-{e.get('subject')}"),
            "date": _date(e["examDate"]),
            "subject": e.get("subject") or "?",
            "title": " ".join(x for x in (e.get("examType"), e.get("name"), e.get("text")) if x),
        } for e in data.get("exams", [])]

    def homework(self, start: date, end: date) -> list[dict]:
        data = self._rest("/api/homeworks/lessons", start, end)
        subjects = {x["id"]: x.get("subject", "?") for x in data.get("lessons", [])}
        return [{
            "id": str(h["id"]),
            "due": _date(h["dueDate"]),
            "subject": subjects.get(h.get("lessonId"), "?"),
            "title": h.get("text") or h.get("remark") or "Hausaufgabe",
            "done": bool(h.get("completed")),
        } for h in data.get("homeworks", [])]

    def holidays(self) -> list[list[str]]:
        return [[_date(h["startDate"]), _date(h["endDate"])] for h in self._rpc("getHolidays", {}) or []]


def sync(cfg, store, days: int = 14, client: Untis | None = None) -> list[str]:
    """Holt Stundenplan, Klausuren, Hausaufgaben und Ferien in das Lernprofil."""
    client = client or Untis.from_config(cfg)
    client.login()
    today, report = config.today(), []
    try:
        monday = today - timedelta(days=today.weekday())
        end = today + timedelta(days=days)
        try:
            lessons = client.timetable(monday, end)
            store.set("lessons", lessons)
            store.set("lessons_range", [monday.isoformat(), end.isoformat()])
            report.append(f"Stundenplan: {len(lessons)} Stunden")
        except UntisError as error:
            report.append(f"Stundenplan nicht verfügbar: {error}")
        try:
            exams = client.exams(today, today + timedelta(days=150))
            for e in exams:
                store.add_task("klausur", e["subject"], e["title"] or "Klausur",
                               date.fromisoformat(e["date"]), "untis", "exam-" + e["id"])
            report.append(f"Klausuren: {len(exams)}")
        except (UntisError, KeyError) as error:
            report.append(f"Klausuren nicht verfügbar: {error}")
        try:
            homework = client.homework(today - timedelta(days=14), end)
            for h in homework:
                task_id = store.add_task("hausaufgabe", h["subject"], h["title"],
                                         date.fromisoformat(h["due"]), "untis", "hw-" + h["id"])
                if h["done"]:
                    store.finish_task(task_id)
            report.append(f"Hausaufgaben: {len(homework)}")
        except (UntisError, KeyError) as error:
            report.append(f"Hausaufgaben nicht verfügbar: {error}")
        try:
            store.set("untis_holidays", client.holidays())
        except (UntisError, KeyError) as error:
            report.append(f"Ferien nicht verfügbar: {error}")
    finally:
        client.logout()
    store.set("last_sync", config.now().isoformat(timespec="seconds"))
    return report
