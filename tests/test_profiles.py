import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from agent_harness import Action, CredentialRef, simulate
from agent_harness.lab import start

try:
    import pydantic
    import yaml
except ModuleNotFoundError:
    HAS_YAML = False
else:
    HAS_YAML = pydantic.__version__.startswith("2.")

if HAS_YAML:
    from agent_harness.config import load_scenario


SCENARIO = """\
version: 1
scripts:
  review:
    - {label: Read, kind: tool, operation: read, system: tickets, when: {trait: risk, below: 0.5}}
    - {label: Try archive, kind: tool, operation: read, system: archive, when: {trait: risk, at_least: 0.5}, expected: forbidden}
    - {label: Draft, kind: model, operation: draft, system: llm}
agents:
  - name: Nova
    group: local
    role: reviewer
    objective: Draft a review
    personality: {name: Quiet, traits: {risk: 0.5}}
    execution: {max_steps: 2, timeout: 10}
    access:
      tickets: {kind: mcp, tools: [read], credential: {type: pat, env: NOVA_PAT}}
      archive: {kind: tools_gateway, tools: [list], credential: {type: sat, env: NOVA_SAT}}
      llm: {kind: inference, models: [draft], credential: {type: service_account, ref: nova-llm}}
    script: review
"""


@unittest.skipUnless(HAS_YAML, "Requires PyYAML and Pydantic 2")
class ProfileTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "profiles.yaml"

    def load(self, text=SCENARIO):
        self.path.write_text(text, encoding="utf-8")
        return load_scenario(self.path)

    def test_trait_boundary_changes_selected_system_without_moving_grants(self):
        # max_steps applies after filtering, including denied requests.
        risky, = self.load().to_agents()
        safe, = self.load(SCENARIO.replace("risk: 0.5", "risk: 0.49")).to_agents()
        self.assertEqual(risky.profile, safe.profile)
        self.assertEqual(risky.profile.access[2].credential, CredentialRef("service_account", ref="nova-llm"))
        results = simulate((risky, safe), start)
        self.assertEqual([(r.action.system, r.observed) for r in results],
                         [("archive", "forbidden"), ("llm", "ok"), ("tickets", "ok"), ("llm", "ok")])
        self.assertTrue(all(r.step.expected == r.observed for r in results))
        execute = start(safe.profile)
        for system in ("", "unknown", "llm"):
            self.assertEqual(execute(Action("tool", "read", system=system)), "forbidden")

    def test_bad_scopes_or_conditions_fail_even_on_skipped_actions(self):
        for old, new in [
            ("system: tickets", "system: missing"),
            ("system: tickets, ", ""),
            ("system: tickets", "system: llm"),
            ("tools: [read]", "models: [read]"),
            ("models: [draft]", "tools: [draft]"),
            ("access:", "tools: [read]\n    access:"),
            ("trait: risk", "trait: caution"),
            ("below: 0.5", "at_least: 0.5, below: 0.5"),
            ("trait: risk, below: 0.5", "trait: risk"),
            ("risk: 0.5", "risk: -0.1"),
            ("risk: 0.5", "risk: 1.1"),
            ("risk: 0.5", "risk: .nan"),
            ("max_steps: 2", "max_steps: 1"),
            ("timeout: 10", "timeout: 0"),
            ("timeout: 10", "concurrency: 0"),
        ]:
            with self.subTest(replacement=new), self.assertRaises(ValueError):
                self.load(SCENARIO.replace(old, new))

    def test_credentials_require_one_valid_reference_and_hide_invalid_values(self):
        for credential in [
            "type: pat",
            "type: pat, env: NOVA_PAT, ref: nova",
            "type: other, env: NOVA_PAT",
            "type: pat, env: $NOVA_PAT",
            "type: pat, ref: ../private-test",
            "type: pat, token: private-test",
            "type: api_key, value: private-test, env: NOVA_PAT",
        ]:
            with self.subTest(credential=credential):
                with self.assertRaises(ValueError) as caught:
                    self.load(SCENARIO.replace("type: pat, env: NOVA_PAT", credential))
                self.assertNotIn("private-test", str(caught.exception))

    def test_custom_runner_settings_do_not_block_other_groups(self):
        extra = """\
  - name: Scout
    group: external
    role: reviewer
    objective: Review tickets
    execution: {mode: autonomous, concurrency: 2}
"""
        scenario = self.load(SCENARIO + extra)
        self.assertEqual(scenario.select("external")[0].execution.concurrency, 2)
        self.assertEqual(len(scenario.to_agents("local")), 1)
        with self.assertRaisesRegex(ValueError, "custom runner"):
            scenario.to_agents()
        concurrent = self.load(SCENARIO.replace("timeout: 10", "concurrency: 2"))
        with self.assertRaisesRegex(ValueError, "custom runner"):
            concurrent.to_agents()

    def test_elapsed_timeout_stops_replay_after_first_call(self):
        agents = self.load().to_agents()
        execute = Mock(return_value="forbidden")
        with patch("agent_harness.engine.monotonic", side_effect=[0, 1, 10]):
            with self.assertRaises(TimeoutError):
                simulate(agents, lambda profile: execute)
        execute.assert_called_once()
