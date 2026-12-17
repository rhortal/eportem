"""An ePortem session the person logs in to by hand (D-032): ePortem's login asks
for a person (Cloudflare Turnstile), so CheckIn takes a session from the person's
own browser, uses it until it ends, and warns before it does."""
import datetime
import json
import os
import socket
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from checkin.core import browser
from checkin.core.clock_http import HttpClock
from checkin.core.cookies import AUTH_COOKIE, MemoryCookieStore, session_expires_at
from checkin.db.models import AuditEvent, EportemAccount, EportemSession, PlannedRun
from checkin.db.repo import DbCookieStore
from checkin.scheduler.runner import Engine
from fake_eportem.testing import RequestsLoginDriver
from tests.service.test_api import ApiCase
from tests.service.test_scheduler import DAY, SchedulerCase, utc
from tests.service.test_skill import SkillCase

IDS = {"office_activity_id": "1", "home_activity_id": "1293", "lunch_pause_id": "2"}


def in_days(days):
    return int(time.time() + days * 86400)


class SessionCase(ApiCase):

    def fake_session(self, username="U0"):
        """A session cookie the fake accepts, as if the person had logged in."""
        return self.fake._new_session(self.fake.accounts[username])

    def body(self, value, expires=None):
        return {"user_agent": "Mozilla/5.0 (Macintosh) Chrome/159.0.0.0",
                "cookies": [{"name": AUTH_COOKIE, "value": value, "domain": "127.0.0.1", "path": "/",
                             "expires": expires}]}


class TestImport(SessionCase):

    def test_a_working_session_is_kept_and_used_without_logging_in(self):
        self.call("PUT", "/eportem-account", self.alice_token, json={"username": "U0", "password": "pw0", **IDS})
        expires = in_days(8)
        r = self.call("PUT", "/eportem-session", self.alice_token, json=self.body(self.fake_session(), expires))
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["eportem"]["state"], "not_working")
        self.assertEqual(r.json()["expires_at"],
                         datetime.datetime.fromtimestamp(expires, datetime.UTC).isoformat())
        self.assertEqual(self.fake.events, [])                       # importing never clocks
        r = self.call("POST", "/actions/start_day", self.alice_token, json={"confirm": True, "location": "office"})
        log = self.call("GET", f"/runs/{r.json()['run_id']}/log", self.alice_token).json()
        self.assertEqual(log["run"]["status"], "recorded", log["text"])
        self.assertEqual(self.fake.accounts["U0"].logins, 0)        # no login: the imported session
        self.assertEqual(self.call("GET", "/eportem/state", self.alice_token).json()["state"], "working")
        with self.Session() as db:
            saved = DbCookieStore(self.Session, self.alice, self.box).load()
            self.assertEqual(saved["user_agent"], "Mozilla/5.0 (Macintosh) Chrome/159.0.0.0")
            self.assertEqual(session_expires_at(saved).timestamp(), expires)   # kept through a run
            event = db.scalar(select(AuditEvent).where(AuditEvent.kind == "eportem_session.import"))
            self.assertEqual(event.detail, {"ok": True, "cookies": 1})

    def test_a_session_ePortem_refuses_is_not_kept(self):
        r = self.call("PUT", "/eportem-session", self.alice_token, json=self.body("not-a-session"))
        self.assertEqual(r.status_code, 422)
        self.assertIn("does not accept", r.text)
        with self.Session() as db:
            self.assertIsNone(db.get(EportemSession, self.alice))

    def test_it_needs_write_and_sensible_cookies(self):
        _, read_only = self.make_user("carol", 2, scopes=("read",))
        self.assertEqual(self.call("PUT", "/eportem-session", read_only, json=self.body("x")).status_code, 403)
        for cookies in ([], [{"name": "", "value": "x"}], [{"name": "a", "value": "b" * 5000}],
                        [{"name": "a", "value": "b"}] * 51):
            r = self.call("PUT", "/eportem-session", self.alice_token, json={"cookies": cookies})
            self.assertEqual(r.status_code, 422, cookies[:1])

    def test_ePortem_out_of_reach_is_a_502(self):
        with patch("checkin.core.clock_http.HttpClock.fetch_dashboard", side_effect=OSError("down")):
            r = self.call("PUT", "/eportem-session", self.alice_token, json=self.body(self.fake_session()))
        self.assertEqual(r.status_code, 502)


class TestExpiry(SchedulerCase):

    def test_cookie_expiry_survives_saving_and_loading(self):
        store = MemoryCookieStore({"cookies": [{"name": AUTH_COOKIE, "value": "v", "domain": "eportem.es",
                                                "path": "/", "expires": 2_000_000_000},
                                               {"name": "s", "value": "v", "domain": "eportem.es", "path": "/"}]})
        clock = HttpClock(cookie_store=store, say=lambda *a: None)
        self.assertTrue(clock.load_cookies())
        clock.save_cookies()
        by_name = {c["name"]: c["expires"] for c in store.data["cookies"]}
        self.assertEqual(by_name, {AUTH_COOKIE: 2_000_000_000, "s": None})
        self.assertEqual(session_expires_at(store.data).year, 2033)

    def test_no_expiry_known(self):
        for record in (None, {}, {"cookies": [{"name": AUTH_COOKIE, "expires": None}]},
                       {"cookies": [{"name": "other", "expires": 2_000_000_000}]}, {"cookies": "junk"}):
            self.assertIsNone(session_expires_at(record), record)

    def save_session(self, uid, expires):
        DbCookieStore(self.Session, uid, self.box).save(
            {"cookies": [{"name": AUTH_COOKIE, "value": "v", "domain": "", "path": "/", "expires": expires}]})

    def day_with_session_ending(self, days_left):
        uid = self.person(0)
        sched = self.scheduler()
        self.run_day(sched, end="18:30")
        now = utc(DAY, "19:30")
        self.save_session(uid, int(now.replace(tzinfo=datetime.UTC).timestamp() + days_left * 86400))
        sched.tick(now)
        return [text for _, text in self.alerts]

    def test_the_day_check_warns_when_the_session_ends_soon(self):
        alerts = self.day_with_session_ending(1)
        self.assertEqual(len(alerts), 1, alerts)
        self.assertIn("your ePortem session ends Thu 19 Nov", alerts[0])
        self.assertIn("checkin.py eportem-login", alerts[0])

    def test_or_has_ended(self):
        self.assertIn("has ended", self.day_with_session_ending(-1)[0])

    def test_but_not_when_it_lasts(self):
        self.assertEqual(self.day_with_session_ending(5), [])


class TestHumanLoginNeeded(SchedulerCase):

    def test_turnstile_on_the_login_page_stops_before_typing(self):
        driver = MagicMock()
        driver.execute_script.return_value = True                  # the page loads Turnstile
        with self.assertRaises(browser.HumanLoginNeeded):
            browser.login(driver, "U0", "pw0")
        driver.find_element.assert_not_called()

    def test_a_run_fails_once_says_what_to_do_and_does_not_fall_back(self):
        started = []

        def make_driver():
            started.append(1)
            return RequestsLoginDriver()

        def needs_a_person(username, password):
            def login(driver):
                raise browser.HumanLoginNeeded(browser.HUMAN_LOGIN_HINT)
            return login

        self.engine = Engine(self.settings, make_driver=make_driver, login_for=needs_a_person)
        uid = self.person(0)
        self.run_day(self.scheduler(), end="09:30")
        run = self.runs(uid)["start_day"]
        self.assertNotEqual(run.status, "recorded")
        self.assertIn("HumanLoginNeeded", run.error)
        self.assertEqual(len(started), 1)                           # no browser fallback after HTTP
        self.assertIn("eportem-login", self.alerts[0][1])
        self.assertEqual(self.fake.events, [])
        with self.Session() as db:
            self.assertEqual(db.scalar(select(PlannedRun.status).where(PlannedRun.id == run.id)), run.status)
            self.assertIsNotNone(db.get(EportemAccount, uid))


# --- the skill's eportem-login -------------------------------------------------------------
class TestSkillEportemLogin(SkillCase):

    def test_it_sends_the_session_to_checkin(self):
        self.sign_in()
        self.call("PUT", "/eportem-account", self.alice_token, json={"username": "U0", "password": "pw0", **IDS})
        token = self.fake._new_session(self.fake.accounts["U0"])
        session = {"user_agent": "Mozilla/5.0 Chrome/159.0.0.0",
                   "cookies": [{"name": AUTH_COOKIE, "value": token, "domain": "127.0.0.1", "path": "/",
                                "expires": in_days(8)}]}
        with patch.object(self.script, "find_browser", return_value="/bin/chrome"), \
                patch.object(self.script, "log_in_with_browser", return_value=session) as log_in:
            code, out = self.run_script("eportem-login")
        self.assertEqual(code, 0, self.last_err)
        self.assertEqual(log_in.call_args.args[:2], ("/bin/chrome", "https://eportem.es"))
        self.assertEqual(out["checkin"]["session"], "saved")
        self.assertEqual(out["cookies"], 1)
        self.assertNotIn(token, json.dumps(out))
        self.assertIsNotNone(DbCookieStore(self.Session, self.alice, self.box).load())

    def test_signed_out_it_opens_no_browser(self):
        with patch.object(self.script, "find_browser", return_value="/bin/chrome"), \
                patch.object(self.script, "log_in_with_browser") as log_in:
            code, _ = self.run_script("eportem-login")
        self.assertEqual(code, 3)
        log_in.assert_not_called()

    def test_out_saves_a_private_file(self):
        path = self.tmp / "s.json"
        session = {"user_agent": "UA", "cookies": [{"name": AUTH_COOKIE, "value": "v", "expires": None}]}
        with patch.object(self.script, "find_browser", return_value="/bin/chrome"), \
                patch.object(self.script, "log_in_with_browser", return_value=session):
            code, out = self.run_script("eportem-login", "--out", str(path))
        self.assertEqual((code, out["longest_lasting_cookie_expires"]), (0, "end of session"))
        self.assertEqual(json.loads(path.read_text()), session)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_only_the_sites_cookies_and_a_plain_user_agent(self):
        cookies = [{"name": AUTH_COOKIE, "value": "a", "domain": "eportem.es", "path": "/", "expires": 5},
                   {"name": "t", "value": "b", "domain": ".eportem.es", "path": "/", "expires": -1},
                   {"name": "x", "value": "c", "domain": ".google.com", "path": "/"},
                   {"name": "y", "value": "d", "domain": "noteportem.es", "path": "/"}]
        session = self.script.session_from(cookies, "UA", "https://eportem.es")
        self.assertEqual([(c["name"], c["expires"]) for c in session["cookies"]], [(AUTH_COOKIE, 5), ("t", None)])

    def test_the_login_cookie_is_seen_in_the_profiles_cookie_file(self):
        profile = Path(tempfile.mkdtemp(dir=self.tmp))
        self.assertFalse(self.script.has_login_cookie(profile, "eportem.es"))
        path = profile / "Default" / "Network" / "Cookies"
        path.parent.mkdir(parents=True)
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, encrypted_value BLOB)")
            db.execute("INSERT INTO cookies VALUES ('eportem.es', 'gfTipoLogin', x'00')")
        self.assertFalse(self.script.has_login_cookie(profile, "eportem.es"))
        with sqlite3.connect(path) as db:
            db.execute("INSERT INTO cookies VALUES ('eportem.es', '.ASPXAUTH', x'00')")
        self.assertTrue(self.script.has_login_cookie(profile, "eportem.es"))
        self.assertFalse(self.script.has_login_cookie(profile, "example.com"))

    def test_finding_a_browser(self):
        self.assertEqual(self.script.find_browser("/bin/sh"), "/bin/sh")
        with self.assertRaises(self.script.Problem):
            self.script.find_browser("/no/such/browser")
        with patch.object(self.script, "BROWSER_PATHS", ()), patch.object(self.script, "BROWSER_COMMANDS", ()), \
                self.assertRaises(self.script.Problem):
            self.script.find_browser()

    def test_the_browser_flow_never_opens_a_devtools_port_while_the_person_logs_in(self):
        """Turnstile fails a browser with a DevTools port: the visible one has none."""
        launches = []

        class Process:
            def __init__(self, argv, **kw):
                launches.append(argv)
                profile = next(a.split("=", 1)[1] for a in argv if a.startswith("--user-data-dir="))
                path = Path(profile) / "Default" / "Cookies"
                path.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(path) as db:
                    db.execute("CREATE TABLE IF NOT EXISTS cookies (host_key TEXT, name TEXT)")
                    db.execute("INSERT INTO cookies VALUES ('eportem.es', '.ASPXAUTH')")

            def poll(self):
                return 0

            def terminate(self):
                pass

            def wait(self, timeout=None):
                return 0

        session = {"user_agent": "UA", "cookies": [{"name": AUTH_COOKIE, "value": "v"}]}
        with patch("subprocess.Popen", Process), \
                patch.object(self.script, "read_cookies", return_value=session) as read:
            out = self.script.log_in_with_browser("/bin/chrome", "https://eportem.es", 60, say=lambda t: None)
        self.assertEqual(out, session)
        self.assertEqual(len(launches), 1)
        self.assertFalse([a for a in launches[0] if "remote-debugging" in a], launches[0])
        profile = read.call_args.args[1]
        self.assertFalse(os.path.exists(profile))                  # the profile is deleted after

    def test_closing_the_browser_without_logging_in(self):
        class Process:
            def __init__(self, argv, **kw):
                pass

            def poll(self):
                return 0

            def terminate(self):
                pass

            def wait(self, timeout=None):
                return 0

        with patch("subprocess.Popen", Process), self.assertRaises(self.script.Problem) as caught:
            self.script.log_in_with_browser("/bin/chrome", "https://eportem.es", 60, say=lambda t: None)
        self.assertIn("closed before the login finished", str(caught.exception))


class TestDevToolsClient(SkillCase):
    """The hand-written WebSocket client against a tiny server speaking RFC 6455."""

    def serve(self, replies):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        self.addCleanup(server.close)
        seen = []

        def handle():
            conn, _ = server.accept()
            with conn:
                request = b""
                while b"\r\n\r\n" not in request:
                    request += conn.recv(1024)
                conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                             b"Connection: Upgrade\r\n\r\n")
                for reply in replies:
                    head = conn.recv(2)
                    n = head[1] & 0x7F
                    if n == 126:
                        n = int.from_bytes(conn.recv(2), "big")
                    mask = conn.recv(4)
                    data = b""
                    while len(data) < n:
                        data += conn.recv(n - len(data))
                    seen.append(json.loads(bytes(b ^ mask[i % 4] for i, b in enumerate(data))))
                    conn.sendall(b"\x89\x00")                       # a ping, ignored
                    payload = json.dumps(reply(seen[-1])).encode()
                    half = len(payload) // 2                        # in two fragments
                    for opcode, part in ((0x01, payload[:half]), (0x80, payload[half:])):
                        size = len(part)
                        length = bytes([size]) if size < 126 else bytes([126]) + size.to_bytes(2, "big")
                        conn.sendall(bytes([opcode]) + length + part)

        threading.Thread(target=handle, daemon=True).start()
        return f"ws://127.0.0.1:{server.getsockname()[1]}/devtools/browser/x", seen

    def test_a_call_and_its_answer(self):
        cookies = [{"name": AUTH_COOKIE, "value": "v" * 300}]
        url, seen = self.serve([lambda m: {"id": m["id"], "result": {"cookies": cookies}}])
        devtools = self.script.DevTools(url)
        try:
            self.assertEqual(devtools.call("Storage.getCookies"), {"cookies": cookies})
        finally:
            devtools.close()
        self.assertEqual(seen, [{"id": 1, "method": "Storage.getCookies", "params": {}}])

    def test_an_error_answer(self):
        url, _ = self.serve([lambda m: {"id": m["id"], "error": {"message": "nope"}}])
        devtools = self.script.DevTools(url)
        try:
            with self.assertRaises(self.script.Problem):
                devtools.call("Browser.close")
        finally:
            devtools.close()
