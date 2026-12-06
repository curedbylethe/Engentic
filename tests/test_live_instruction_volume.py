import contextlib
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from evals import live_instruction_volume as live


class TestInstructionVolumeDriver(unittest.TestCase):
    def test_six_starts_in_order_and_failed_start_cannot_be_retried(self):
        slots = []

        def fail_launch(cmd, *, cwd, **kwargs):
            slots.append(cwd.parent.name)
            raise OSError("test launch failure")

        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            pinned = {"slots": list(live.SLOTS)}
            live.save_json(root / "pins.json", pinned)
            for slot in live.SLOTS:
                (root / slot).mkdir()
            with mock.patch.object(live.score_routing, "require_containment"), \
                    mock.patch.object(live, "verify_workspace", side_effect=lambda d: (d / "repo", d / "home")), \
                    mock.patch.object(live, "home_probe", return_value=(None, True)), \
                    mock.patch.object(live, "session_auth", contextlib.nullcontext), \
                    mock.patch.object(live, "git", return_value=live.TREE), \
                    mock.patch.object(live.subprocess, "run", side_effect=fail_launch), \
                    contextlib.redirect_stdout(None):
                live.measure(root, {"prompt": "fixture"}, pinned)
                with self.assertRaises(FileExistsError):
                    live.measure(root, {"prompt": "fixture"}, pinned)
            self.assertEqual(slots, ["A1", "B1", "B2", "A2", "A3", "B3"])
            self.assertEqual(len(list((root / "measurement").iterdir())), 6)
            for slot in slots:
                result = json.loads((root / slot / "result.json").read_text())
                self.assertEqual(result["exit_code"], -2)
                self.assertIsNone(result["usage"])
