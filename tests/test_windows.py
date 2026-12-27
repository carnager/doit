"""Run with python3 -m unittest discover -s tests. No compositor needed."""

import json
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "niri-windows"))
Umbriel = plugin["UmbrielSwitcher"]
scope = Umbriel.follow.__globals__


def ws(id, index, output, active=False, focused=False, name=""):
    return {"id": id, "index": index, "output": output, "name": name or str(index), "named": bool(name),
            "active": active, "focused": focused}


def win(id, workspace, **more):
    return {"id": id, "app_id": id, "title": id.upper(), "workspace": workspace, "floating": False, "urgent": False, **more}


EVENTS = [
    {"event": "workspaces", "data": [ws("w1", 1, "A", True, True, "web"), ws("w2", 2, "A"), ws("w3", 1, "B", True)]},
    {"event": "windows", "data": [win("b", "w1"), win("c", "w3", urgent=True), win("a", "w2", floating=True)]},
]


class UmbrielTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        lines = [json.dumps(e).encode() for e in EVENTS]
        conn = type("Stream", (), {"write": lambda s, b: None, "flush": lambda s: None,
                                   "__iter__": lambda s: iter(lines)})()
        patcher = patch.dict(scope, desktop_index=lambda: ({}, {}, {}), connect=lambda var: (None, conn),
                             umbriel_action=lambda name, **args: self.sent.append((name, args)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mode = Umbriel()
        self.mode.emit = Mock()
        self.mode.follow()

    def test_items(self):
        items = self.mode.emit.call_args.args[0]["items"]
        self.assertEqual([(i["id"], i["badge"], i["subtitle"]) for i in items], [
            ("b", "current", "B · web on A"),
            ("c", "urgent", "C · workspace 1 on B"),
            ("a", None, "A · workspace 2 on A · floating")])

    def test_moving_focuses_the_window_and_goes_back(self):
        silent = "window-move-to-workspace-silent"
        for act, move, target, back in (("ws:w2", silent, (2, "A"), True), ("out:A", silent, (1, "A"), True),
                                        ("here", "window-move-to-workspace", (1, "A"), False)):
            with self.subTest(act):
                self.sent.clear()
                self.assertIsNone(self.mode.activate("c", act))
                want = [("window-focus", {"window": "c"}), (move, {"workspace": target[0], "output": target[1]})]
                self.assertEqual(self.sent, want + [("window-focus", {"window": "b"})] * back)

    def test_a_workspace_that_is_gone(self):
        self.assertEqual(self.mode.activate("c", "ws:w9"), "that workspace is gone")
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
