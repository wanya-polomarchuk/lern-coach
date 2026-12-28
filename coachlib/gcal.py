"""Google Kalender: alle Termine lesen, aber nur in den eigenen Kalender "Coach" schreiben.

Die zweite Berechtigung (calendar.app.created) erlaubt Schreiben ausschließlich in
Kalender, die diese App selbst angelegt hat.
"""

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer

from . import config, keychain

SCOPES = ("https://www.googleapis.com/auth/calendar.readonly "
          "https://www.googleapis.com/auth/calendar.app.created")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/calendar/v3"
MARKER = "Angelegt vom Lern-Coach"


class CalendarError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _post_token(fields: dict) -> dict:
    data = urllib.parse.urlencode(fields).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=data), timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        hint = " Melde dich neu an: ./coach setup google" if "invalid_grant" in detail else ""
        raise CalendarError(f"Google-Anmeldung abgelehnt ({error.code}).{hint}", error.code) from None
    except urllib.error.URLError as error:
        raise CalendarError(f"Google nicht erreichbar: {error.reason}") from None


def login(cfg, client_file: str) -> None:
    """Einmalige Anmeldung im Browser; speichert das Refresh-Token im Schlüsselbund."""
    with open(client_file, encoding="utf-8") as handle:
        data = json.load(handle)
    if "installed" not in data:
        raise CalendarError("Das ist kein Desktop-Client. Erstelle in Google einen Client vom Typ 'Desktop-App'.")
    client = data["installed"]
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    result = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            ok = query.get("state") == state
            if ok:
                result.update(query)
            self.send_response(200 if ok else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Fertig. Du kannst das Fenster schließen.".encode() if ok else b"")

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 5
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})
    print("Dein Browser öffnet sich. Falls nicht, öffne diese Adresse:\n" + url)
    print("Bei 'Google hat diese App nicht überprüft': Erweitert -> Weiter. Bitte beide Häkchen setzen.")
    webbrowser.open(url)
    deadline = time.time() + 300
    while not result and time.time() < deadline:
        server.handle_request()
    server.server_close()
    if "code" not in result:
        raise CalendarError("Anmeldung abgebrochen: " + result.get("error", "keine Antwort vom Browser"))
    tokens = _post_token({
        "client_id": client["client_id"], "client_secret": client["client_secret"],
        "code": result["code"], "code_verifier": verifier,
        "grant_type": "authorization_code", "redirect_uri": redirect})
    missing = [s for s in SCOPES.split() if s not in tokens.get("scope", "").split()]
    if missing or "refresh_token" not in tokens:
        raise CalendarError("Es fehlen Berechtigungen. Starte die Anmeldung neu und setze alle Häkchen.")
    keychain.set_secret("google-client-secret", client["client_secret"])
    keychain.set_secret("google-refresh-token", tokens["refresh_token"])
    cfg["google_client_id"] = client["client_id"]
    cfg.save()


class Calendar:
    def __init__(self, cfg):
        self.cfg = cfg
        self.token = None

    def configured(self) -> bool:
        return bool(self.cfg["google_client_id"] and keychain.get_secret("google-refresh-token"))

    def _access_token(self):
        if not self.token:
            if not self.configured():
                raise CalendarError("Google Kalender ist noch nicht eingerichtet: ./coach setup google")
            self.token = _post_token({
                "client_id": self.cfg["google_client_id"],
                "client_secret": keychain.get_secret("google-client-secret"),
                "refresh_token": keychain.get_secret("google-refresh-token"),
                "grant_type": "refresh_token"})["access_token"]
        return self.token

    def _api(self, method, path, params=None, body=None):
        url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
        headers = {"Authorization": "Bearer " + self._access_token()}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                text = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", "replace")[:300]
            raise CalendarError(f"Google Kalender {error.code}: {detail}", error.code) from None
        except urllib.error.URLError as error:
            raise CalendarError(f"Google nicht erreichbar: {error.reason}") from None
        return json.loads(text) if text else {}

    def _pages(self, path, params=None):
        params = dict(params or {})
        while True:
            page = self._api("GET", path, params)
            yield from page.get("items", [])
            if "nextPageToken" not in page:
                return
            params["pageToken"] = page["nextPageToken"]

    def coach_calendar(self) -> str:
        """ID des Coach-Kalenders; legt ihn beim ersten Mal an."""
        known = list(self._pages("/users/me/calendarList"))
        if any(c["id"] == self.cfg["kalender_id"] for c in known):
            return self.cfg["kalender_id"]
        found = next((c for c in known if c.get("description") == MARKER), None)
        if not found:
            found = self._api("POST", "/calendars", body={
                "summary": self.cfg["kalender_name"], "description": MARKER, "timeZone": "Europe/Berlin"})
        self.cfg["kalender_id"] = found["id"]
        self.cfg.save()
        return found["id"]

    def _events(self, calendar_id, start: datetime, end: datetime):
        return self._pages(f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events", {
            "timeMin": start.isoformat(), "timeMax": end.isoformat(),
            "singleEvents": "true", "orderBy": "startTime", "maxResults": 250})

    def busy(self, start: datetime, end: datetime) -> list[tuple[datetime, datetime, str]]:
        """Belegte Zeiten aus allen sichtbaren Kalendern außer "Coach"."""
        own, slots = self.coach_calendar(), []
        for cal in list(self._pages("/users/me/calendarList")):
            if cal["id"] == own or not (cal.get("selected") or cal.get("primary")):
                continue
            for event in self._events(cal["id"], start, end):
                slot = busy_slot(event)
                if slot:
                    slots.append(slot)
        return sorted(slots)

    def sync(self, blocks, start: datetime, end: datetime) -> tuple[int, int]:
        """Gleicht die zukünftigen Coach-Termine mit dem Plan ab. Gibt (neu, gelöscht) zurück."""
        calendar_id = self.coach_calendar()
        base = f"/calendars/{urllib.parse.quote(calendar_id, safe='')}/events"
        wanted = {(b.start.isoformat(), b.end.isoformat(), b.title): b for b in blocks if b.start >= start}
        removed = 0
        for event in list(self._events(calendar_id, start, end)):
            private = event.get("extendedProperties", {}).get("private", {})
            times = event_times(event)
            # Nur eigene, noch nicht begonnene Blöcke anfassen.
            if private.get("coach") != "1" or not times or times[0] < start:
                continue
            key = (times[0].isoformat(), times[1].isoformat(), event.get("summary", ""))
            if key in wanted:
                del wanted[key]
            else:
                self._api("DELETE", f"{base}/{event['id']}")
                removed += 1
        for block in wanted.values():
            self._api("POST", base, body=event_body(block))
        return len(wanted), removed


def event_times(event) -> tuple[datetime, datetime] | None:
    try:
        return tuple(datetime.fromisoformat(event[k]["dateTime"]).astimezone(config.TZ)
                     for k in ("start", "end"))
    except KeyError:  # ganztägiger Termin
        return None


def busy_slot(event):
    """(Start, Ende, Titel), wenn der Termin wirklich Zeit blockiert, sonst None."""
    if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
        return None
    if any(a.get("self") and a.get("responseStatus") == "declined" for a in event.get("attendees", [])):
        return None
    times = event_times(event)
    return (times[0], times[1], event.get("summary", "Termin")) if times else None


def event_body(block) -> dict:
    return {
        "summary": block.title,
        "description": block.detail,
        "start": {"dateTime": block.start.isoformat(), "timeZone": "Europe/Berlin"},
        "end": {"dateTime": block.end.isoformat(), "timeZone": "Europe/Berlin"},
        "extendedProperties": {"private": {"coach": "1", "kind": block.kind}},
        "reminders": {"useDefault": False, "overrides": [{"method": "popup", "minutes": 5}]},
    }


def write_ics(blocks, path) -> None:
    """Ausweichweg ohne Google: Plan als .ics-Datei (lässt sich in Apple Kalender öffnen)."""
    def stamp(moment):
        return (moment - moment.utcoffset()).strftime("%Y%m%dT%H%M%SZ")

    def text(value):
        return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//lern-coach//DE"]
    for block in blocks:
        lines += ["BEGIN:VEVENT", f"UID:{stamp(block.start)}-{block.kind}@lern-coach",
                  f"DTSTAMP:{stamp(config.now())}",
                  f"DTSTART:{stamp(block.start)}", f"DTEND:{stamp(block.end)}",
                  f"SUMMARY:{text(block.title)}", f"DESCRIPTION:{text(block.detail)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
