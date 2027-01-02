"""Run with python3 -m unittest discover -s tests. Needs no server or mpv."""

import json
import runpy
import stat
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "stash"))
scope = plugin["play"].__globals__
KEY = "k3y"
PERFORMERS = [
    {"id": "1", "name": "Ada", "disambiguation": "", "alias_list": ["Countess"], "scene_count": 3,
     "image_path": "http://elsewhere:1/performer/1/image?t=170"},
    {"id": "2", "name": "Ada", "disambiguation": "the other", "alias_list": [], "scene_count": 1,
     "image_path": "http://elsewhere:1/performer/2/image?t=1&default=true"},
    {"id": "3", "name": "Empty", "disambiguation": "", "alias_list": [], "scene_count": 0, "image_path": None},
]
SCENES = [
    {"id": "10", "title": "First", "date": "2024-05-01", "files": [{"basename": "a.mp4", "duration": 3720.4}],
     "paths": {"screenshot": None}, "studio": {"name": "Studio"}, "performers": [{"name": "Ada"}]},
    {"id": "11", "title": "", "date": None, "files": [{"basename": "b.c.mp4", "duration": 60}],
     "paths": {"screenshot": None}, "studio": None, "performers": [{"name": "Ada"}, {"name": "Bo"}]},
    {"id": "12", "title": "two\nlines", "date": None, "files": [],
     "paths": {"screenshot": None}, "studio": None, "performers": []},
]


class Server(BaseHTTPRequestHandler):
    tags = {"Has Folder": "7", "Favorite": "8"}
    asked = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.headers.get("ApiKey") != KEY:
            self.send_response(401)
            self.end_headers()
            return
        v = body["variables"]
        if "findTags" in body["query"]:
            data = {"findTags": {"tags": [{"id": self.tags[v["name"]]}] if v["name"] in self.tags else []}}
        elif "findPerformers" in body["query"]:
            self.asked.append(v)
            data = {"findPerformers": {"performers": PERFORMERS}}
        else:
            self.asked.append(v)
            data = {"findScenes": {"count": len(SCENES), "scenes": SCENES}}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"data": data}).encode())


class StashTest(unittest.TestCase):
    handler = Server

    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), cls.handler)
        threading.Thread(target=cls.http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.sent, self.detached = [], []
        self.config(KEY)
        Server.asked = []
        for p in (patch.dict(scope, CONFIG=str(self.dir / "stash.toml"), CACHE=str(self.dir), WORKERS=0,
                             IMAGES=str(self.dir / "images"), detach=lambda *a: self.detached.append(a)),
                  patch.dict("os.environ", XDG_RUNTIME_DIR=str(self.dir)),
                  patch.object(plugin["Mode"], "emit", lambda _, *objs: self.sent.extend(objs))):
            p.start()
            self.addCleanup(p.stop)

    def config(self, key, more=""):
        port = self.http.server_address[1]
        (self.dir / "stash.toml").write_text(f'server = "http://127.0.0.1:{port}/"\napi_key = "{key}"\n{more}')

    def mode(self, query=""):
        m = plugin["Mode"]()
        m.query = query
        m.refresh()
        return m

    def items(self):
        return next(o["items"] for o in reversed(self.sent) if "items" in o)

    def open_scenes(self, m, who, query):
        m.scenes[who] = None
        m.query = query
        m.fetch_scenes(who)
        return self.items()

    def play(self, *args, **kw):
        """What mpv is started with: the ids in order, and its files."""
        seen = {}

        def mpv(cmd, **_):
            seen["cmd"] = cmd
            for a in cmd[1:]:
                f = Path(a.partition("=")[2])
                seen[f.name] = f.read_text()
                seen["mode"] = stat.S_IMODE(f.parent.stat().st_mode)
            return subprocess.CompletedProcess(cmd, 0)

        with patch.object(scope["subprocess"], "run", mpv):
            plugin["play"](*args, **kw)
        ids = [line.split("/")[-2] for line in seen["scenes.m3u"].splitlines() if line.startswith("http")]
        return ids, seen

    def test_home_is_favorites_then_performers_with_scenes(self):
        self.mode()
        items = self.items()
        self.assertEqual([i["title"] for i in items], ["Favorite scenes", "Ada", "Ada (the other)"])
        self.assertEqual({i["verb"] for i in items}, {"Shuffle play"})
        self.assertEqual([i["actions"][0]["set_query"] for i in items],
                         ["Favorite scenes › ", "Ada › ", "Ada (the other) › "])
        self.assertTrue(all(i["actions"][0]["direct"] for i in items))
        self.assertEqual(Server.asked[0]["where"], {"tags": {"value": ["7"], "modifier": "INCLUDES"}})

    def test_enter_shuffles_and_a_scene_plays_from_there(self):
        m = self.mode()
        m.activate("favorites")
        m.activate("2")
        items = self.open_scenes(m, "2", "Ada (the other) › fi")
        self.assertEqual(Server.asked[-1]["where"], {"performers": {"value": ["2"], "modifier": "INCLUDES"}})
        self.assertEqual([i["title"] for i in items], ["First", "b.c", "two\nlines"])
        self.assertEqual(items[0]["subtitle"], "Studio · 2024-05-01 · 1h 02m")
        self.assertEqual(items[1]["subtitle"], "Ada, Bo · 1 min")
        m.activate(items[1]["id"])
        self.assertEqual(self.detached, [("--shuffle", "favorites"), ("--shuffle", "2"), ("--play", "2", "11")])

    def test_playlist(self):
        self.assertEqual(self.play("1", first="11")[0], ["11", "12"])
        with patch.object(scope["random"], "shuffle", lambda x: x.reverse()):
            ids, seen = self.play("favorites", shuffle=True)
        self.assertEqual(ids, ["12", "11", "10"])
        self.assertEqual(Server.asked[-1]["filter"]["per_page"], -1)
        self.assertEqual(Server.asked[-1]["where"], {"tags": {"value": ["8"], "modifier": "INCLUDES"}})
        self.assertIn("#EXTINF:-1,two lines\n", seen["scenes.m3u"])

    def test_the_key_is_only_in_a_private_file(self):
        _, seen = self.play("1")
        self.assertIn(f"ApiKey: {KEY}", seen["mpv.conf"])
        self.assertNotIn(KEY, " ".join(seen["cmd"]) + seen["scenes.m3u"])
        self.assertEqual(seen["mode"], 0o700)
        self.assertEqual(list(self.dir.glob("doit-stash-*")), [], "removed afterwards")

    def test_images_come_from_the_configured_server(self):
        m, missing = self.mode(), []
        m.home_items(missing)
        self.assertEqual([p for p, _ in missing], ["/performer/1/image?t=170"], "not the stand-in")

    def test_problems_are_shown(self):
        self.config("wrong")
        self.mode()
        self.assertIn("api_key", self.items()[0]["subtitle"])
        self.config(KEY, 'performer_tag = "Nope"\nfavorite_tag = "Nope"')
        self.mode()
        self.assertIn("Nope", self.items()[0]["subtitle"])
        with self.assertRaises(plugin["StashError"]):
            plugin["play"]("favorites", shuffle=True)

    def test_the_cache_is_for_one_server(self):
        self.mode()
        self.assertEqual(len(plugin["Mode"]().home["performers"]), 2)
        (self.dir / "stash.toml").write_text('server = "http://other"')
        self.assertIsNone(plugin["Mode"]().home)

    def test_the_server_is_left_alone_until_the_mode_is_opened(self):
        with patch("sys.stdin", []):
            plugin["Mode"]().run()
        self.assertEqual((Server.asked, self.sent), ([], [{"activations": True, "prompt": "stash"}]))


class WaterfallServer(BaseHTTPRequestHandler):
    asked = []
    scenes = [{"id": n, "title": f"Clip {n}", "duration": 90, "previewAt": 5, "performers": [{"id": 1, "name": "Ada"}]}
              for n in range(1, 451)]

    def log_message(self, *args):
        pass

    def do_GET(self):
        url = urlsplit(self.path)
        q = dict(parse_qsl(url.query))
        self.asked.append((url.path, q, self.headers.get("ApiKey")))
        if url.path == "/api/performers":
            data = {"items": [{"id": 1, "name": "Ada", "scenes": 450, "image": 170, "folder": True},
                              {"id": 2, "name": "Guest", "scenes": 1, "image": 0, "folder": False}], "nobody": 0}
        else:
            at = int(q["offset"])
            data = {"total": len(self.scenes), "items": self.scenes[at:at + min(200, int(q["limit"]))]}
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


class WaterfallTest(StashTest):
    """The same mode with the other server."""

    handler = WaterfallServer

    def config(self, key, more=""):
        WaterfallServer.asked = []
        port = self.http.server_address[1]
        (self.dir / "stash.toml").write_text(
            f'type = "waterfall"\nserver = "http://127.0.0.1:{port}"\napi_key = "{key}"\n{more}')

    def test_home_is_favorites_then_performers_with_scenes(self):
        m, missing = self.mode(), []
        self.assertEqual([i["title"] for i in self.items()], ["Favorite scenes", "Ada"])
        m.home_items(missing)
        self.assertEqual([p for p, _ in missing], ["/api/performers/1/image?v=170"])
        self.assertTrue(all(key is None for _, _, key in WaterfallServer.asked), "Stash's key stays here")

    def test_enter_shuffles_and_a_scene_plays_from_there(self):
        m = self.mode()
        items = self.open_scenes(m, "1", "Ada › ")
        self.assertEqual([i["title"] for i in items], [f"Clip {n}" for n in range(1, 451)], "all pages")
        self.assertEqual(WaterfallServer.asked[-1][1],
                         {"performer": "1", "sort": "new", "offset": "400", "limit": "200"})
        self.assertEqual(items[0]["subtitle"], "2 min")
        m.activate(items[1]["id"])
        self.assertEqual(self.detached, [("--play", "1", "2")])

    def test_playlist(self):
        ids, seen = self.play("1", first="449")
        self.assertEqual(ids, ["449", "450"])
        self.assertIn(f"http://127.0.0.1:{self.http.server_address[1]}/api/scenes/449/file\n", seen["scenes.m3u"])
        self.assertEqual(seen["mpv.conf"], "")
        self.play("favorites", shuffle=True)
        self.assertEqual(WaterfallServer.asked[-1][1]["fav"], "1")

    def test_problems_are_shown(self):
        (self.dir / "stash.toml").write_text('type = "other"')
        with self.assertRaises(plugin["StashError"]):
            plugin["connect"]()

    def test_the_server_is_left_alone_until_the_mode_is_opened(self):
        super().test_the_server_is_left_alone_until_the_mode_is_opened()
        self.assertEqual(WaterfallServer.asked, [])

    def test_the_cache_is_for_one_server(self):
        self.mode()
        self.assertEqual(len(plugin["Mode"]().home["performers"]), 1)

    # Stash only
    test_the_key_is_only_in_a_private_file = None
    test_images_come_from_the_configured_server = None


if __name__ == "__main__":
    unittest.main()
