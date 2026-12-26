import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from agent_harness.credentials import resolve_credential
from agent_harness.engine import Action, CredentialRef, Profile, SystemAccess


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.ticket = Action("tool", "read", system="tickets")
        self.pat = CredentialRef("pat", env="ATLAS_TEST_PAT")
        self.grant = SystemAccess("tickets", "mcp", self.pat, tools=("read",))
        self.atlas = Profile("Atlas", "support", "Read tickets", access=(self.grant,))
        self.bindings = {("Atlas", "tickets"): self.grant}

    def test_lookup_is_per_agent_and_system_and_does_not_cache(self):
        reports = SystemAccess(
            "reports", "tools_gateway", CredentialRef("sat", env="REPORT_TEST_TOKEN"), tools=("read",),
        )
        atlas = replace(self.atlas, access=(self.grant, reports))
        other = replace(self.grant, credential=CredentialRef("api_key", env="SAGE_TEST_KEY"))
        sage = replace(self.atlas, name="Sage", access=(other,))
        self.bindings.update({("Atlas", "reports"): reports, ("Sage", "tickets"): other})
        env = {"ATLAS_TEST_PAT": "one", "REPORT_TEST_TOKEN": "two", "SAGE_TEST_KEY": "three"}
        with patch("agent_harness.credentials.os", environ=env):
            self.assertEqual(resolve_credential(atlas, self.ticket, self.bindings), "one")
            read_report = replace(self.ticket, system="reports")
            self.assertEqual(resolve_credential(atlas, read_report, self.bindings), "two")
            self.assertEqual(resolve_credential(sage, self.ticket, self.bindings), "three")
            env["ATLAS_TEST_PAT"] = "rotated"
            self.assertEqual(resolve_credential(atlas, self.ticket, self.bindings), "rotated")

    def test_untrusted_or_ungranted_operations_never_lookup_secrets(self):
        env, resolver = Mock(), Mock()
        for grant in (
            replace(self.grant, credential=CredentialRef("api_key", env=self.pat.env)),
            replace(self.grant, credential=CredentialRef("pat", env="OTHER_TEST_PAT")),
            replace(self.grant, credential=CredentialRef("pat", ref="other-ref")),
            replace(self.grant, kind="tools_gateway"),
            replace(self.grant, tools=("write",)),
            replace(self.grant, system="other"),
        ):
            with self.subTest(grant=grant), patch("agent_harness.credentials.os", environ=env):
                # Deny when either the scenario or the operator disallows the operation.
                with self.assertRaises(PermissionError):
                    profile = replace(self.atlas, access=(grant,))
                    resolve_credential(profile, self.ticket, self.bindings, resolve_ref=resolver)
                with self.assertRaises(PermissionError):
                    bindings = {("Atlas", "tickets"): grant}
                    resolve_credential(self.atlas, self.ticket, bindings, resolve_ref=resolver)
        with self.assertRaises(PermissionError):
            resolve_credential(self.atlas, self.ticket, {})
        env.get.assert_not_called()
        resolver.assert_not_called()

    def test_opaque_service_account_reference_is_resolved_only_on_demand(self):
        account = CredentialRef("service_account", ref="test-account")
        access = SystemAccess("llm", "inference", account, models=("draft",))
        profile = replace(self.atlas, access=(access,))
        action = Action("model", "draft", system="llm")
        bindings = {("Atlas", "llm"): access}
        client = object()
        resolver = Mock(return_value=client)
        with self.assertRaises(RuntimeError):
            resolve_credential(profile, action, bindings)
        self.assertIs(resolve_credential(profile, action, bindings, resolve_ref=resolver), client)
        resolver.assert_called_once_with("test-account")
        resolver.side_effect = ValueError("sensitive-test-value")
        with self.assertRaises(RuntimeError) as caught:
            resolve_credential(profile, action, bindings, resolve_ref=resolver)
        self.assertNotIn("sensitive-test-value", str(caught.exception))
        self.assertIsNone(caught.exception.__context__)

    def test_missing_and_empty_environment_values_fail_cleanly(self):
        for env in ({}, {"ATLAS_TEST_PAT": ""}, {"ATLAS_TEST_PAT": "  "}):
            with patch("agent_harness.credentials.os", environ=env), self.assertRaises(RuntimeError) as caught:
                resolve_credential(self.atlas, self.ticket, self.bindings)
            self.assertNotIn(self.pat.env, str(caught.exception))
