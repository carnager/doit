"""Run with python3 -m unittest discover -s tests. Needs no cotp, keyring or vault."""

import json
import os
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "cotp"))
scope = plugin["read_codes"].__globals__
ACCOUNTS = [{"issuer": "GitHub", "label": "me", "otp_code": "123456"},
            {"issuer": "GitHub", "label": "me", "otp_code": "654321"},
            {"issuer": "", "label": "bare", "otp_code": "VKN2Y"}]


def answer(out="", err="", code=0):
    return lambda cmd, **kw: subprocess.CompletedProcess(cmd, code, out, err)


class CotpTest(unittest.TestCase):
    def setUp(self):
        self.key, self.fed, self.said = [], [], []
        self.now = 1000 * 30
        fakes = {"recall": lambda: self.key[-1][0] if self.key else None,
                 "remember": lambda pw, secs: self.key.append((pw, secs)),
                 "forget": self.key.clear,
                 "feed": lambda cmd, text: self.fed.append((cmd[0], text)),
                 "notify": self.said.append}
        for p in (patch.dict(scope, fakes), patch("time.time", lambda: self.now),
                  patch("shutil.which", lambda name: f"/usr/bin/{name}"),
                  patch("subprocess.run", answer(json.dumps(ACCOUNTS)))):
            p.start()
            self.addCleanup(p.stop)

    def mode(self, *argv):
        m = plugin["Mode"](plugin["options"](list(argv)))
        m.sent = []
        m.emit = m.sent.append
        return m

    def opened(self, *argv):
        self.key.append(("secret", 600))
        m = self.mode(*argv)
        m.handle({"query": ""})
        m.refresh()
        m.show()
        return m

    def test_accounts_are_listed_with_their_codes(self):
        items = self.opened().sent[-1]["items"]
        self.assertEqual([(i["title"], i["subtitle"], i["badge"]) for i in items],
                         [("GitHub", "me", "123 456"), ("GitHub", "me", "654 321"), ("bare", None, "VKN2Y")])
        self.assertEqual(len({i["id"] for i in items}), 3)

    def test_the_vault_is_left_alone_until_the_mode_is_open(self):
        self.key.append(("secret", 600))
        self.assertIsNone(self.mode().password)

    def test_a_locked_vault_offers_to_unlock(self):
        m = self.mode()
        m.handle({"query": "git"})
        m.refresh()
        m.show()
        self.assertEqual([i["id"] for i in m.sent[-1]["items"]], ["unlock"])

    def test_enter_and_tab_copy_or_type_the_code_as_it_is_now(self):
        for argv, action, want in (([], None, "wl-copy"), ([], "type", "wtype"),
                                   (["--type"], None, "wtype"), (["--type"], "copy", "wl-copy")):
            with self.subTest(argv=argv, action=action):
                m = self.opened(*argv)
                id = m.accounts[1]["id"]
                now = [dict(a, otp_code="000111") for a in ACCOUNTS]
                with patch("subprocess.run", answer(json.dumps(now))):
                    m.handle({"activate": {"id": id, "action": action}, "query": ""})
                self.assertEqual(self.fed[-1], (want, "000111"))

    def test_codes_are_read_again_when_they_may_have_changed(self):
        m = self.opened()
        with patch.object(m, "read") as read:
            for second, reads in ((9, 0), (10, 1), (14, 1), (15, 2), (30, 3)):
                self.now = 1000 * 30 + second
                m.refresh()
                self.assertEqual(read.call_count, reads, second)

    def test_the_password_is_kept_only_as_long_as_asked(self):
        self.opened("--remember", "5")
        self.assertEqual(self.key[-1], ("secret", 300))
        self.key.clear()
        m = self.mode("--remember", "0")
        m.handle({"query": ""})
        m.handle({"activate": {"id": "unlock"}, "query": "secret"})
        self.assertEqual((m.password, self.key), ("secret", []))

    def test_locking_forgets_the_password(self):
        m = self.opened()
        m.handle({"activate": {"id": m.accounts[0]["id"], "action": "lock"}, "query": ""})
        m.show()
        self.assertEqual((m.password, m.accounts, self.key), (None, [], []))
        self.assertEqual(m.sent[-1]["items"][0]["id"], "unlock")

    def test_a_changed_password_locks_and_other_errors_are_shown(self):
        with patch("subprocess.run", answer("Wrong password\n", code=255)):
            self.assertEqual(self.opened().sent[-1]["items"][0]["id"], "unlock")
        with patch("subprocess.run", answer(err="An error occurred: Missing PIN\n", code=254)):
            self.assertEqual(self.opened().sent[-1]["items"][0]["subtitle"], "An error occurred: Missing PIN")

    def test_the_password_is_typed_hidden_and_only_once(self):
        m = self.mode()
        m.handle({"query": ""})
        self.assertIs(m.sent[-1]["password"], True)
        unlock = lambda typed: m.handle({"activate": {"id": "unlock", "action": None}, "query": typed})
        with patch("subprocess.run", answer("Wrong password\n", code=255)):
            unlock("nope")
        self.assertEqual(m.sent[-2:], [{"password": True, "placeholder": "Wrong password, try again"}, {"set_query": ""}])
        self.assertEqual((m.password, self.key), (None, []))
        unlock("secret")
        self.assertIs(m.sent[-1]["password"], False)
        self.assertEqual(self.key, [("secret", 600)])
        m.show()
        self.assertEqual(len(m.sent[-1]["items"]), 3)
        self.assertNotIn("secret", json.dumps(m.sent))

    def test_a_doit_that_cannot_hide_the_password_is_refused(self):
        with patch.dict(os.environ, {"DOIT_FEATURES": ""}):
            self.assertIn("too old", plugin["missing"]()[0]["title"])

    def test_no_vault_never_starts_cotp(self):
        with tempfile.TemporaryDirectory() as home, \
                patch.dict(os.environ, {"HOME": home, "XDG_DATA_HOME": home, "COTP_DB_PATH": "", "DOIT_FEATURES": "password"}):
            self.assertIn("no cotp vault", plugin["missing"]()[0]["title"])


if __name__ == "__main__":
    unittest.main()
