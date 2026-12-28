"""Planer, Untis und Kalender, ohne echtes Netz."""

import io
import json
import unittest
import urllib.parse
from datetime import date, datetime, timedelta
from unittest import mock

from coachlib import __main__ as cli, config, gcal, planner, untis
from coachlib.store import Store

TUESDAY = date(2027, 1, 12)  # normaler Schultag


def cfg(**changes):
    result = config.Config(json.loads(json.dumps(config.DEFAULTS)))
    result.update(changes)
    return result


def morning(day):
    return datetime(day.year, day.month, day.day, 7, 0, tzinfo=config.TZ)


def lesson(day, start, end, subject, status="normal"):
    return {"date": day.isoformat(), "start": start, "end": end, "subject": subject,
            "room": "", "status": status, "info": ""}


class Planner(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        patcher = mock.patch.object(config, "now", lambda: morning(TUESDAY))
        patcher.start()
        self.addCleanup(patcher.stop)

    def with_lessons(self, *lessons):
        self.store.set("lessons", list(lessons))
        self.store.set("lessons_range", ["2027-01-11", "2027-01-24"])

    def assert_clean(self, plan, busy=()):
        previous = None
        for b in plan.blocks:
            self.assertLessEqual(b.end, config.at(plan.day, "21:00"))
            if previous:
                self.assertGreaterEqual(b.start - previous, timedelta(minutes=10))
            previous = b.end
            for start, end, *_ in busy:
                self.assertTrue(b.end <= start or b.start >= end, f"{b.title} kollidiert")

    def test_school_day_starts_after_way_home(self):
        self.with_lessons(lesson(TUESDAY, "08:00", "15:15", "Mathematik"),
                          lesson(TUESDAY + timedelta(1), "08:00", "13:00", "Informatik"))
        plan = planner.plan_day(cfg(), self.store, TUESDAY)
        self.assertEqual(min(b.start for b in plan.blocks), config.at(TUESDAY, "16:15"))
        minutes = {b.kind: (b.end - b.start).seconds // 60 for b in plan.blocks}
        self.assertEqual(minutes, {"stochastik": 60, "python": 45, "vorbereitung": 20})
        self.assert_clean(plan)

    def test_cancelled_last_lesson_means_earlier_start(self):
        self.with_lessons(lesson(TUESDAY, "08:00", "11:30", "Mathematik"),
                          lesson(TUESDAY, "14:00", "15:30", "Sport", "entfällt"))
        self.assertEqual(planner.school_info(cfg(), self.store, TUESDAY)[1], config.at(TUESDAY, "11:30"))

    def test_empty_week_is_not_a_free_week(self):
        self.store.set("lessons", [])
        self.store.set("lessons_range", ["2027-01-11", "2027-01-24"])
        self.assertTrue(planner.school_info(cfg(), self.store, TUESDAY)[0])

    def test_past_manual_blocks_not_repeated_but_missed_training_is(self):
        saved = [[config.at(TUESDAY, a).isoformat(), config.at(TUESDAY, b).isoformat(), kind, "t", ""]
                 for a, b, kind in [("10:00", "10:50", "abi"), ("11:00", "12:00", "stochastik"),
                                    ("13:00", "14:00", "python"), ("15:00", "16:00", "abi")]]
        kinds = [k for *_, k in planner.already_planned(saved, config.at(TUESDAY, "13:30"))]
        self.assertEqual(kinds, ["abi", "python"])

    def test_respects_calendar(self):
        self.with_lessons(lesson(TUESDAY, "08:00", "15:15", "Mathematik"))
        busy = [(config.at(TUESDAY, "16:00"), config.at(TUESDAY, "18:00"), "Training")]
        plan = planner.plan_day(cfg(), self.store, TUESDAY, busy)
        self.assertTrue(plan.blocks)
        self.assert_clean(plan, busy)

    def test_full_evening_reports_what_did_not_fit(self):
        self.with_lessons(lesson(TUESDAY, "08:00", "15:15", "Mathematik"))
        busy = [(config.at(TUESDAY, "16:00"), config.at(TUESDAY, "20:20"), "Termin")]
        plan = planner.plan_day(cfg(), self.store, TUESDAY, busy)
        self.assertTrue(plan.unplaced)
        self.assert_clean(plan, busy)

    def test_holiday_is_long_training_day(self):
        day = date(2027, 2, 2)
        plan = planner.plan_day(cfg(), self.store, day, now=morning(day))
        self.assertFalse(plan.school_day)
        self.assertGreaterEqual(sum((b.end - b.start).seconds for b in plan.blocks) / 3600, 4)
        self.assert_clean(plan)

    def test_light_day(self):
        sunday = date(2027, 1, 17)
        plan = planner.plan_day(cfg(), self.store, sunday, now=morning(sunday))
        total = sum((b.end - b.start).seconds for b in plan.blocks) / 60
        self.assertLessEqual(total, 60)

    def test_homework_planned_once_and_before_due_date(self):
        self.store.add_task("hausaufgabe", "Deutsch", "Text lesen", TUESDAY + timedelta(3))
        plans = planner.plan_days(cfg(), self.store, 5, now=morning(TUESDAY))
        days = [p.day for p in plans for b in p.blocks if b.kind == "hausaufgabe"]
        self.assertEqual(days, [TUESDAY + timedelta(1)])

    def test_exam_appears_and_python_shrinks(self):
        self.store.add_task("klausur", "Informatik", "Automaten", TUESDAY + timedelta(3))
        plan = planner.plan_day(cfg(), self.store, TUESDAY)
        kinds = {b.kind: (b.end - b.start).seconds // 60 for b in plan.blocks}
        self.assertEqual((kinds["klausur"], kinds["python"]), (60, 25))

    def test_nothing_in_the_past(self):
        late = datetime(2027, 1, 12, 19, 37, 20, tzinfo=config.TZ)
        plan = planner.plan_day(cfg(), self.store, TUESDAY, now=late)
        self.assertTrue(all(b.start >= late + timedelta(minutes=5) for b in plan.blocks))
        self.assert_clean(plan)

    def test_practiced_and_running_not_planned_again(self):
        self.store.add_practice("stochastik", 60)
        running = [(config.at(TUESDAY, "16:00"), config.at(TUESDAY, "16:45"), "python")]
        plan = planner.plan_day(cfg(), self.store, TUESDAY, running=running)
        self.assertNotIn("stochastik", [b.kind for b in plan.blocks])
        self.assertNotIn("python", [b.kind for b in plan.blocks])


class FakeResponse(io.BytesIO):
    def __init__(self, payload, cookie=None):
        super().__init__(json.dumps(payload).encode())
        self.headers = mock.Mock(get_all=lambda name: [cookie] if cookie else [])


class Untis(unittest.TestCase):
    def fake(self, request, timeout):
        url = urllib.parse.urlparse(request.full_url)
        body = json.loads(request.data) if request.data else {}
        self.requests.append(request)
        if url.path.endswith("jsonrpc_intern.do"):
            return FakeResponse({"result": {}}, "JSESSIONID=abc123; Path=/WebUntis; Secure")
        if url.path.endswith("app/config"):
            return FakeResponse({"data": {"loginServiceConfig": {"user": {
                "personId": 7, "persons": [{"id": 7, "type": 5}]}}}})
        if url.path.endswith("api/exams"):
            return FakeResponse({"data": {"exams": [
                {"id": 1, "examDate": 20270120, "subject": "Ma", "name": "Stochastik", "examType": "Klausur"}]}})
        if url.path.endswith("homeworks/lessons"):
            return FakeResponse({"data": {"lessons": [{"id": 4, "subject": "Deutsch"}], "homeworks": [
                {"id": 9, "lessonId": 4, "dueDate": 20270115, "text": "S. 12", "completed": False}]}})
        if body.get("method") == "getTimetable":
            return FakeResponse({"result": [
                {"date": 20270113, "startTime": 945, "endTime": 1115, "su": [{"name": "Ma", "longname": "Mathematik"}]},
                {"date": 20270112, "startTime": 800, "endTime": 930, "code": "cancelled",
                 "su": [{"name": "In", "longname": "Informatik"}]}]})
        if body.get("method") == "getHolidays":
            return FakeResponse({"result": [{"startDate": 20270201, "endDate": 20270206}]})
        return FakeResponse({"result": None})

    def test_totp_rfc6238(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
        self.assertEqual(untis.totp(secret, 59), "287082")
        self.assertEqual(untis.totp(secret, 1111111109), "081804")

    def test_only_webuntis_servers(self):
        self.assertEqual(untis.clean_server("https://abc.webuntis.com/WebUntis/"), "abc.webuntis.com")
        for bad in ["evil.com", "abc.webuntis.com.evil.com", "evil.com/abc.webuntis.com"]:
            with self.assertRaises(untis.UntisError):
                untis.clean_server(bad)

    def test_qr(self):
        data = untis.parse_qr("untis://setschool?url=x.webuntis.com&school=My+School&user=me&key=ABC&schoolNumber=1")
        self.assertEqual(data, {"server": "x.webuntis.com", "school": "My School", "user": "me", "secret": "ABC"})

    def test_sync_twice(self):
        self.requests, store = [], Store(":memory:")
        with mock.patch("urllib.request.urlopen", self.fake), \
                mock.patch.object(config, "now", lambda: morning(TUESDAY)):
            client = untis.Untis("x.webuntis.com", "schule", "me", "JBSWY3DPEHPK3PXP")
            report = untis.sync(cfg(), store, client=client)
            untis.sync(cfg(), store, client=client)
            tasks = store.open_tasks()
        self.assertEqual(report, ["Stundenplan: 2 Stunden", "Klausuren: 1", "Hausaufgaben: 1"])
        self.assertEqual([(t["kind"], t["subject"]) for t in tasks],
                         [("hausaufgabe", "Deutsch"), ("klausur", "Ma")])  # keine Doppelten
        self.assertEqual(store.get("lessons")[0]["status"], "entfällt")
        self.assertEqual(store.get("untis_holidays"), [["2027-02-01", "2027-02-06"]])
        self.assertNotIn("JBSWY3DPEHPK3PXP", "".join(r.full_url + str(r.data) for r in self.requests))


class Calendar(unittest.TestCase):
    def event(self, id_, start, end, title, coach=True):
        private = {"coach": "1"} if coach else {}
        return {"id": id_, "summary": title, "extendedProperties": {"private": private},
                "start": {"dateTime": f"2027-01-12T{start}:00+01:00"},
                "end": {"dateTime": f"2027-01-12T{end}:00+01:00"}}

    def test_sync_only_touches_own_future_events(self):
        existing = [self.event("keep", "16:00", "17:00", "A"), self.event("old", "18:00", "19:00", "B"),
                    self.event("manual", "17:00", "18:00", "Von Hand", coach=False),
                    self.event("running", "14:00", "16:00", "Läuft")]
        calendar, calls = gcal.Calendar(cfg()), []
        calendar.coach_calendar = lambda: "coach@cal"
        calendar._events = lambda *a: existing
        calendar._api = lambda method, path, **kw: calls.append((method, path, kw))
        at = lambda t: config.at(TUESDAY, t)
        blocks = [planner.Block(at("16:00"), at("17:00"), "stochastik", "A"),
                  planner.Block(at("19:30"), at("20:00"), "python", "C")]
        self.assertEqual(calendar.sync(blocks, at("15:00"), at("23:00")), (1, 1))
        self.assertEqual([(c[0], c[1].rsplit("/", 1)[1]) for c in calls], [("DELETE", "old"), ("POST", "events")])

    def test_which_events_block_time(self):
        base = self.event("x", "10:00", "11:00", "T", coach=False)
        self.assertEqual(gcal.busy_slot(base)[2], "T")
        for change in [{"transparency": "transparent"}, {"status": "cancelled"},
                       {"attendees": [{"self": True, "responseStatus": "declined"}]},
                       {"start": {"date": "2027-01-12"}, "end": {"date": "2027-01-13"}}]:
            self.assertIsNone(gcal.busy_slot({**base, **change}))


class Dates(unittest.TestCase):
    def test_parse(self):
        for text, expected in [("morgen", date(2027, 1, 13)), ("fr", date(2027, 1, 15)),
                               ("dienstag", date(2027, 1, 19)), ("15.2.", date(2027, 2, 15)),
                               ("5.1.", date(2028, 1, 5)), ("+3", date(2027, 1, 15)),
                               ("2027-05-05", date(2027, 5, 5))]:
            self.assertEqual(cli.parse_date(text, TUESDAY), expected, text)



class Chat(unittest.TestCase):
    def run_chat(self, replies, actions):
        from coachlib import tutor
        output = io.StringIO()
        with mock.patch("builtins.input", side_effect=["Hausaufgabe bis Freitag", "q"]), \
                mock.patch("coachlib.llm.ollama_chat", side_effect=replies), \
                mock.patch("coachlib.llm.warm_up"), \
                mock.patch("sys.stdout", output):
            tutor.chat(cfg(), "", actions)
        return output.getvalue()

    def reply(self, content, *calls):
        return {"role": "assistant", "content": content,
                "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]}

    def test_warns_when_model_only_claims_to_save(self):
        out = self.run_chat([self.reply("Alles klar, ich habe die Hausaufgabe notiert.")], {})
        self.assertIn("NICHTS gespeichert", out)

    def test_no_warning_after_real_tool_call(self):
        out = self.run_chat([self.reply("", ("hausaufgabe_eintragen", {"fach": "Mathe"})),
                             self.reply("Ich habe sie gespeichert.")],
                            {"hausaufgabe_eintragen": lambda fach: "gespeichert als #1"})
        self.assertNotIn("NICHTS", out)
        self.assertIn("gespeichert als #1", out)


    def test_retry_with_thinking_only_for_empty_answer_to_user(self):
        from coachlib import llm
        empty, seen = self.reply(""), []

        def once(cfg_, messages, tools, echo, think, limit):
            seen.append(think)
            return empty

        with mock.patch.object(llm, "_ollama_once", once):
            llm.ollama_chat(cfg(), [{"role": "user", "content": "x"}])
            llm.ollama_chat(cfg(), [{"role": "tool", "content": "gespeichert"}])
        self.assertEqual(seen, [False, True, False])


class RestrictedWeeks(unittest.TestCase):
    """Die Schule gibt nur einzelne Wochen frei (so bei WebUntis: ERR_TTVIEW_NOTALLOWED_ONDATE)."""

    def client(self, open_weeks):
        client = untis.Untis("x.webuntis.com", "schule", "ich", "ABCDEFGH")
        client.person_id = 7
        blocked = {"data": {"error": {"data": {"messageKey": "ERR_TTVIEW_NOTALLOWED_ONDATE"}}}}

        def request(path, params=None, body=None):
            if path == "/jsonrpc.do":
                return {"error": {"message": "no allowed date"}}, []
            if params["date"] not in open_weeks:
                return blocked, []
            day = int(params["date"].replace("-", ""))
            period = {"date": day, "startTime": 800, "endTime": 1330, "cellState": "STANDARD",
                      "elements": [{"type": 3, "id": 1}]}
            data = {"elements": [{"type": 3, "id": 1, "name": "Ma", "longName": "Mathe"}],
                    "elementPeriods": {"7": [period]}}
            return {"data": {"result": {"data": data}}}, []

        client._request = request
        return client

    def test_blocked_weeks_are_skipped(self):
        lessons = self.client({"2027-01-04"}).timetable(date(2027, 1, 4), date(2027, 1, 18))
        self.assertEqual([(x["date"], x["end"], x["subject"]) for x in lessons],
                         [("2027-01-04", "13:30", "Mathe")])

    def test_no_open_week_is_an_error(self):
        with self.assertRaises(untis.UntisError):
            self.client(set()).timetable(date(2027, 1, 4), date(2027, 1, 18))


if __name__ == "__main__":
    unittest.main()
