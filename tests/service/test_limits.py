"""Bounds on what grows (D-030): history ranges, retention, log size, the rate
limiter's memory, rows per person, text lengths and request bodies."""
import datetime
import re
from unittest.mock import patch

from sqlalchemy import func, select

from checkin import auth, device, retention, service
from checkin.db.models import (
    ApiToken,
    AuditEvent,
    DayCheck,
    DeviceGrant,
    PlannedRun,
    RunLog,
    User,
    WebSession,
    utcnow,
)
from checkin.db.repo import local_today
from checkin.scheduler.scheduler import MAX_ERROR_CHARS, MAX_LOG_CHARS, clip
from tests.service.test_scheduler import DAY, SchedulerCase
from tests.service.test_ui import UiCase

D = datetime.date


class TestRanges(UiCase):

    def test_a_range_is_at_most_31_days_and_not_reversed(self):
        service.check_range(D(2026, 1, 1), D(2026, 1, 31))
        with self.assertRaises(service.ServiceError):
            service.check_range(D(2026, 1, 1), D(2026, 2, 1))
        with self.assertRaises(service.ServiceError):
            service.check_range(D(2026, 1, 2), D(2026, 1, 1))

    def test_shortcuts(self):
        got = {label: (a, b) for label, a, b in service.history_ranges(D(2026, 12, 2))}  # a Wednesday
        self.assertEqual(got["Last 7 days"], (D(2026, 11, 26), D(2026, 12, 2)))
        self.assertEqual(got["This week"], (D(2026, 11, 30), D(2026, 12, 2)))
        self.assertEqual(got["Last week"], (D(2026, 11, 23), D(2026, 11, 29)))
        self.assertEqual(got["Last 30 days"], (D(2026, 11, 3), D(2026, 12, 2)))
        self.assertEqual(got["This month"], (D(2026, 12, 1), D(2026, 12, 2)))
        self.assertEqual(got["Last month"], (D(2026, 11, 1), D(2026, 11, 30)))
        january = {label: (a, b) for label, a, b in service.history_ranges(D(2027, 1, 15))}
        self.assertEqual(january["Last month"], (D(2026, 12, 1), D(2026, 12, 31)))
        for _label, a, b in service.history_ranges(D(2027, 3, 31)):
            service.check_range(a, b)  # every shortcut fits

    def test_api_runs_refuses_more_than_31_days(self):
        self.assertEqual(self.call("GET", "/runs?from=2026-10-01&to=2026-10-31", self.alice_token).status_code, 200)
        r = self.call("GET", "/runs?from=2026-10-01&to=2026-11-01", self.alice_token)
        self.assertEqual((r.status_code, r.json()["detail"]), (422, ["at most 31 days at a time"]))
        self.assertEqual(self.call("GET", "/runs?from=2026-10-02&to=2026-10-01", self.alice_token).status_code, 422)
        self.assertEqual(self.call("GET", "/runs", self.alice_token).status_code, 200)  # the default 7 days


class TestHistoryPage(UiCase):

    def setUp(self):
        super().setUp()
        with self.Session.begin() as db:
            db.get(User, self.alice).locale = "en"

    def add_run(self, date, action="start_day", status="recorded"):
        with self.Session.begin() as db:
            db.add(PlannedRun(user_id=self.alice, date=date, action=action, target_minute=540, location="office",
                              planned_at=datetime.datetime.combine(date, datetime.time(8)), status=status))

    def today(self):
        with self.Session() as db:
            return local_today(db.get(User, self.alice))

    def dates_shown(self, html):
        return set(re.findall(r"<tr><td>(\d{4}-\d\d-\d\d)</td>", html))

    def test_default_is_the_last_30_days_with_shortcuts(self):
        today = self.today()
        self.add_run(today - datetime.timedelta(days=29))
        self.add_run(today - datetime.timedelta(days=30))
        html = self.browser(lang="en").get("/history").text
        self.assertEqual(self.dates_shown(html), {(today - datetime.timedelta(days=29)).isoformat()})
        self.assertIn("<strong>Last 30 days</strong>", html)  # the current shortcut isn't a link
        for label in ("Last 7 days", "This week", "Last week", "This month", "Last month"):
            self.assertRegex(html, rf'<a href="/history\?from=[\d-]+&amp;to=[\d-]+">{label}</a>')
        self.assertNotIn("Later", html)  # nothing after today

    def test_an_older_range_and_moving_through_it(self):
        self.add_run(D(2026, 3, 10))
        self.add_run(D(2026, 4, 2))
        client = self.browser(lang="en")
        html = client.get("/history?from=2026-03-01&to=2026-03-31").text
        self.assertEqual(self.dates_shown(html), {"2026-03-10"})
        self.assertIn('href="/history?from=2026-01-29&amp;to=2026-02-28">‹ Earlier', html)
        self.assertIn('href="/history?from=2026-04-01&amp;to=2026-05-01">Later ›', html)
        self.assertIn('value="2026-03-01"', html)

    def test_a_long_range_shows_only_its_last_31_days(self):
        self.add_run(D(2026, 1, 15))
        self.add_run(D(2026, 6, 20))
        html = self.browser(lang="en").get("/history?from=2026-01-01&to=2026-06-30").text
        self.assertEqual(self.dates_shown(html), {"2026-06-20"})
        self.assertIn("longer than 31 days", html)
        self.assertIn('value="2026-05-31"', html)

    def test_odd_input_falls_back_sensibly(self):
        self.add_run(D(2026, 3, 10))
        client = self.browser(lang="en")
        self.assertEqual(self.dates_shown(client.get("/history?from=2026-03-31&to=2026-03-01").text),
                         {"2026-03-10"})                                             # reversed: swapped
        self.assertEqual(self.dates_shown(client.get("/history?from=2026-03-10").text), {"2026-03-10"})  # one day
        self.assertEqual(client.get("/history?from=nope&to=2026-13-45").status_code, 200)  # the default

    def test_only_your_own_runs(self):
        with self.Session.begin() as db:
            db.add(PlannedRun(user_id=self.bob, date=D(2026, 3, 10), action="start_day", target_minute=540,
                              location="office", planned_at=datetime.datetime(2026, 3, 10, 8), status="recorded"))
        self.assertEqual(self.dates_shown(self.browser().get("/history?from=2026-03-01&to=2026-03-31").text), set())

    def test_a_pruned_log_says_so(self):
        old = self.today() - datetime.timedelta(days=self.settings.keep_run_logs_days + 1)
        self.add_run(old)
        self.add_run(self.today(), action="stop_day")
        with self.Session() as db:
            ids = {r.action: r.id for r in db.scalars(select(PlannedRun).where(PlannedRun.user_id == self.alice))}
        client = self.browser(lang="en")
        self.assertIn("no longer kept", client.get(f"/history/{ids['start_day']}").text)
        self.assertNotIn("no longer kept", client.get(f"/history/{ids['stop_day']}").text)


class TestRetention(SchedulerCase):

    def test_prune_deletes_only_what_is_old(self):
        now = datetime.datetime(2026, 11, 18, 12)
        alice = self.person(0)
        days = datetime.timedelta
        with self.Session.begin() as db:
            def run(date, action):
                r = PlannedRun(user_id=alice, date=date, action=action, target_minute=540, location="office",
                               planned_at=datetime.datetime.combine(date, datetime.time(8)), status="recorded")
                db.add(r)
                db.flush()
                db.add(RunLog(run_id=r.id, outcome="ok", text="log"))
            run(now.date() - days(10), "start_day")       # all kept
            run(now.date() - days(100), "start_day")      # run kept, log gone
            run(now.date() - days(3000), "start_day")     # run kept (10 years by default), log gone
            run(now.date() - days(3700), "start_day")     # all gone
            db.add(DayCheck(user_id=alice, date=now.date() - days(3700), ok=True))
            db.add(DayCheck(user_id=alice, date=now.date() - days(10), ok=True))
            db.add(AuditEvent(user_id=alice, actor="t", kind="old", at=now - days(800)))
            db.add(AuditEvent(user_id=alice, actor="t", kind="new", at=now - days(10)))
            db.add(WebSession(id_hash="a" * 64, user_id=alice, expires_at=now - days(1)))
            db.add(WebSession(id_hash="b" * 64, user_id=alice, expires_at=now + days(1)))
            for prefix, revoked, expires in (("dead1", now - days(31), None), ("dead2", None, now - days(31)),
                                             ("recent", now - days(2), None), ("live", None, now + days(9))):
                db.add(ApiToken(user_id=alice, name=prefix, prefix=prefix, token_hash=prefix, revoked_at=revoked,
                                expires_at=expires))
            db.add(DeviceGrant(device_code_hash="x", user_code="ABCD", client_name="c", scopes="read",
                               status="pending", created_at=now - days(3), expires_at=now - days(2)))
        with self.Session.begin() as db:
            deleted = retention.prune(db, self.settings, now)
        self.assertEqual(deleted, {"run_logs": 3, "planned_runs": 1, "day_checks": 1, "audit_events": 1,
                                   "web_sessions": 1, "api_tokens": 2, "device_grants": 1})
        with self.Session() as db:
            self.assertEqual(db.scalar(select(func.count()).select_from(PlannedRun)), 3)
            self.assertEqual([lg.run_id for lg in db.scalars(select(RunLog))],
                             [db.scalar(select(PlannedRun.id).where(PlannedRun.date == now.date() - days(10)))])
            self.assertEqual(sorted(t.prefix for t in db.scalars(select(ApiToken))), ["live", "recent"])
            self.assertEqual([a.kind for a in db.scalars(select(AuditEvent).where(AuditEvent.actor == "t"))],
                             ["new"])

    def test_the_scheduler_prunes_once_a_day(self):
        sched = self.scheduler()
        with patch("checkin.retention.prune", return_value={}) as prune:
            self.run_day(sched, start="07:00", end="09:00")
            self.assertEqual(prune.call_count, 1)
            sched.tick(datetime.datetime.combine(DAY + datetime.timedelta(days=1), datetime.time(7)))
            self.assertEqual(prune.call_count, 2)

    def test_a_failing_prune_never_stops_the_tick(self):
        sched = self.scheduler()
        with patch("checkin.retention.prune", side_effect=RuntimeError("disk full")):
            sched.tick(datetime.datetime.combine(DAY, datetime.time(7)))


class TestRunSize(SchedulerCase):

    def test_clip_keeps_the_start_and_the_end(self):
        self.assertEqual(clip("short", 10), "short")
        self.assertIsNone(clip(None, 10))
        text = "A" * 50 + "Z" * 50
        out = clip(text, 40)
        self.assertTrue(out.startswith("A" * 10) and out.endswith("Z" * 30))
        self.assertIn("[... 60 characters cut ...]", out)

    def test_a_huge_log_is_stored_clipped(self):
        alice = self.person(0)
        with self.Session.begin() as db:
            run = PlannedRun(user_id=alice, date=DAY, action="start_day", target_minute=540, location="office",
                             planned_at=datetime.datetime(2026, 11, 18, 8), status="running")
            db.add(run)
            db.flush()
            run_id = run.id
        self.scheduler()._finish(run_id, "failed", None, "E" * 100_000, "x" * 100_000, "L" * 1_000_000)
        with self.Session() as db:
            self.assertLess(len(db.get(PlannedRun, run_id).error), MAX_ERROR_CHARS + 100)
            log = db.get(RunLog, run_id)
            self.assertLess(len(log.text), MAX_LOG_CHARS + 100)
            self.assertLess(len(log.outcome), MAX_ERROR_CHARS + 100)


class TestRateLimiterMemory(SchedulerCase):

    def test_idle_keys_are_forgotten(self):
        limiter = auth.RateLimiter(3, 60)
        for i in range(100):
            limiter.hit(f"user:{i}", now=0)
        self.assertEqual(len(limiter), 100)
        limiter.hit("user:new", now=61)
        self.assertEqual(len(limiter), 1)

    def test_the_table_never_passes_max_keys(self):
        limiter = auth.RateLimiter(3, 60, max_keys=50)
        for i in range(1000):
            limiter.hit(f"user:{i}", now=i / 1000)
        self.assertLessEqual(len(limiter), 50)
        self.assertFalse(limiter.blocked("someone-new", now=1))
        self.assertLessEqual(len(limiter), 50)  # asking doesn't add a key

    def test_a_blocked_key_stays_blocked_within_the_window(self):
        limiter = auth.RateLimiter(2, 60)
        limiter.hit("k", now=0)
        limiter.hit("k", now=1)
        self.assertTrue(limiter.blocked("k", now=30))
        self.assertFalse(limiter.blocked("k", now=62))


class TestRowsAndTexts(UiCase):

    def test_rows_per_person_are_capped(self):
        with patch.dict(service.LIMITS, {"day_change": 2, "local_holiday": 1, "channel": 1, "template": 1,
                                         "period": 1}):
            for i in range(2):
                self.assertEqual(self.call("POST", "/days", self.alice_token, json={
                    "kind": "time_off", "start_date": f"2026-12-2{i}"}).status_code, 201)
            r = self.call("POST", "/days", self.alice_token, json={"kind": "time_off", "start_date": "2026-12-28"})
            self.assertEqual(r.status_code, 409, r.text)
            self.assertEqual(self.call("POST", "/days", self.bob_token, json={
                "kind": "time_off", "start_date": "2026-12-28"}).status_code, 201)  # per person
            self.call("POST", "/local-holidays", self.alice_token, json={"date": "2026-05-15"})
            self.assertEqual(self.call("POST", "/local-holidays", self.alice_token,
                                       json={"date": "2026-05-16"}).status_code, 409)
            tg = {"kind": "telegram", "config": {"token": "t", "chat_id": "1"}}
            self.assertEqual(self.call("POST", "/channels", self.alice_token, json=tg).status_code, 201)
            self.assertEqual(self.call("POST", "/channels", self.alice_token, json=tg).status_code, 409)
            week = {"name": "Mine", "days": {"0": {"start": "8:00", "stop": "15:00"}}}
            self.assertEqual(self.call("PUT", "/templates/a", self.alice_token, json=week).status_code, 200)
            self.assertEqual(self.call("PUT", "/templates/a", self.alice_token, json=week).status_code, 200)  # edit
            self.assertEqual(self.call("PUT", "/templates/b", self.alice_token, json=week).status_code, 409)
            period = {"template_key": "a", "start_date": "2026-07-01", "end_date": "2026-08-31"}
            self.assertEqual(self.call("POST", "/periods", self.alice_token, json=period).status_code, 201)
            self.assertEqual(self.call("POST", "/periods", self.alice_token, json=period).status_code, 409)

    def test_long_texts_are_refused(self):
        long = "x" * 1001
        cases = [("POST", "/days", {"kind": "time_off", "start_date": "2026-12-24", "note": long}),
                 ("POST", "/local-holidays", {"date": "2026-05-15", "name": long}),
                 ("PUT", "/templates/mine", {"name": "M", "description": long,
                                             "days": {"0": {"start": "8:00", "stop": "15:00"}}}),
                 ("POST", "/channels", {"kind": "telegram", "config": {"token": long, "chat_id": "1"}}),
                 ("PUT", "/eportem-account", {"username": long, "password": "pw"}),
                 ("PATCH", "/me", {"email": long})]
        for method, path, body in cases:
            with self.subTest(path=path):
                r = self.call(method, path, self.alice_token, json=body)
                self.assertEqual(r.status_code, 422, r.text)
                self.assertIn("too long", r.text)
        r = self.call("POST", "/days", self.alice_token, json={"kind": "time_off", "start_date": "2026-12-24",
                                                               "note": 5})
        self.assertEqual(r.status_code, 422)

    def test_long_passwords(self):
        self.assertTrue(auth.password_problems("x" * 257))
        self.assertEqual(auth.password_problems("x" * 256), [])
        with self.Session() as db:
            self.assertIsNone(auth.check_password(db, "alice", "alice-password-1" + "x" * 1000))
            self.assertIsNotNone(auth.check_password(db, "alice", "alice-password-1"))

    def test_live_tokens_are_capped(self):
        with self.Session.begin() as db:
            user = db.get(User, self.alice)
            with patch.object(auth, "MAX_LIVE_TOKENS", 3):
                auth.create_token(db, user, "2")
                auth.create_token(db, user, "3")  # the fixture made the first
                with self.assertRaises(ValueError):
                    auth.create_token(db, user, "4")
                db.scalar(select(ApiToken).where(ApiToken.name == "3")).revoked_at = utcnow()
                auth.create_token(db, user, "4")  # revoked ones don't count

    def test_device_sign_in_over_the_token_cap_is_denied(self):
        with self.Session.begin() as db:
            row, code = device.start(db, "agent", ["read"])
            device.approve(db, row, db.get(User, self.alice), ["read"], "alice (web)")
        with self.Session.begin() as db, patch.object(auth, "MAX_LIVE_TOKENS", 1):
            with self.assertRaises(device.DeviceError) as caught:
                device.poll(db, code, utcnow())
            self.assertEqual(caught.exception.code, "access_denied")


class TestBodySize(UiCase):

    def test_big_bodies_are_refused(self):
        r = self.client.post("/api/v1/days", content=b"x" * (1024 * 1024 + 1),
                             headers={"Authorization": f"Bearer {self.alice_token}"})
        self.assertEqual(r.status_code, 413)

    def test_big_chunked_bodies_are_refused(self):
        def chunks():
            for _ in range(20):
                yield b"x" * 100_000
        headers = {"Authorization": f"Bearer {self.alice_token}", "Content-Type": "application/json"}
        r = self.client.post("/api/v1/days", content=chunks(), headers=headers)
        self.assertEqual(r.status_code, 413)

    def test_big_forms_are_refused(self):
        r = self.client.post("/login", data={"username": "x" * (1024 * 1024 + 1), "password": "p"})
        self.assertEqual(r.status_code, 413)

    def test_normal_bodies_pass(self):
        r = self.call("POST", "/days", self.alice_token, json={"kind": "time_off", "start_date": "2026-12-24"})
        self.assertEqual(r.status_code, 201)
