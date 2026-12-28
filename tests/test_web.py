"""Tests für die Oberfläche: Zugriffsschutz, Übungsablauf, Erinnerung nach der Schule."""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from unittest import mock

from coachlib import config, leetcode, macapp, practice, stochastics, web
from coachlib.store import Store


class Isolated(unittest.TestCase):
    """Jeder Test bekommt leere Ordner: echte Daten und Editor bleiben unberührt."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for patcher in (mock.patch.object(config, "DATA", root / "data"),
                        mock.patch.object(config, "EXERCISES", root / "uebungen"),
                        mock.patch.object(web, "open_in_editor")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.clock("2027-01-12T16:50")  # Dienstag, Schulzeit ohne Untis bis 15:30
        self.cfg, self.store = config.load(), Store()
        self.addCleanup(self.store.close)

    def clock(self, value):
        patcher = mock.patch.dict(os.environ, {"COACH_NOW": value})
        patcher.start()
        self.addCleanup(patcher.stop)

    def now(self):
        return config.now()

    def attempts(self):
        return [tuple(r) for r in self.store.db.execute("SELECT correct, level FROM attempts")]


class Server(Isolated):
    def request(self, path, headers=None, data=None):
        request = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data,
                                         headers=headers or {})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode()

    def test_only_with_the_token_and_only_locally(self):
        server = web.create_server("geheim")
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        token = {"X-Coach-Token": "geheim"}

        self.assertEqual(self.request("/")[0], 403)
        self.assertEqual(self.request("/?k=falsch")[0], 403)
        status, page = self.request("/?k=geheim")
        self.assertEqual(status, 200)
        self.assertIn("<title>Coach</title>", page)

        self.assertEqual(self.request("/api/heute", data=b"{}")[0], 403)
        foreign = {**token, "Host": f"boese.example:{self.port}"}  # DNS-Rebinding
        self.assertEqual(self.request("/api/heute", foreign, b"{}")[0], 403)
        self.assertEqual(self.request("/?k=geheim", {"Host": "boese.example"})[0], 403)

        status, body = self.request("/api/heute", token, b"{}")
        self.assertEqual(status, 200, body)
        self.assertIn("datum", json.loads(body))
        self.assertEqual(self.request("/api/gibtsnicht", token, b"{}")[0], 404)
        status, body = self.request("/api/antwort", token, b'{"id": 999999}')
        self.assertEqual(status, 400)
        self.assertIn("nicht mehr offen", body)


class Exercises(Isolated):
    def test_first_attempt_counts_and_second_can_still_succeed(self):
        task = web.new_exercise(self.cfg, self.store, {"thema": "laplace"})
        self.assertNotIn("ergebnis", task)
        first = web.answer(self.cfg, self.store, {"id": task["id"], "eingabe": "12345"})
        self.assertEqual(first, {"richtig": False, "fertig": False})
        right = str(web.OPEN_EXERCISES[task["id"]]["exercise"].answer)
        second = web.answer(self.cfg, self.store, {"id": task["id"], "eingabe": right})
        self.assertTrue(second["richtig"] and second["fertig"] and second["loesung"])
        self.assertEqual([a[0] for a in self.attempts()], [0])

    def test_hint_then_correct_counts_as_easy(self):
        self.store.record("laplace", 3, True, "q", "a", "a", "test")  # Können hoch: Stufe 3
        task = web.new_exercise(self.cfg, self.store, {"thema": "laplace"})
        self.assertEqual(task["stufe"], 3)
        self.assertTrue(web.hint(self.cfg, self.store, {"id": task["id"]})["hinweis"])
        right = str(web.OPEN_EXERCISES[task["id"]]["exercise"].answer)
        web.answer(self.cfg, self.store, {"id": task["id"], "eingabe": right})
        self.assertEqual(self.attempts()[-1], (1, 1))

    def test_solution_counts_as_wrong_once(self):
        task = web.new_exercise(self.cfg, self.store, {})
        web.solution(self.cfg, self.store, {"id": task["id"]})
        web.solution(self.cfg, self.store, {"id": task["id"]})
        self.assertEqual([a[0] for a in self.attempts()], [0])

    def test_time_is_collected_in_whole_minutes(self):
        web.add_seconds(self.store, "stochastik", 45)
        self.assertEqual(self.store.practiced(self.now().date()), {})
        web.add_seconds(self.store, "stochastik", 45)
        self.assertEqual(self.store.practiced(self.now().date()), {"stochastik": 1})

    def test_python_task_from_file_to_solved(self):
        info = web.python_info(self.cfg, self.store)
        self.assertEqual(info["aufgabe"]["id"], "summe")
        path = Path(web.python_open(self.cfg, self.store, {"id": "summe"})["datei"])
        self.assertFalse(web.python_check(self.cfg, self.store, {"id": "summe"})["bestanden"])
        path.write_text("def summe_gerade(zahlen):\n    return sum(z for z in zahlen if z % 2 == 0)\n")
        result = web.python_check(self.cfg, self.store, {"id": "summe"})
        self.assertTrue(result["bestanden"], result["ausgabe"])
        self.assertNotEqual(web.python_info(self.cfg, self.store)["aufgabe"]["id"], "summe")

    def test_repetition_resets_the_file_only_once(self):
        _, path = practice.prepare_task(self.store, "summe")
        path.write_text("alte Lösung")
        self.store.set("solved", ["summe"])
        self.store.set("current_task", None)
        self.store.record("py-summe", 1, True, "t", "", "", "python")
        self.clock("2027-03-01T17:00")  # Wiederholung ist fällig
        practice.prepare_task(self.store, "summe")
        path.write_text("neuer Versuch")
        practice.prepare_task(self.store, "summe")
        self.assertEqual(path.read_text(), "neuer Versuch")
        old = list(path.parent.glob("*.alt"))
        self.assertEqual([p.read_text() for p in old], ["alte Lösung"])


class LeetCode(Isolated):
    def test_order_and_repetition(self):
        self.assertEqual(leetcode.status(self.store)["naechste"]["slug"], "two-sum")
        leetcode.rate(self.store, "two-sum", "hilfe")
        self.assertEqual(leetcode.status(self.store)["naechste"]["slug"], "contains-duplicate")
        self.clock("2027-01-16T17:00")
        again = leetcode.status(self.store)["naechste"]
        self.assertEqual((again["slug"], again["wiederholung"]), ("two-sum", True))
        self.assertEqual(leetcode.rate(self.store, "two-sum", "allein").isoformat(), "2027-02-06")
        self.assertIsNone(leetcode.rate(self.store, "two-sum", "allein"))
        self.assertEqual(leetcode.status(self.store)["geloest"], 1)

    def test_unknown_input_is_rejected(self):
        with self.assertRaises(ValueError):
            leetcode.rate(self.store, "gibt-es-nicht", "allein")
        with self.assertRaises(ValueError):
            leetcode.rate(self.store, "two-sum", "super")


class Arriving(Isolated):
    def at(self, value):
        self.clock(value)
        return web.should_open(config.load(), self.store, self.now())

    def test_after_school_plus_way_home(self):
        self.assertFalse(self.at("2027-01-12T15:59"))
        self.assertTrue(self.at("2027-01-12T16:00"))
        self.assertFalse(self.at("2027-01-12T21:00"))

    def test_uses_the_end_of_the_timetable(self):
        self.store.set("lessons", [{"date": "2027-01-12", "start": "08:00", "end": "13:20",
                                    "subject": "Ma", "room": "", "status": "normal", "info": ""}])
        self.store.set("lessons_range", ["2027-01-11", "2027-01-25"])
        self.assertFalse(self.at("2027-01-12T13:49"))
        self.assertTrue(self.at("2027-01-12T13:50"))

    def test_free_day_and_switch_off(self):
        self.assertFalse(self.at("2026-12-28T09:59"))
        self.assertTrue(self.at("2026-12-28T10:00"))
        cfg = config.load()
        cfg["app_automatisch"] = "nein"
        self.assertFalse(web.should_open(cfg, self.store, self.now()))

    def test_tick_plans_and_shows_once_a_day(self):
        sent = []
        self.clock("2027-01-12T16:05")
        web.tick(config.load(), self.store, sent.append)
        web.tick(config.load(), self.store, sent.append)
        self.assertEqual(sent, ["ZEIGEN"])
        blocks = web.overview(config.load(), self.store)["bloecke"]
        self.assertIn("stochastik", [b["art"] for b in blocks])
        self.assertFalse(any(b["detail"].startswith("./coach") for b in blocks))


class Entries(Isolated):
    def test_homework_note_and_validation(self):
        add = lambda **body: web.add_entry(self.cfg, self.store, body)
        add(art="hausaufgabe", fach="Mathe", text="S. 45", datum="2027-01-14")
        add(art="notiz", fach="Info", text="Sortieren")
        self.assertEqual([t["title"] for t in self.store.open_tasks()], ["S. 45"])
        self.assertEqual(self.store.notes("Info")[0]["text"], "Sortieren")
        for body in ({"art": "hausaufgabe", "fach": "", "text": "x"}, {"art": "notiz", "fach": "Ma"},
                     {"art": "klausur", "fach": "Ma", "datum": "morgen"}):
            with self.assertRaises(ValueError):
                web.add_entry(self.cfg, self.store, body)

    def test_block_done_is_checked(self):
        web.block_done(self.cfg, self.store, {"art": "abi", "minuten": 50})
        for body in ({"art": "sonstwas", "minuten": 5}, {"art": "abi", "minuten": 100000}, {"art": "abi"}):
            with self.assertRaises(ValueError):
                web.block_done(self.cfg, self.store, body)
        self.assertEqual(self.store.practiced(self.now().date()), {"abi": 50})


class MacApp(unittest.TestCase):
    def test_bundle_description(self):
        info = macapp.info_plist()
        self.assertEqual(info["CoachProjekt"], str(config.ROOT))
        self.assertIn("NSDocumentsFolderUsageDescription", info)
        self.assertEqual(info["CoachStand"], macapp.fingerprint())
        # Als Menüleisten-App bekäme der Coach keinen Sperrbildschirm der Bildschirmzeit.
        self.assertNotIn("LSUIElement", info)


if __name__ == "__main__":
    unittest.main()
