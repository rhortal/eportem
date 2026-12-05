"""ClockAction's browser flow and follow-ups, with a mocked webdriver.

Ported from the cron scripts' tests (tests/test_eportem.py, removed with the
cron path, D-031): the same behaviour, built the way the service builds an
action, with everything passed to the constructor."""
import datetime
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from selenium.common.exceptions import NoSuchElementException, TimeoutException, WebDriverException

from checkin.core import actions
from checkin.core.actions import ActionNotApplicable, ClockAction, LoginBudgetExceeded
from checkin.core.activities import ActivityIds
from checkin.core.schedule import ACTIONS, LOCATIONS
from checkin.core.target import Target

IDS = ActivityIds(office="1", home="1293", lunch_pause="2")
TARGET = Target()


class Said(list):
    def __call__(self, *args, **kwargs):
        self.append(" ".join(str(a) for a in args))

    def text(self):
        return "\n".join(self)


class Case(unittest.TestCase):
    """No real sleeps; diagnostics in a temp dir."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.diag_dir = os.path.join(tmp.name, "diagnostics")
        p = patch("time.sleep")
        p.start()
        self.addCleanup(p.stop)
        self.said = Said()

    def action(self, action_type="start_day", location="office", driver=None, login=None, **kw):
        a = ClockAction(action_type, location, driver, activity_ids=IDS, target=TARGET,
                        diagnostics_dir=kw.pop("diagnostics_dir", self.diag_dir),
                        login_driver=login or (lambda d: d), say=self.said, **kw)
        a.retry_pause_seconds = 0
        a.button_wait_seconds = 0
        return a

    def html_files(self):
        return [f for f in os.listdir(self.diag_dir) if f.endswith(".html")] if os.path.isdir(self.diag_dir) else []


class TestBrowserFlow(Case):

    def test_missing_button_reopens_page_until_it_appears_then_clicks(self):
        driver = MagicMock()
        driver.find_elements.side_effect = [[], [], [], [MagicMock()]]
        self.action("start_day", "home", driver).perform()
        self.assertEqual(driver.get.call_count, 3)
        driver.get.assert_called_with(TARGET.dashboard_url)
        driver.find_element.assert_any_call("xpath", '//*[@id="buttonsRegBox"]/div/button[@data-toggle="dropdown"]')
        driver.save_screenshot.assert_not_called()

    def test_reopen_error_is_retried(self):
        driver = MagicMock()
        driver.find_elements.side_effect = [[], [], [MagicMock()]]
        driver.get.side_effect = [WebDriverException("net"), None]
        self.action("start_day", "office", driver).perform()
        self.assertEqual(driver.get.call_count, 2)
        self.assertIn("Reopening failed: WebDriverException", self.said.text())

    def test_lost_session_logs_in_again(self):
        driver = MagicMock()
        driver.find_elements.side_effect = [[], [MagicMock()]]
        driver.current_url = TARGET.login_url
        login = MagicMock(side_effect=lambda d: d)
        self.action("start_day", "office", driver, login=login).perform()
        self.assertEqual(login.call_count, 2)
        self.assertIn("Session lost", self.said.text())

    def test_login_failure_is_retried_then_raises_and_closes_browser(self):
        driver = MagicMock()
        login = MagicMock(side_effect=TimeoutException("no"))
        with self.assertRaises(TimeoutException):
            self.action("start_day", "office", driver, login=login).perform()
        self.assertEqual(login.call_count, actions.LOGIN_ATTEMPTS)
        driver.quit.assert_called_once()

    def test_login_recovers_on_second_attempt(self):
        driver = MagicMock()
        login = MagicMock(side_effect=[TimeoutException("no"), driver])
        self.action("start_day", "office", driver, login=login).perform()
        driver.get.assert_called_once_with(TARGET.login_url)

    def test_a_new_browser_is_started_and_opens_the_login_page(self):
        driver = MagicMock()
        self.action("stop_day", "office", make_driver=lambda: driver).perform()
        driver.get.assert_any_call(TARGET.login_url)
        driver.quit.assert_called_once()

    def test_no_browser_or_login_configured(self):
        a = ClockAction("start_day", "office", activity_ids=IDS, say=self.said)
        with self.assertRaisesRegex(RuntimeError, "no browser configured"):
            a._new_driver()
        with self.assertRaisesRegex(RuntimeError, "no login configured"):
            a._login_driver(MagicMock())
        with self.assertRaisesRegex(RuntimeError, "no HTTP clock configured"):
            a._new_http_clock()

    def test_after_lunch_without_pause_explains_and_raises(self):
        driver = MagicMock()
        driver.page_source = "<html>page</html>"

        def find_element(by, value):
            if by == "xpath" and "_stini" in value:
                raise NoSuchElementException("missing")
            button = MagicMock()
            button.get_attribute.return_value = " Pausar "
            return button
        driver.find_element.side_effect = find_element
        with self.assertRaises(NoSuchElementException):
            self.action("after_lunch", "office", driver).perform()
        self.assertEqual(len(self.html_files()), 1)
        self.assertIn("'Pausar'", self.said.text())
        self.assertIn("no lunch break to resume", self.said.text())
        driver.quit.assert_called_once()

    def test_button_never_appears_saves_diagnostics_and_raises(self):
        driver = MagicMock()
        driver.find_elements.return_value = []
        driver.page_source = "<html>page</html>"
        driver.find_element.side_effect = NoSuchElementException("missing")
        a = self.action("start_day", "home", driver)
        a.retry_budget_seconds = 0
        with self.assertRaises(NoSuchElementException):
            a.perform()
        self.assertEqual(len(self.html_files()), 1)
        driver.save_screenshot.assert_called_once()
        driver.quit.assert_called_once()
        self.assertIn("Button not found after", self.said.text())

    def test_each_action_clicks_its_buttons(self):
        cases = [("start_day", "office", 1, ['//*[@id="buttonsRegBox"]/div/div/button']),
                 ("start_day", "home", 2, ['//*[@id="buttonsRegBox"]/div/button[@data-toggle="dropdown"]',
                                           '//*[@id="_ststart" and @name="1293"]']),
                 ("lunch_break", "office", 2, ['//*[@id="buttonsRegBox"]/div/div/button', '//*[@id="_stpause"]']),
                 ("after_lunch", "office", 2, ['//*[@id="buttonsRegBox"]/div/div/button/div/div[2]/h2',
                                               '//a[@id="_stini" and @name="1"]']),
                 ("after_lunch", "home", 2, ['//a[@id="_stini" and @name="1293"]']),
                 ("stop_day", "office", 2, ['//*[@id="_ststop"]'])]
        for action_type, location, clicks, xpaths in cases:
            with self.subTest(action=action_type, location=location):
                driver = MagicMock()
                driver.find_element.return_value.get_attribute.return_value = "Iniciar"
                self.action(action_type, location, driver).perform()
                self.assertEqual(driver.find_element.return_value.click.call_count, clicks)
                for xpath in xpaths:
                    driver.find_element.assert_any_call("xpath", xpath)
                driver.quit.assert_called_once()


class TestFollowUps(Case):
    """The action is already recorded: a follow-up failure must never raise."""

    def run_after(self, telegram=True, slack=True, status=True, trip_end=None, secrets=()):
        tg, sl, st = MagicMock(name="telegram"), MagicMock(name="slack"), MagicMock()
        tg.name, sl.name = "telegram", "slack"
        for mock, effect in ((tg.send, telegram), (sl.send, slack), (st.set_status, status)):
            if isinstance(effect, BaseException) or (isinstance(effect, type) and issubclass(effect, BaseException)):
                mock.side_effect = effect
            else:
                mock.return_value = effect
        a = self.action("start_day", "office", MagicMock(), channels=lambda: [tg, sl],
                        status_updater=(lambda: st) if status is not None else None,
                        business_trip_end=(lambda: trip_end), secrets=secrets)
        a.after_action()
        return tg, sl, st, self.said.text()

    def test_every_channel_gets_the_message_and_the_status_is_set(self):
        tg, sl, st, out = self.run_after()
        tg.send.assert_called_once_with("Checked in at office")
        sl.send.assert_called_once_with("Checked in at office")
        st.set_status.assert_called_once_with("Working at office", ":office:", 0)
        self.assertNotIn("WARNING", out)

    def test_a_business_trip_keeps_its_status_for_every_action(self):
        trip_end = datetime.date(2026, 8, 22)
        expiration = int(datetime.datetime.combine(trip_end, datetime.time(23, 59)).timestamp())
        for action_type in ACTIONS:
            with self.subTest(action=action_type):
                st = MagicMock()
                self.action(action_type, "office", MagicMock(), status_updater=lambda st=st: st,
                            business_trip_end=lambda: trip_end).after_action()
                st.set_status.assert_called_once_with("On a business trip", ":airplane:", expiration)

    def test_a_channel_exception_does_not_stop_the_others(self):
        tg, sl, st, out = self.run_after(telegram=RuntimeError("boom"))
        sl.send.assert_called_once()
        st.set_status.assert_called_once()
        self.assertIn("WAS recorded", out)

    def test_a_channel_returning_false_is_reported(self):
        _, _, _, out = self.run_after(slack=False)
        self.assertIn("follow-ups failed: slack", out)

    def test_a_status_failure_is_reported(self):
        for status in (False, RuntimeError("x")):
            with self.subTest(status=status):
                self.said.clear()
                _, _, _, out = self.run_after(status=status)
                self.assertIn("slack status", out)

    def test_no_status_updater_is_not_a_failure(self):
        _, _, _, out = self.run_after(status=None)
        self.assertNotIn("WARNING", out)

    def test_everything_failing_still_does_not_raise(self):
        _, _, _, out = self.run_after(telegram=OSError("a"), slack=OSError("b"), status=OSError("c"))
        self.assertIn("WARNING: the clock action WAS recorded", out)

    def test_error_text_does_not_leak_secrets(self):
        _, _, _, out = self.run_after(status=RuntimeError("failed with xoxp-test"), secrets=("xoxp-test",))
        self.assertNotIn("xoxp-test", out)

    def test_perform_returns_normally_when_a_notification_fails(self):
        tg = MagicMock()
        tg.name = "telegram"
        tg.send.side_effect = OSError("down")
        record, log_run = MagicMock(), MagicMock()
        a = self.action("start_day", "office", MagicMock(), channels=lambda: [tg], record=record, log_run=log_run)
        self.assertTrue(a.perform())
        record.assert_called_once_with("start_day", "office", "browser")
        outcome, output = log_run.call_args.args[2:]
        self.assertIn("recorded with the browser", outcome)
        self.assertIn("Clicking button 1", output)


class TestLoginBudget(Case):

    def test_persistent_rejection_stops_at_the_run_budget(self):
        driver = MagicMock()
        driver.find_elements.return_value = []
        driver.current_url = TARGET.login_url
        driver.page_source = "<html></html>"
        login = MagicMock(side_effect=[driver] + [WebDriverException("rejected")] * 50)
        with self.assertRaises(LoginBudgetExceeded):
            self.action("start_day", "office", driver, login=login).perform()
        self.assertEqual(login.call_count, actions.MAX_LOGINS_PER_RUN)
        self.assertIn("Login budget spent", self.said.text())
        driver.quit.assert_called_once()
        self.assertLessEqual(driver.save_screenshot.call_count, actions.MAX_DIAGNOSTICS_PER_RUN)

    def test_diagnostics_capped_per_run(self):
        driver = MagicMock()
        driver.page_source = "<html></html>"
        a = self.action("start_day", "office", driver)
        for _ in range(10):
            a._save_diagnostics()
        self.assertEqual(driver.save_screenshot.call_count, actions.MAX_DIAGNOSTICS_PER_RUN)


class TestAlreadyStartedGuard(Case):

    def run_with(self, label):
        driver = MagicMock()
        driver.page_source = "<html></html>"
        driver.find_element.return_value.get_attribute.return_value = label
        a = self.action("start_day", "office", driver)
        with patch.object(ClockAction, "after_action") as after:
            try:
                a.perform()
                raised = None
            except ActionNotApplicable as e:
                raised = e
        return driver, after, raised

    def test_a_started_day_is_not_clicked_and_not_notified(self):
        for label in (" Pausar ", "pausar jornada", "Reanudar", "  REANUDAR\n"):
            with self.subTest(label=label):
                self.said.clear()
                driver, after, raised = self.run_with(label)
                self.assertIsNotNone(raised)
                driver.find_element.return_value.click.assert_not_called()
                after.assert_not_called()
                self.assertIn("already started", self.said.text())
                driver.quit.assert_called_once()

    def test_not_started_or_unreadable_is_clicked(self):
        for label in ("Iniciar", "  iNICIAR  jornada", "", "Something new", MagicMock()):
            with self.subTest(label=label):
                driver, after, raised = self.run_with(label)
                self.assertIsNone(raised)
                driver.find_element.return_value.click.assert_called_once()
                after.assert_called_once()

    def test_page_state_when_the_button_is_missing(self):
        driver = MagicMock()
        driver.find_element.side_effect = WebDriverException("gone")
        self.assertEqual(self.action("start_day", "office", driver)._page_state(), "unknown")


class TestValidation(Case):

    def test_unknown_action_and_location(self):
        with self.assertRaisesRegex(ValueError, "Unknown action_type 'nap'"):
            ClockAction("nap", "office", activity_ids=IDS)
        with self.assertRaisesRegex(ValueError, "Unknown location 'mars'"):
            ClockAction("start_day", "mars", activity_ids=IDS)

    def test_every_combination_has_selectors(self):
        for action_type in ACTIONS:
            for location in LOCATIONS:
                self.assertTrue(ClockAction(action_type, location, activity_ids=IDS).selectors)

    def test_message_for_an_unknown_action(self):
        self.assertEqual(actions.message_for("nap", "office"), "Clock action completed")
        self.assertEqual(actions.status_for("nap", "office"), ("Working", ":computer:", 0))


class TestDiagnostics(Case):

    def mode(self, path):
        return os.stat(path).st_mode & 0o777

    def test_redacts_the_token_and_is_private(self):
        driver = MagicMock()
        driver.page_source = ('<form><input name="__RequestVerificationToken" type="hidden" '
                              'value="SECRETVALUE" /><p>hello</p></form>')
        self.action("start_day", "office", driver)._save_diagnostics()
        self.assertEqual(self.mode(self.diag_dir), 0o700)
        (name,) = self.html_files()
        path = os.path.join(self.diag_dir, name)
        self.assertEqual(self.mode(path), 0o600)
        with open(path) as f:
            html = f.read()
        self.assertNotIn("SECRETVALUE", html)
        self.assertIn('value="<redacted>"', html)

    def test_pruned_to_the_newest(self):
        os.makedirs(self.diag_dir)
        for i, mtime in enumerate((1000, 2000, 3000)):
            path = os.path.join(self.diag_dir, f"2020010{i}-000000-start_day.html")
            open(path, "w").close()
            os.utime(path, (mtime, mtime))
        open(os.path.join(self.diag_dir, "notes.txt"), "w").close()  # not ours: never deleted
        driver = MagicMock()
        driver.page_source = "<html></html>"
        a = self.action("start_day", "office", driver)
        a.max_diagnostics_files = 2
        a._save_diagnostics()
        left = sorted(os.listdir(self.diag_dir))
        self.assertEqual(len(left), 3)
        self.assertIn("notes.txt", left)
        self.assertIn("20200102-000000-start_day.html", left)

    def test_no_dir_saves_nothing_and_a_failure_is_only_said(self):
        driver = MagicMock()
        self.action("start_day", "office", driver, diagnostics_dir=None)._save_diagnostics()
        driver.save_screenshot.assert_not_called()
        driver.page_source = "<html></html>"
        driver.save_screenshot.side_effect = OSError("disk full")
        self.action("start_day", "office", driver)._save_diagnostics()
        self.assertIn("Could not save diagnostics", self.said.text())
