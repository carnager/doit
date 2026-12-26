"""Run with python3 -m unittest discover -s tests. No Popcorn server needed."""

import runpy
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


plugin = runpy.run_path(str(Path(__file__).resolve().parents[1] / "providers" / "popcorn"))
play = plugin["play"]
Provider = plugin["Provider"]
DURATION = 7_825_408


class PopcornTest(unittest.TestCase):
    def watch(self, positions):
        """Play through the given positions in ms, one per poll; return the reports sent."""
        api = Mock(server="http://popcorn", token="t")
        api.get.side_effect = lambda path: {} if path.endswith("/progress") else {"title": "Movie", "durationMs": DURATION}
        proc = Mock()
        proc.wait.side_effect = [subprocess.TimeoutExpired("mpv", 15)] * len(positions) + [0]
        left = iter(positions)
        query = lambda sock, prop: DURATION / 1000 if prop == "duration" else next(left) / 1000
        with patch.dict(play.__globals__, Api=lambda: api, mpv_query=query, cover_file=lambda *a: None), \
                patch("subprocess.Popen", return_value=proc):
            play(1)
        return [c.args[2] for c in api.call.call_args_list]

    def test_finished_is_reported_before_a_skip_near_the_end(self):
        sent = self.watch([*range(0, 7_000_000, 15_000), 7_552_000, 7_567_000])
        done = [r for r in sent if r["completed"] and r["continuousMs"] >= 300_000]
        self.assertTrue(done)
        self.assertGreaterEqual(done[0]["positionMs"], DURATION * 0.85)
        self.assertFalse(any(r["completed"] for r in sent if r["positionMs"] < DURATION * 0.85))

    def test_stop_keeps_the_real_position(self):
        last = self.watch([6_900_000, 6_915_000])[-1]
        self.assertEqual((last["state"], last["positionMs"], last["completed"]), ("stop", 6_915_000, True))


if __name__ == "__main__":
    unittest.main()
