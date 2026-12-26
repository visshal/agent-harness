import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agent_harness import Agent, Profile, simulate
from agent_harness.__main__ import main
from agent_harness.lab import start

try:
    import pydantic
    import yaml
except ModuleNotFoundError:
    HAS_YAML = False
else:
    HAS_YAML = pydantic.__version__.startswith("2.")

if HAS_YAML:
    from agent_harness.config import load_agents, load_scenario


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CONFIG = """\
version: 1
personalities:
  careful:
    - label: Preview internally
      kind: tool
      operation: lab.share_preview
      arguments: {record_id: design, destination: review-room}
  careless:
    - label: Preview publicly
      kind: tool
      operation: lab.share_preview
      arguments: {record_id: design, destination: public-board}
      expected: restricted
agents:
  - name: Nova
    role: analyst
    objective: Review designs
    group: review
    tools: [lab.share_preview]
    attempts: 1
    personality: careful
  - name: Sol
    role: writer
    objective: Draft a reply
    group: team
    models: [draft]
    actions:
      - {label: Draft, kind: model, operation: draft, prompt: private-prompt}
      - {label: Retry, kind: model, operation: draft, before: suspend, expected: inactive}
"""


@unittest.skipUnless(HAS_YAML, "Requires PyYAML and Pydantic 2")
class ConfigTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "agents.yaml"
        self.args = ["--config", str(self.path)]
        self.write(CONFIG)

    def write(self, text):
        self.path.write_text(text, encoding="utf-8")

    def test_example_replays_against_the_lab(self):
        example = EXAMPLES / "agents.yaml"
        results = simulate(load_agents(example), start)
        self.assertEqual([r.observed for r in results], ["ok", "restricted", "ok", "ok"])
        self.assertTrue(all(r.observed == r.step.expected for r in results))

    def test_cli_uses_system_names_without_looking_up_credentials(self):
        args = ["--config", str(EXAMPLES / "agents.yaml"), "--json"]
        with patch("agent_harness.credentials.os") as provider:
            with redirect_stdout(io.StringIO()) as validation:
                self.assertEqual(main(args + ["--validate"]), 0)
            with redirect_stdout(io.StringIO()) as replay:
                self.assertEqual(main(args), 0)
            provider.environ.get.assert_not_called()
        rows = json.loads(replay.getvalue())["results"]
        self.assertEqual([row["system"] for row in rows], ["tools", "tools", "support", "llm"])
        for name in ("SAGE_TOOLS_TOKEN", "loki-tools", "ATLAS_MCP_PAT", "ATLAS_LLM_KEY", "credential"):
            self.assertNotIn(name, validation.getvalue() + replay.getvalue())

    def test_cli_rejects_inline_secrets_without_echoing_them(self):
        text = (EXAMPLES / "agents.yaml").read_text(encoding="utf-8")
        self.write(text.replace("env: ATLAS_MCP_PAT", "token: private-test-value"))
        with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as caught:
            main(self.args + ["--validate"])
        self.assertEqual(caught.exception.code, 2)
        self.assertNotIn("private-test-value", errors.getvalue())

    def test_autonomous_example_validates_without_starting_a_script(self):
        path = EXAMPLES / "autonomous.yaml"
        spec, = load_scenario(path).agents
        self.assertEqual([s.kind for s in spec.to_profile().access], ["inference", "mcp", "tools_gateway"])
        args = ["--config", str(path), "--json"]
        with patch("agent_harness.__main__.start") as target:
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(args + ["--validate"]), 0)
            self.assertEqual(json.loads(output.getvalue()), {"agents": 1, "steps": 0, "requires_custom_runner": 1})
            with redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as caught:
                main(args)
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("custom runner", errors.getvalue())
            target.assert_not_called()

    def test_personality_changes_actions_without_changing_access(self):
        agents = load_agents(self.path)
        self.assertIsInstance(agents, tuple)
        first, writer = agents
        self.assertIsInstance(first, Agent)
        expected_profile = Profile("Nova", "analyst", "Review designs", tools=("lab.share_preview",), attempts=1)
        self.assertEqual(first.profile, expected_profile)
        self.assertEqual(writer.steps[0].action.prompt, "private-prompt")
        self.assertEqual([r.observed for r in simulate(agents, start)], ["ok", "ok", "inactive"])
        self.write(CONFIG.replace("personality: careful", "personality: careless"))
        variant, _ = load_agents(self.path)
        self.assertEqual(variant.profile, first.profile)
        result, = simulate([variant], start)
        self.assertEqual(result.observed, "restricted")
        self.assertEqual(result.step.expected, result.observed)

    def test_invalid_definitions_fail_before_replay(self):
        cases = [
            ("version: 1", "version: 2"),
            ("version: 1", "version: 1\nversion: 1"),
            ("  careless:", '  "careful ":'),
            ("name: Sol", "name: Nova"),
            ("attempts: 1", "attempts: true"),
            ("attempts: 1", "attempts: 0"),
            ("attempts: 1", "attempt: 1"),
            ("tools: [lab.share_preview]", "tools: lab.share_preview"),
            ("personality: careful", "personality: unknown"),
            ("personality: careful", ""),
            ("group: team", "group: team\n    personality: careful"),
            ("kind: tool", "kind: typo"),
            ("kind: tool", "kind: tool\n      prompt: invalid"),
            ("kind: model", "kind: model, arguments: {}"),
            ("expected: restricted", "expected: typo"),
            ("destination: review-room", "destination: 123"),
            ("before: suspend", "before: typo"),
            ("objective: Review designs", "objective: !!python/tuple [example]"),
        ]
        for original, replacement in cases:
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                self.write(CONFIG.replace(original, replacement))
                load_agents(self.path)

    def test_cli_validation_and_group_selection(self):
        with patch("agent_harness.__main__.start") as target, redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(self.args + ["--validate", "--group", "team", "--json"]), 0)
            self.assertEqual(json.loads(output.getvalue()), {"agents": 1, "steps": 2})
            target.assert_not_called()
        for expected, code in (("inactive", 0), ("ok", 1)):
            self.write(CONFIG.replace("expected: inactive", f"expected: {expected}"))
            with redirect_stdout(io.StringIO()) as output:
                self.assertEqual(main(self.args + ["--group", "team", "--json"]), code)
            self.assertNotIn("private-prompt", output.getvalue())
            report = json.loads(output.getvalue())
            self.assertEqual(report["summary"], {"passed": 2 - code, "failed": code})
            self.assertEqual([row["agent"] for row in report["results"]], ["Sol", "Sol"])

    def test_cli_errors_do_not_echo_inputs_or_start_a_target(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            main(["--config", ""])
        self.assertEqual(caught.exception.code, 2)
        for text, extra in [
            (CONFIG, ["--group", "missing"]),
            (CONFIG.replace("prompt: private-prompt", "prompt: [private-prompt]"), []),
            (CONFIG.replace("record_id: design", "record_id: [private-argument"), []),
            (CONFIG.replace("record_id: design", "record_id: !!bool private-argument"), []),
            (CONFIG.replace("record_id: design", "record_id: !!int private-argument"), []),
        ]:
            self.write(text)
            output = io.StringIO()
            with patch("agent_harness.__main__.start") as target, redirect_stdout(output), redirect_stderr(output):
                with self.assertRaises(SystemExit) as caught:
                    main(self.args + extra)
                self.assertEqual(caught.exception.code, 2)
                target.assert_not_called()
            self.assertNotIn("private-", output.getvalue())
