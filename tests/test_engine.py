import unittest

from agent_harness import Action, Agent, Profile, Step, simulate


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.profile = Profile("Nova", "buyer", "Check a shopping cart")
        self.add = Step("Add item", Action("api", "cart.add", {"item": "book"}), "added")
        self.check = Step("Check cart", Action("api", "cart.size"), "one")
        self.agent = Agent(self.profile, (self.add, self.check), group="checkout")

    def test_custom_target_sees_actions_in_order_and_returns_structured_observations(self):
        started = []

        def start(profile):
            self.assertIsInstance(profile, Profile)
            started.append(profile.name)
            cart = []

            def execute(request):
                self.assertIsInstance(request, Action)
                if request.operation == "cart.add":
                    cart.append(request.arguments.pop("item"))
                    return {"outcome": "added"}
                return {"outcome": "one" if len(cart) == 1 else "other"}

            return execute

        records = simulate([self.agent, self.agent], start, group="checkout")
        self.assertEqual(started, ["Nova", "Nova"])
        self.assertEqual([r.observed["outcome"] for r in records], ["added", "one"] * 2)
        self.assertTrue(all(r.step.expected == r.observed["outcome"] for r in records))
        self.assertEqual(self.add.action.arguments, {"item": "book"})

    def test_empty_selection_has_no_side_effects(self):
        for agents, group in (([], None), ([self.agent], "unknown"), ([self.agent, Agent(self.profile, ())], None)):
            with self.subTest(group=group), self.assertRaises(ValueError):
                simulate(agents, lambda _: self.fail("Target should not start"), group)

    def test_target_failure_propagates(self):
        def execute(action):
            raise RuntimeError("test target unavailable")

        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            simulate([self.agent], lambda _: execute)
