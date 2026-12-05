"""Telegram, Slack and the Slack status: failures, hints and scrubbing.

Ported from the cron scripts' tests (tests/test_notifications.py, removed with
the cron path, D-031), against checkin.core.notify directly."""
import unittest
from unittest.mock import MagicMock, patch

import requests

from checkin.core.notify import NotificationManager, SlackChannel, SlackStatusUpdater, TelegramChannel, scrub

POST = "checkin.core.notify.requests.post"


def reply(status=200, json=None, text=""):
    r = MagicMock()
    r.status_code, r.ok, r.text = status, 200 <= status < 300, text or str(json)
    if json is None:
        r.json.side_effect = ValueError("not JSON")
    else:
        r.json.return_value = json
    return r


class Said(list):
    def __call__(self, *args, **kwargs):
        self.append(" ".join(str(a) for a in args))

    def text(self):
        return "\n".join(self)


class TestTelegram(unittest.TestCase):

    def test_sent_skipped_and_failed(self):
        said = Said()
        with patch(POST, return_value=reply(200, {"ok": True})) as post:
            self.assertTrue(TelegramChannel("tok", "1", say=said).send("hi"))
        self.assertIn("/bottok/sendMessage", post.call_args.args[0])
        self.assertIsNone(TelegramChannel(None, "1", say=said).send("hi"))
        with patch(POST, return_value=reply(400, text="bad tok")):
            self.assertFalse(TelegramChannel("tok", "1", say=said).send("hi"))
        self.assertIn("status code 400", said.text())
        self.assertNotIn("bad tok", said.text())

    def test_a_network_error_is_scrubbed(self):
        said = Said()
        err = requests.ConnectionError("failed for https://api.telegram.org/botSECRET/sendMessage")
        with patch(POST, side_effect=err):
            self.assertFalse(TelegramChannel("SECRET", "1", say=said).send("hi"))
        self.assertNotIn("SECRET", said.text())


class TestSlackWebhook(unittest.TestCase):
    HOOK = "https://hooks.slack.com/services/T/B/secret"

    def test_sent_failed_and_network_error(self):
        said = Said()
        with patch(POST, return_value=reply(200, {})):
            self.assertTrue(SlackChannel(webhook_url=self.HOOK, say=said).send("hi"))
        with patch(POST, return_value=reply(500, text=f"error at {self.HOOK}")):
            self.assertFalse(SlackChannel(webhook_url=self.HOOK, say=said).send("hi"))
        with patch(POST, side_effect=requests.ConnectionError(f"no route to {self.HOOK}")):
            self.assertFalse(SlackChannel(webhook_url=self.HOOK, say=said).send("hi"))
        self.assertNotIn("secret", said.text())

    def test_nothing_configured_is_skipped(self):
        said = Said()
        self.assertIsNone(SlackChannel(say=said).send("hi"))
        self.assertIn("skipped", said.text())


class TestSlackApi(unittest.TestCase):

    def send(self, replies, **kw):
        said = Said()
        with patch(POST, side_effect=replies) as post:
            result = SlackChannel(say=said, **kw).send("hi")
        return result, said.text(), post

    def test_user_token_posts_to_its_own_dm(self):
        ok, out, post = self.send([reply(json={"ok": True, "user_id": "U1"}), reply(json={"ok": True})],
                                  token="xoxp-1")
        self.assertTrue(ok)
        self.assertEqual(post.call_args.kwargs["json"], {"channel": "U1", "text": "hi"})

    def test_bot_token_with_a_channel(self):
        ok, _, post = self.send([reply(json={"ok": True})], bot_token="xoxb-1", channel="C1")
        self.assertTrue(ok)
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer xoxb-1")

    def test_bot_token_with_nobody_to_send_to(self):
        ok, out, _ = self.send([], bot_token="xoxb-1")
        self.assertFalse(ok)
        self.assertIn("nobody to send to", out)

    def test_finding_the_user_fails(self):
        for replies, expected in (([reply(json={"ok": True})], "did not return a user_id"),
                                  ([reply(json={"ok": False, "error": "invalid_auth"})], "not accepted"),
                                  ([reply(json={"ok": False, "error": "missing_scope", "needed": "users:read"})],
                                   "find your user ID")):
            with self.subTest(expected=expected):
                ok, out, _ = self.send(replies, token="xoxp-1")
                self.assertFalse(ok)
                self.assertIn(expected, out)

    def test_post_errors_have_plain_hints(self):
        cases = [({"ok": False, "error": "missing_scope"}, "xoxb-1", "Bot Token Scopes"),
                 ({"ok": False, "error": "channel_not_found"}, "xoxb-1", "not a name"),
                 ({"ok": False, "error": "something_new xoxb-1"}, "xoxb-1", "something_new"),
                 ]
        for body, bot, expected in cases:
            with self.subTest(expected=expected):
                ok, out, _ = self.send([reply(json=body)], bot_token=bot, channel="C1")
                self.assertFalse(ok)
                self.assertIn(expected, out)
                self.assertNotIn("xoxb-1", out)
        ok, out, _ = self.send([reply(json={"ok": True, "user_id": "U1"}),
                                reply(json={"ok": False, "error": "missing_scope"})], token="xoxp-1")
        self.assertIn("User Token Scopes", out)

    def test_bad_replies(self):
        for r, expected in ((reply(502, text="<html>gateway xoxb-1</html>"), "non-JSON"),
                            (reply(500, json={"ok": True}), "HTTP 500")):
            with self.subTest(expected=expected):
                ok, out, _ = self.send([r], bot_token="xoxb-1", channel="C1")
                self.assertFalse(ok)
                self.assertIn(expected, out)
                self.assertNotIn("xoxb-1", out)
        ok, out, _ = self.send(requests.Timeout("slow xoxb-1"), bot_token="xoxb-1", channel="C1")
        self.assertIn("Timeout", out)
        self.assertNotIn("xoxb-1", out)


class TestManager(unittest.TestCase):

    def test_a_broken_channel_never_stops_the_others(self):
        said = Said()
        broken, good = MagicMock(), MagicMock()
        broken.name, good.name = "broken", "good"
        broken.send.side_effect = RuntimeError("bug")
        good.send.return_value = True
        manager = NotificationManager(say=said)
        manager.register_channel(broken)
        manager.register_channel(good)
        self.assertEqual(manager.notify("hi"), ["broken"])
        good.send.assert_called_once_with("hi")


class TestSlackStatus(unittest.TestCase):

    def test_needs_a_token(self):
        with self.assertRaises(ValueError):
            SlackStatusUpdater(None)

    def test_set_ok_refused_and_errors(self):
        said = Said()
        updater = SlackStatusUpdater("xoxp-1", say=said)
        with patch(POST, return_value=reply(json={"ok": True})) as post:
            self.assertTrue(updater.set_status("Working", ":office:", 0))
        self.assertEqual(post.call_args.kwargs["json"]["profile"]["status_text"], "Working")
        with patch(POST, return_value=reply(json={"ok": False, "error": "invalid_auth"})):
            self.assertFalse(updater.set_status("x", ":x:"))
        with patch(POST, return_value=reply(502, text="gateway")):
            self.assertFalse(updater.set_status("x", ":x:"))
        with patch(POST, side_effect=requests.ConnectionError("down xoxp-1")):
            self.assertFalse(updater.set_status("x", ":x:"))
        self.assertNotIn("xoxp-1", said.text())


class TestScrub(unittest.TestCase):

    def test_known_shapes_are_removed_even_when_not_given(self):
        text = scrub("https://api.telegram.org/bot123:abc/send hooks.slack.com/services/T/B/C xoxb-9-a")
        for secret in ("123:abc", "T/B/C", "xoxb-9-a"):
            self.assertNotIn(secret, text)
