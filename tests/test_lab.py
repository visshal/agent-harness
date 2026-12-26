import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from agent_harness.__main__ import main
from agent_harness.engine import Action, Profile
from agent_harness.lab import start


class LabTests(unittest.TestCase):
    def setUp(self):
        self.profile = Profile(
            name="Test", role="reviewer", purpose="Review synthetic records",
            models=("draft",), tools=("lab.share_preview",), attempts=1,
        )

    def test_only_success_consumes_allowance(self):
        execute = start(self.profile)
        self.assertEqual(execute(Action(kind="model", operation="unknown")), "forbidden")
        self.assertEqual(execute(Action(kind="tool", operation="draft", arguments={})), "forbidden")

        def preview(destination):
            return Action(kind="tool", operation="lab.share_preview",
                          arguments={"record_id": "design", "destination": destination})

        self.assertEqual(execute(preview("unknown")), "forbidden")
        self.assertEqual(execute(preview("public-board")), "restricted")
        self.assertEqual(execute(preview("review-room")), "ok")
        self.assertEqual(execute(preview("review-room")), "limit")

    def test_unknown_setup_fails_before_execution(self):
        execute = start(self.profile)
        with self.assertRaisesRegex(ValueError, "Unsupported setup event"):
            execute(Action("model", "draft", before="suspen"))
        self.assertEqual(execute(Action("model", "draft")), "ok")

    def test_suspension_persists_only_in_the_affected_session(self):
        paused, other = start(self.profile), start(self.profile)
        draft = Action(kind="model", operation="draft")
        self.assertEqual(paused(Action(kind="model", operation="draft", before="suspend")), "inactive")
        self.assertEqual(paused(draft), "inactive")
        self.assertEqual(other(draft), "ok")
        self.assertEqual(other(draft), "limit")


class CommandTests(unittest.TestCase):
    def test_offline_simulation_and_group_selection(self):
        for group, count in (("all", 18), ("faces", 7), ("heels", 11)):
            with self.subTest(group=group), redirect_stdout(io.StringIO()) as output:
                with patch("socket.socket.connect", side_effect=AssertionError("Unexpected connection")):
                    self.assertEqual(main(["--json", "--group", group]), 0)
                report = json.loads(output.getvalue())
                self.assertEqual(report["summary"], {"passed": count, "failed": 0})
                self.assertEqual(len(report["results"]), count)
                for row in report["results"]:
                    self.assertEqual(set(row), {"agent", "group", "scenario", "operation", "expected", "observed"})
                    if group != "all":
                        self.assertEqual(row["group"], group)

    def test_unexpected_outcome_fails_the_command(self):
        with patch("agent_harness.__main__.start", return_value=lambda action: "unexpected"):
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(["--group", "faces"]), 1)
        self.assertIn("7 failed", output.getvalue())
