"""Run with python3 -m unittest discover -s tests. No Melody server needed."""

import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "melody"))
Mode = plugin["Mode"]
EngineError = plugin["EngineError"]
b64 = plugin["b64"]


def track(name, key):
    return {"title": name, "key": b64(key), "rating_hash": key, "artist": "Artist",
            "album": "Album", "duration_ms": 180000, "rating": 0}


def playlist(name, kind):
    return {"name": name, "id": name, "kind": kind, "tracks": 2}


def rows():
    return {"entries": [{"entry": k, "path": b64(k), "title": k} for k in "abc"],
            "list": "linked", "state": {"queue_revision": 5, "requests_revision": 8}}


class MelodyTest(unittest.TestCase):
    def setUp(self):
        with patch.dict(Mode.__init__.__globals__, Covers=Mock()):
            self.mode = Mode({})
        self.mode.engine = self.engine = Mock()
        self.mode.covers.icon.side_effect = lambda key, params, fallback: fallback
        self.mode.emit = Mock()

    def items(self):
        return self.mode.emit.call_args.args[0]["items"]

    def test_exact_music_before_substrings_and_controls(self):
        data = {"albums": [{"label": "Love Songs", "key": "album"}],
                "tracks": [track("Loved", "a"), track("Love", "b")], "artists": [],
                "state": {}, "outputs": [], "rules": [], "lists": []}
        items = self.mode.results("love", data)
        self.assertEqual(items[0]["title"], "Love")
        self.assertEqual(items[-1]["id"], "cmd:fav")
        self.assertEqual(self.mode.results("pause", data)[0]["id"], "cmd:toggle")

    def test_search_reuses_metadata(self):
        catalogues = [{"entries": []}] * 3
        self.engine.many.side_effect = [catalogues + [{"outputs": []}, {"rules": []}, {"lists": []}], catalogues]
        self.mode.search("creep")
        self.mode.search("creeping")
        self.assertEqual([m for m, _ in self.engine.many.call_args.args[0]], ["catalogue.query"] * 3)
        self.engine.call.assert_not_called()

    def test_exact_titles_outside_first_page_and_quoted_queries(self):
        song = track('Say "hello"', "one")
        other = track('Say "hello"', "two")
        self.engine.many.return_value = [
            {"entries": []}, {"entries": []}, {"entries": [song], "more": True},
            {"outputs": []}, {"rules": []}, {"lists": []}]
        self.engine.call.return_value = {"entries": [song, other]}
        results = self.mode.search(song["title"])
        self.assertEqual(self.engine.call.call_args.args[1]["query"], 'title IS "Say ""hello"""')
        self.assertEqual(results["tracks"], [song, other])

    def test_artist_and_title_outrank_album_mentions(self):
        cover = dict(track("Song", "cover"), artist="Other artist", album="A tribute to Artist")
        original = track("Song", "original")
        data = {"albums": [], "artists": [], "tracks": [cover, original],
                "state": {}, "outputs": [], "rules": [], "lists": []}
        self.assertEqual(self.mode.results("artist song", data)[0]["id"], "track:" + original["key"])

    def test_same_title_ratings_are_distinct_and_return_to_search(self):
        self.mode.query = "Artist song"
        a, b = [self.mode.track(track("Song", key)) for key in ("first", "second")]

        def picker(item):
            return next(x["set_query"] for x in item["actions"] if x.get("id") == "rate-track")

        self.assertNotEqual(picker(a), picker(b))
        self.mode.show(picker(a))
        self.mode.activate("rating:9", None, picker(a))
        self.engine.call.assert_called_once_with("catalogue.set_rating", {"hash": "first", "album": False, "rating": 9})
        self.mode.emit.assert_called_with({"set_query": "Artist song"})

    def test_album_grid_filter_and_play_from_original_index(self):
        album = {"key": "key", "label": "Album", "artist": "Group"}
        self.engine.call.side_effect = [{"entries": [album]},
                                        {"entries": [track("First", "1"), track("Second", "2")]}]
        artist = self.mode.artist({"key": b64("Group"), "label": "Group"})
        self.mode.show(artist["set_query"])
        meta = self.mode.emit.call_args_list[-2].args[0]
        self.assertEqual(meta["layout"], {"columns": "auto"})
        self.assertEqual(meta["scope"]["label"], "Group")
        grid_album = self.items()[1]
        self.assertEqual(grid_album["actions"][0]["id"], "play")
        self.mode.show(grid_album["set_query"])
        self.assertIsNone(self.mode.emit.call_args_list[-2].args[0]["layout"])
        self.mode.show(grid_album["set_query"] + "sec")
        self.assertEqual([t["title"] for t in self.items()], ["Second"])
        self.assertEqual(self.engine.call.call_count, 2)
        self.mode.place = Mock()
        self.mode.handlers[self.items()[0]["id"]](None)
        self.assertEqual(self.mode.place.call_args.args[2], 1)

    def test_playlists_include_saved_working_and_all_rules(self):
        rules = [{"id": str(i), "name": f"Mix {i}", "source": "rules"} for i in range(10)]
        self.engine.many.return_value = [{"lists": [playlist("W", "working"), playlist("S", "saved")]},
                                         {"rules": rules}]
        self.mode.show("playlist")
        self.assertEqual(len(self.items()), 12)
        self.assertEqual(self.items()[0]["title"], "S")
        self.assertEqual(self.mode.route(self.items()[-1]["set_query"])[0], "dynamic")
        self.engine.call.return_value = {"id": "S", "items": rows()["entries"]}
        self.mode.show(self.items()[0]["set_query"])
        self.mode.handlers[self.items()[1]["id"]](None)
        self.engine.call.assert_called_with("list.play", {"id": "S", "entry": "b"})

    def test_add_and_move_preserve_link_without_writing_playlist(self):
        data = rows()
        self.engine.call.side_effect = [data, {}, data["state"], {}, data["state"], {}]
        self.mode.add_entries("add", [{"entry": "d"}])
        self.mode.queue_action("queue", data, 1, "up")
        self.mode.queue_action("queue", data, 0, "down")
        edits = [c.args for c in self.engine.call.call_args_list if c.args[0] != "playback.state"]
        self.assertEqual(edits, [
            ("playback.queue",),
            ("playback.edit_queue", {"list": "linked", "edits": [{"after": "c", "insert": [{"entry": "d"}]}]}),
            ("playback.edit_queue", {"list": "linked", "edits": [{"move": ["b"], "after": None}]}),
            ("playback.edit_queue", {"list": "linked", "edits": [{"move": ["a"], "after": "b"}]})])

    def test_up_next_duplicates_and_stale_edits(self):
        data = rows()
        data["entries"].append(data["entries"][0])
        self.engine.call.return_value = data["state"]
        self.mode.queue_action("up next", data, 3, "remove")
        self.engine.call.assert_called_with("playback.set_requests", {"entries": ["a", "b", "c"]})
        self.engine.call.return_value = {"requests_revision": 9}
        with self.assertRaises(EngineError):
            self.mode.queue_action("up next", data, 1, "remove")
        self.engine.call.assert_called_with("playback.state")

    def test_queue_filter_finds_entries_beyond_first_page(self):
        data = rows()
        data["entries"] = [{"entry": str(i), "path": b64(str(i)), "title": str(i)} for i in range(120)]
        self.engine.many.return_value = [data["state"], data]
        q = self.mode.nav("queue")["set_query"]
        self.mode.show(q)
        self.assertEqual(self.items()[-1]["id"], "more")
        self.mode.activate("more", None, q)
        self.assertEqual(len(self.items()), 120)
        self.mode.show(q + "119")
        self.assertEqual(len(self.items()), 1)
        self.mode.handlers[self.items()[0]["id"]](None)
        self.engine.call.assert_called_with("playback.play", {"entry": "119"})

    def test_progress_tick_does_not_reload_the_library(self):
        state = {"status": "playing", "position_ms": 1000, "duration_ms": 20000, "path": b64("a")}
        self.engine.many.side_effect = [
            [state, {"track": {"path": b64("a"), "title": "Song"}}, {"entries": []}, {"outputs": []}],
            [{"favorites": [True]}, {"entries": []}]]
        self.mode.show("")
        self.assertIn("♥", self.items()[0]["subtitle"])
        self.engine.call.return_value = dict(state, position_ms=5000)
        self.mode.tick()
        self.assertEqual(self.items()[0]["progress"], .25)
        self.assertEqual(self.engine.many.call_count, 2)
        self.engine.call.assert_called_once_with("playback.state")

    def test_missing_album_track_never_plays_the_first_song_instead(self):
        wanted = track("Wanted", "wanted")
        self.engine.call.side_effect = [{"entries": [{"key": "album"}]}, {"entries": [track("Other", "other")]}]
        self.mode.place = Mock()
        self.mode.play_track(None, wanted)
        self.mode.place.assert_called_once_with("play", [wanted], 0)
