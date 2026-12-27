"""Run with python3 -m unittest discover -s tests. No compositor needed."""

import io
import json
import os
import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "windows"))
Umbriel = plugin["UmbrielSwitcher"]
scope = Umbriel.follow.__globals__


def ws(id, index, output, active=False, focused=False, name=""):
    return {"id": id, "index": index, "output": output, "name": name or str(index), "named": bool(name),
            "active": active, "focused": focused}


def win(id, workspace, **more):
    return {"id": id, "app_id": id, "title": id.upper(), "workspace": workspace, "floating": False, "urgent": False, "focused": False, **more}


EVENTS = [
    {"event": "workspaces", "data": [ws("w1", 1, "A", True, True, "web"), ws("w2", 2, "A"), ws("w3", 1, "B", True)]},
    {"event": "windows", "data": [win("b", "w1", focused=True), win("c", "w3", urgent=True), win("a", "w2", floating=True)]},
]


class UmbrielTest(unittest.TestCase):
    def setUp(self):
        self.sent = []
        lines = [json.dumps(e).encode() for e in EVENTS]
        conn = type("Stream", (), {"write": lambda s, b: None, "flush": lambda s: None,
                                   "__iter__": lambda s: iter(lines)})()
        patcher = patch.dict(scope, desktop_index=lambda: ({}, {}, {}), connect=lambda path: (None, conn),
                             umbriel_action=lambda name, **args: self.sent.append((name, args)))
        patcher.start()
        self.addCleanup(patcher.stop)
        env = patch.dict(os.environ, UMBRIEL_SOCKET="x")
        env.start()
        self.addCleanup(env.stop)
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

    def test_nothing_is_current_once_its_workspace_is_hidden(self):
        self.assertEqual(self.mode.focused, "b")
        self.mode.show(list(self.mode.windows.values()),
                       [{**w, "is_active": w["id"] != "w1"} for w in self.mode.workspaces.values()])
        self.assertIsNone(self.mode.focused)

    def test_a_workspace_that_is_gone(self):
        self.assertEqual(self.mode.activate("c", "ws:w9"), "that workspace is gone")
        self.assertEqual(self.sent, [])


SWAY_SPACES = [{"id": 5, "num": 1, "name": "1", "output": "A", "visible": True, "focused": True},
               {"id": 6, "num": 2, "name": "2: web", "output": "B", "visible": True, "focused": False}]
SWAY_TREE = {"id": 1, "type": "root", "name": "root", "focus": [2, 3, 9], "nodes": [
    {"id": 9, "type": "output", "name": "__i3", "focus": [90], "nodes": [
        {"id": 90, "type": "workspace", "name": "__i3_scratch", "focus": [91], "nodes": [], "floating_nodes": [
            {"id": 91, "type": "floating_con", "name": "S", "pid": 4, "app_id": "s", "focus": []}]}]},
    {"id": 3, "type": "output", "name": "B", "focus": [6], "nodes": [
        {"id": 6, "type": "workspace", "name": "2: web", "focus": [60], "nodes": [
            {"id": 60, "type": "con", "name": "W", "pid": 3, "app_id": None, "urgent": True, "focus": [],
             "window_properties": {"class": "w"}}]}]},
    {"id": 2, "type": "output", "name": "A", "focus": [5], "nodes": [
        {"id": 5, "type": "workspace", "name": "1", "focus": [50], "nodes": [
            {"id": 50, "type": "con", "name": None, "focus": [52, 51], "nodes": [
                {"id": 51, "type": "con", "name": "X", "pid": 1, "app_id": "x", "focus": []},
                {"id": 52, "type": "con", "name": "Y", "pid": 2, "app_id": "y", "focus": []}]}]}]}]}
HYPR = {
    "j/clients": [
        {"address": "0x1", "class": "a", "initialClass": "", "title": "A", "workspace": {"name": "1", "id": 1},
         "floating": False, "focusHistoryID": 1, "mapped": True},
        {"address": "0x2", "class": "", "initialClass": "b", "title": "B", "workspace": {"name": "web"},
         "floating": True, "focusHistoryID": 0, "mapped": True},
        {"address": "0x3", "class": "c", "initialClass": "", "title": "C", "workspace": {"name": "special:m"},
         "floating": False, "focusHistoryID": 2, "mapped": True}],
    # 0.57 leaves out the id of named ones, older versions have a negative one
    "j/workspaces": [{"id": 1, "name": "1", "monitor": "A"}, {"name": "web", "monitor": "B"},
                     {"id": -98, "name": "special:m", "monitor": "A"}],
    "j/monitors": [
        {"name": "A", "focused": False, "activeWorkspace": {"name": "1"}, "specialWorkspace": {"name": ""}},
        {"name": "B", "focused": True, "activeWorkspace": {"name": "web"}, "specialWorkspace": {"name": ""}}],
}


class RecentTest(unittest.TestCase):
    def mode(self, name, **mocks):
        patcher = patch.dict(scope, desktop_index=lambda: ({}, {}, {}), **mocks)
        patcher.start()
        self.addCleanup(patcher.stop)
        mode = plugin[name]()
        mode.emit = Mock()
        mode.show(*mode.state())
        return mode, mode.emit.call_args.args[0]["items"]

    def sway(self, spaces=SWAY_SPACES, reply=({"success": True},)):
        self.sent = []

        def ipc(kind, body=""):
            if kind == scope["SWAY_COMMAND"]:
                self.sent.append(body)
                return list(reply)
            return spaces if kind == scope["SWAY_WORKSPACES"] else SWAY_TREE
        return self.mode("SwaySwitcher", sway=ipc)

    def test_sway_items(self):
        items = self.sway()[1]
        self.assertEqual([(i["id"], i["badge"], i["subtitle"]) for i in items], [
            ("52", "current", "Y · workspace 1 on A"), ("51", None, "X · workspace 1 on A"),
            ("60", "urgent", "W · 2: web on B"), ("91", None, "S · scratchpad · floating")])
        self.assertFalse(any("scratchpad" in a["title"] for i in items for a in i["actions"]))

    def test_sway_commands(self):
        mode = self.sway()[0]
        for act, cmd in ((None, "focus"), ("close", "kill"), ("float", "floating toggle"),
                         ("fullscreen", "focus, fullscreen toggle"),
                         ("ws:6", 'move --no-auto-back-and-forth container to workspace "2: web"'),
                         ("out:B", 'move --no-auto-back-and-forth container to workspace "2: web"'),
                         ("here", 'move --no-auto-back-and-forth container to workspace "1", focus')):
            with self.subTest(act):
                self.sent.clear()
                self.assertIsNone(mode.activate("51", act))
                self.assertEqual(self.sent, [f"[con_id=51] {cmd}"])
        mode = self.sway(reply=[{"success": False, "error": "No matching node."}])[0]
        self.assertEqual(mode.activate("7", None), "No matching node.")

    def test_nothing_is_current_on_an_empty_workspace(self):
        empty = [{**w, "focused": False} for w in SWAY_SPACES]
        items = self.sway(empty + [{"id": 7, "num": 3, "name": "3", "output": "A", "visible": True, "focused": True}])[1]
        self.assertEqual([i["badge"] for i in items], [None, None, "urgent", None])

    def test_sway_messages(self):
        f = io.BytesIO()
        plugin["sway_send"](f, 2, '["wïndow"]')
        f.seek(0)
        self.assertEqual(plugin["sway_read"](f), ["wïndow"])
        self.assertIsNone(plugin["sway_read"](f))

    def hyprland(self, classic=False):
        self.sent = []

        def ipc(request):
            if request.startswith("j/"):
                return json.dumps(HYPR[request])
            self.sent.append(request.removeprefix("dispatch "))
            return "Invalid dispatcher" if classic and "hl.dsp" in request else "ok"
        return self.mode("HyprlandSwitcher", hyprland=ipc)

    def test_hyprland_items(self):
        items = self.hyprland()[1]
        self.assertEqual([(i["id"], i["badge"], i["subtitle"]) for i in items], [
            ("0x2", "current", "B · web on B · floating"), ("0x1", None, "A · workspace 1 on A"),
            ("0x3", None, "C · special:m on A")])

    def test_hyprland_commands(self):
        for act, lua, classic in (
                (None, 'focus({window="address:0x1"})', "focuswindow address:0x1"),
                ("close", 'window.close({window="address:0x1"})', "closewindow address:0x1"),
                ("ws:web", 'window.move({workspace="name:web",window="address:0x1",follow=false})',
                 "movetoworkspacesilent name:web,address:0x1"),
                ("out:A", 'window.move({workspace="1",window="address:0x1",follow=false})',
                 "movetoworkspacesilent 1,address:0x1"),
                ("here", 'window.move({workspace="name:web",window="address:0x1",follow=true})',
                 "movetoworkspace name:web,address:0x1")):
            with self.subTest(act):
                mode = self.hyprland()[0]
                self.assertIsNone(mode.activate("0x1", act))
                self.assertEqual(self.sent, [f"hl.dsp.{lua}"])
                mode = self.hyprland(classic=True)[0]
                self.assertIsNone(mode.activate("0x1", act))
                self.assertEqual(self.sent, [f"hl.dsp.{lua}", classic])


if __name__ == "__main__":
    unittest.main()
