"""Run with python3 -m unittest discover -s tests. No sound server or compositor needed."""

import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "sinker"))
scope = plugin["list_windows"].__globals__
SOCKETS = ("NIRI_SOCKET", "UMBRIEL_SOCKET", "SWAYSOCK", "HYPRLAND_INSTANCE_SIGNATURE", "SINKER_FOCUS")

NIRI = [{"id": 1, "app_id": "a", "title": "A", "pid": 11, "is_focused": False, "focus_timestamp": {"secs": 5, "nanos": 1}},
        {"id": 2, "app_id": "b", "title": "B", "pid": 12, "is_focused": False, "focus_timestamp": {"secs": 5, "nanos": 9}},
        {"id": 3, "app_id": None, "title": None, "pid": None, "is_focused": False, "focus_timestamp": None}]
UMBRIEL = [{"id": "f0", "app_id": "b", "title": "B", "pid": 12}, {"id": "0f", "app_id": "a", "title": "A", "pid": 11}]
SWAY = {"id": 1, "type": "root", "focus": [2], "nodes": [
    {"id": 2, "type": "output", "focus": [4, 3], "nodes": [
        {"id": 3, "type": "workspace", "focus": [30], "nodes": [
            {"id": 30, "pid": 13, "app_id": "c", "name": "C", "focus": []}]},
        {"id": 4, "type": "workspace", "focus": [40, 41], "nodes": [
            {"id": 41, "pid": 11, "app_id": "a", "name": "A", "focus": []}],
         "floating_nodes": [{"id": 40, "pid": 12, "app_id": None, "name": "B", "focus": [],
                             "window_properties": {"class": "b"}}]},
        {"id": 5, "type": "workspace", "focus": [], "nodes": []}]}]}
HYPRLAND = [{"address": "0xa", "class": "a", "title": "A", "pid": 11, "focusHistoryID": 1, "mapped": True},
            {"address": "0xb", "class": "", "initialClass": "b", "title": "B", "pid": 12, "focusHistoryID": 0, "mapped": True},
            {"address": "0xc", "class": "gone", "title": "", "pid": 13, "focusHistoryID": -1, "mapped": False}]


def sink(index, name):
    return {"index": index, "name": name, "desc": name}


class WindowsTest(unittest.TestCase):
    def windows(self, env, replies):
        clean = {k: v for k, v in os.environ.items() if k not in SOCKETS}
        with patch.dict(os.environ, {**clean, **env}, clear=True), \
                patch.dict(scope, run_json=lambda *argv: replies.get(argv[0])):
            return plugin["list_windows"]()

    def test_most_recently_focused_comes_first(self):
        for var, cmd, reply, want in (("NIRI_SOCKET", "niri", NIRI, ["b", "a", ""]),
                                      ("UMBRIEL_SOCKET", "umbriel", UMBRIEL, ["b", "a"]),
                                      ("SWAYSOCK", "swaymsg", SWAY, ["b", "a", "c"]),
                                      ("HYPRLAND_INSTANCE_SIGNATURE", "hyprctl", HYPRLAND, ["b", "a"])):
            with self.subTest(cmd):
                self.assertEqual([w["app_id"] for w in self.windows({var: "x"}, {cmd: reply})], want)

    def test_the_noted_window_wins(self):
        for var, cmd, reply, id in (("NIRI_SOCKET", "niri", NIRI, "1"), ("SWAYSOCK", "swaymsg", SWAY, "41"),
                                    ("HYPRLAND_INSTANCE_SIGNATURE", "hyprctl", HYPRLAND, "0xa")):
            with self.subTest(cmd):
                self.assertEqual(self.windows({var: "x", "SINKER_FOCUS": id}, {cmd: reply})[0]["app_id"], "a")

    def test_a_stale_variable_falls_through(self):
        self.assertEqual(self.windows({"NIRI_SOCKET": "old", "SWAYSOCK": "x"}, {"swaymsg": SWAY})[0]["app_id"], "b")
        self.assertEqual(self.windows({}, {}), [])

    def test_a_stream_goes_to_the_recent_window_of_its_process_or_name(self):
        wins = [{"id": i, "app_id": a, "title": "", "pid": p} for i, a, p in
                (("1", "kitty", 7), ("2", "brave-browser", 9), ("3", "brave-browser", 9), ("4", "org.gajim.Gajim", 8))]
        find = plugin["window_for"]
        with patch.dict(scope, ancestors=lambda pid: [pid, 9] if pid else []):
            self.assertEqual(find({"pid": 50, "names": {"kitty"}}, wins)["id"], "2")
            self.assertEqual(find({"pid": None, "names": {"gajim"}}, wins)["id"], "4")
            self.assertIsNone(find({"pid": None, "names": {"mpv"}}, wins))


class SinksTest(unittest.TestCase):
    def test_only_choice(self):
        only = plugin["only_choice"]
        a, b, c = sink(1, "a"), sink(2, "b"), sink(3, "c")
        on = lambda *ids: [{"sink": i} for i in ids]
        self.assertEqual(only(on(1), [a, b]), b)
        self.assertEqual(only(on(1, 1), [a, b]), b)
        self.assertEqual(only(on(3), [a]), a)           # on a hidden sink
        self.assertIsNone(only(on(1, 2), [a, b]))       # spread over both
        self.assertIsNone(only(on(1), [a, b, c]))
        self.assertIsNone(only(on(1), [a]))
        self.assertIsNone(only([], [a, b]))

    def test_hiding_survives_an_avahi_rename(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(scope, STORE=os.path.join(tmp, "doit", "sinker.json")):
            sinks = [sink(1, "tunnel.den-2.local.alsa_output.hdmi"), sink(2, "alsa_output.usb-2")]
            self.assertEqual(plugin["visible"](sinks), sinks)
            plugin["toggle_hidden"](sinks[0]["name"])
            self.assertEqual(plugin["visible"]([sink(1, "tunnel.den.local.alsa_output.hdmi"), sinks[1]]), sinks[1:])
            plugin["toggle_hidden"]("tunnel.den.local.alsa_output.hdmi")
            self.assertEqual(plugin["visible"](sinks), sinks)
            for bad in ("", "[]", '{"hidden": 3}'):
                Path(scope["STORE"]).write_text(bad)
                self.assertEqual(plugin["visible"](sinks), sinks)


if __name__ == "__main__":
    unittest.main()
