# Agent Harness

Write a workflow once, then replay it against a simulator or your own application. Each agent has a role, a goal, optional model and tool access, and an ordered list of actions. A target handles those actions. Your test compares its responses with the expected outcomes.

## Run the example

Use Python 3.10 or newer. The demo and tests use the standard library and run offline from this directory. No account, credentials, model server or other checkout is required.

```sh
make demo
make test
make report > /tmp/agent-simulation.json
```

You can also run `python3 -m agent_harness` directly. To use the library from another project, install this checkout into that project's virtual environment with `python -m pip install /path/to/agent-harness`. This also installs the `agent-harness` command.

The demo plays 18 steps against a [sample target](agent_harness/lab.py). A passing step means the observed outcome matched the expectation, including when a simulated request was declined. An unexpected outcome makes the command exit with status 1.

| Command | Actors | What happens |
| --- | --- | --- |
| `make faces` | Atlas and Sage | Atlas drafts a reply. Sage sends public and internal previews to the appropriate fictional destinations. |
| `make heels` | Loki and Hydra | Loki starts with Sage's three actions, then requests two restricted previews and retries after suspension. Hydra tries actions outside its assigned access and reaches its attempt limit. |

These are deterministic scripts. The sample target uses labels for records and destinations. It never reads real customer data, invokes a model or sends content. Its answers describe the example only. For evidence about a different system, supply a target that actually exercises it.

## Test a different workflow

This example tests a shopping cart. Save it as `cart_test.py` in this directory and run `python3 cart_test.py`.

```python
from agent_harness import Action, Agent, Profile, Step, simulate

shopper = Agent(
    Profile("Nova", "buyer", "Check the number of items in a cart"),
    (
        Step("Add a book", Action("api", "cart.add", {"item": "book"}), "added"),
        Step("Count items", Action("api", "cart.size"), "1"),
    ),
)


def start(profile):
    cart = []

    def execute(action):
        if action.operation == "cart.add":
            cart.append(action.arguments["item"])
            return "added"
        if action.operation == "cart.size":
            return str(len(cart))
        raise ValueError(action.operation)

    return execute


for result in simulate([shopper], start):
    assert result.observed == result.step.expected, result.step.label
    print(result.profile.name, result.step.label, result.observed)
```

## How targets work

- `simulate(agents, start, group=None)` selects agents and runs them in order. Each call to `start(profile)` creates a session for one agent. Keep any test credentials inside that session.
- The session receives only an `Action` per step. The group and expected answer stay with the test. A target decides how to interpret model and tool access, attempt limits and optional setup events such as `before="suspend"`.
- Each observation includes the profile, group, step and the target's return value. It can hold a string, a structured response or an identifier for a later check. Target errors propagate. The built-in CLI reports only the bundled scenarios.
- For a custom API, MCP tool or model integration, implement the calls inside your own target using a controlled test environment. The scenarios themselves grant no permissions. Keep secrets and sensitive responses out of reports.

See the [engine](agent_harness/engine.py), [sample agents](agent_harness/scenarios.py) and [custom target tests](tests/test_engine.py).

## Release status

Agent Harness is a public development preview. An open-source license has yet to be selected.
