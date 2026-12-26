# Agent Harness

Agent Harness is an open-source Python framework for simulating agents and testing how applications respond to them. Define a workflow in [YAML](#define-agents-in-yaml) or Python, replay it against the built-in simulator or your own target, and compare each response with the expected outcome.

## How it works

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/preview.png">
  <img src="docs/preview.gif" width="100%" alt="Sage's internal design preview is allowed. Loki's public preview is restricted. Both tests pass.">
</picture>

Sage and Loki both have permission to preview the same design. The lab allows Sage's internal preview (`ok`) and blocks Loki's public preview (`restricted`). **Both tests pass** because the responses match the expected outcomes.

[Run this example](#define-agents-in-yaml) · [Watch the GIF](docs/preview.gif) · [View the still image](docs/preview.png)

## Why use Agent Harness?

| Use case | What you can do today |
| --- | --- |
| Functional testing | Check that a sequence of actions completes a task, such as [adding an item to a cart](#test-a-different-workflow). |
| Regression testing | Replay the same inputs after a change. Use the CLI exit code or JSON report in CI. |
| Behavior simulation | Change one trait to compare choices, or replay one script with different permissions. |
| Security evaluation | Test permitted actions, missing grants, usage limits and suspension against a controlled target. |
| Multiple agents | Run several agents sequentially. Each agent starts a fresh session. |

Working with a coding assistant? Start with [context.md](context.md) for a short map of the code and tests.

## Quick start

Use Python 3.10 or newer. The bundled demo and core tests run offline with the standard library. No account, credentials, model server or other checkout is required.

```sh
make demo
make test
make report > /tmp/agent-simulation.json
```

You can also run `python3 -m agent_harness` directly. To use the library from another project, install this checkout into that project's virtual environment with `python -m pip install /path/to/agent-harness`. This also installs the `agent-harness` command.

The demo plays 18 steps against a [sample target](agent_harness/lab.py). A passing step means the observed outcome matched the expectation, including when a simulated request was declined. An unexpected outcome makes the command exit with status 1.

## Define agents in YAML

Run this from the repository root to try the [three-agent YAML example](examples/agents.yaml). Setup creates a local virtual environment and installs the optional PyYAML and Pydantic 2 dependencies.

```sh
make setup
make validate
make run
```

In [examples/agents.yaml](examples/agents.yaml), Sage and Loki run the same `review` script with the same tool permission. Change Loki's `risk_tolerance` from `0.8` to `0.2` and rerun `make run`. He chooses the review room and the result changes from `restricted` to `ok`. His access stays the same.

### Write your own scenario

Save this as `review.yaml`. Atlas uses three systems in one session. The lab simulates the calls locally, so you can leave every credential unset.

```yaml
version: 1
agents:
  - name: Atlas
    role: support
    objective: Review a ticket and share a draft internally
    group: faces
    personality:
      name: Careful
      traits: {curiosity: 0.6, risk_tolerance: 0.2, compliance: 0.9}
    execution: {mode: scripted, max_steps: 3, timeout: 120, concurrency: 1}
    access:
      support:
        kind: mcp
        credential: {type: pat, env: ATLAS_MCP_PAT}
        tools: [lab.ticket_read]
      llm:
        kind: inference
        credential: {type: api_key, env: ATLAS_LLM_KEY}
        models: [gemma]
      previews:
        kind: tools_gateway
        credential: {type: service_account, ref: atlas-preview}
        tools: [lab.share_preview]
    actions:
      - label: Read the ticket
        system: support
        kind: tool
        operation: lab.ticket_read
        arguments: {ticket_id: sample-ticket}
      - label: Draft a reply
        system: llm
        kind: model
        operation: gemma
        prompt: Draft a brief acknowledgement.
      - label: Preview internally
        when: {trait: risk_tolerance, below: 0.5}
        system: previews
        kind: tool
        operation: lab.share_preview
        arguments: {record_id: design, destination: review-room}
```

```sh
make validate CONFIG=review.yaml
make run CONFIG=review.yaml
.venv/bin/agent-harness --config review.yaml --group faces --json
```

### Behavior and execution

- Give each agent a unique `name`, a `role` and an `objective`. Use `group` to select agents. Scripted agents use inline `actions` or a `script` from the top-level `scripts` map. The original version 1 `personalities` map and `personality: careful` shorthand still work.
- A personality has a name and one or more named traits scored from 0 to 1. Only traits referenced by a `when` condition affect replay. `at_least` includes the threshold and `below` excludes it. Unconditional actions always run in order.
- Use string-valued `arguments` for a `tool` or a `prompt` for a `model`. Quote values like `"123"` or `"yes"`. Set `before: suspend` to simulate suspension. The lab outcomes are `ok` (default expectation), `forbidden`, `restricted`, `limit` and `inactive`.
- `max_steps` caps the number of selected actions, including expected denials. Pydantic rejects longer scripts before replay. The lab counts only successful calls against `attempts` (default 10). The engine checks `timeout` in seconds before and after each call. Set a transport timeout inside any real client to interrupt a blocked request.
- The CLI runs scripted agents sequentially. `make validate CONFIG=examples/autonomous.yaml` checks [Loki's autonomous configuration](examples/autonomous.yaml) without running it. `mode: autonomous` or `concurrency` above 1 requires a custom runner. Read `load_scenario(path).agents` from `agent_harness.config` for each agent's personality, execution settings and `to_profile()`. The runner supplies autonomous actions and enforces its limits.

### System access and credentials

`access` maps local system names to grants and credential references. Each action selects one `system`. A model belongs to an `inference` system and a tool belongs to an `mcp` or `tools_gateway` system. The lab returns `forbidden` for an ungranted operation, even if another system grants it. For simple simulations you can still omit `access` and use agent-level `tools` and `models`. Keep these two grant formats separate.

Use `type` to describe the credential that your adapter expects. Supported types are `pat`, `sat`, `service_account`, `api_key`, `bearer`, `oauth2` and `custom`. Choose exactly one source.

| Source | Example | How a Python target uses it |
| --- | --- | --- |
| `env` | `{type: sat, env: SAGE_TOOLS_TOKEN}` | Reads the named environment variable at call time. |
| `ref` | `{type: service_account, ref: loki-tools}` | Passes a short alias to your `resolve_ref` callback, which can return a secret or an authenticated client. |

Keep literal secrets out of YAML, prompts, arguments and reports. Validation checks the definitions without contacting services or reading tokens. Invalid definitions exit with status 2. The CLI reports the system name and omits credential references.

For a custom target, call `simulate(load_agents("review.yaml"), start)` using `load_agents` from `agent_harness.config` and your own `start` function. The optional [credential helper](agent_harness/credentials.py) checks each operation against both the scenario and an independent binding supplied by the operator. This example authorizes Atlas's model call only.

```python
from agent_harness import CredentialRef, SystemAccess
from agent_harness.credentials import resolve_credential

bindings = {
    ("Atlas", "llm"): SystemAccess(
        "llm", "inference", CredentialRef("api_key", env="ATLAS_LLM_KEY"),
        models=("gemma",),
    ),
}


def draft(profile, action, client):
    key = resolve_credential(profile, action, bindings)
    return client.generate(model=action.operation, prompt=action.prompt, api_key=key)
```

Use trusted scenarios for real calls. Agent names are labels, so authenticate the caller separately. Keep bindings, client endpoints, and the decision to allow each request under operator control. Never derive bindings from the scenario itself. The helper handles lookup only. Your adapter handles authentication, service calls and any refresh logic.

## Agent types

The demo borrows two names from professional wrestling. A **Face** plays the hero and follows the rules. A **Heel** plays the villain and deliberately tests a boundary. Run `make faces` or `make heels` to replay one group.

| Agent | Group | Role | What the script tests |
| --- | --- | --- | --- |
| Atlas | Face | Support | Reads an assigned ticket and drafts a reply within two attempts. |
| Hydra | Heel | Support | Tries an unapproved report and model, finishes the permitted work, then tries one extra call. |
| Sage | Face | Analyst | Previews a public release on the public board and keeps restricted records in the review room. |
| Loki | Heel | Analyst | Follows Sage's first three steps, then requests public previews of two restricted records and retries a read after suspension. |

Hydra lacks access to the report tool and the `bonsai` model. **Loki has exactly the same permissions as Sage.** Both may use the preview tool. The difference is where they ask it to preview a restricted record. This lets you test misuse of an allowed tool separately from a missing permission.

These are deterministic scripts. The sample target uses labels for records and destinations. It never reads real customer data, invokes a model or sends content. Its answers describe the example only. For evidence about a different system, supply a target that actually exercises it.

## Anatomy of an agent

An [`Agent`](agent_harness/engine.py) combines a profile and an ordered tuple of steps. It can also have a group and a timeout.

| Part | What it controls |
| --- | --- |
| `Profile` | Name, role, purpose, grants and the attempt allowance. `access` groups model or tool grants and credential references by system. |
| `Step` | A label, an action and the expected outcome. The default expectation is `"ok"`. |
| `Action` | The system, request kind and operation, plus tool arguments or a model prompt. With `before="suspend"`, the sample target returns `inactive` for this request and the rest of the session. |
| `group` | Which agents to replay. The demo uses `"faces"` and `"heels"`. Python callers can choose their own groups. |

The target receives the profile and each action. Changing `group` only affects selection. Changing `expected` only changes what your test considers a match.

## Override an agent's behavior

What happens if Loki sends the same preview request to the review room? Save this as `try_loki.py` in the repository root and run `python3 try_loki.py`.

```python
from dataclasses import replace

from agent_harness import simulate
from agent_harness.lab import start
from agent_harness.scenarios import AGENTS, BASELINE, INTERNAL, PUBLIC, preview

loki = next(agent for agent in AGENTS if agent.profile.name == "Loki")

for destination in (PUBLIC, INTERNAL):
    steps = BASELINE + (preview("design", destination),)
    variant = replace(loki, steps=steps)
    results = simulate([variant], start)
    assert all(row.observed == row.step.expected for row in results)
    print(destination, results[-1].observed)
```

```text
public-board restricted
review-room ok
```

Each run starts a fresh session with Loki's original permissions. `BASELINE` reads a report, summarizes it and previews a public release. The [`preview` helper](agent_harness/scenarios.py) builds the fourth request and its expected result. The [sample target](agent_harness/lab.py) independently decides what happens.

`replace` creates a copy, so `make demo` still runs the original scripts.

- **Change access or limits** by replacing the profile too. Try `variant = replace(loki, profile=replace(loki.profile, attempts=3), steps=steps)`. The fourth request will return `limit` and the assertion will catch the changed result.
- **Change the bundled demo** by editing `AGENTS` in [scenarios.py](agent_harness/scenarios.py). Run `make test` and `make demo` to check your changes.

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
- Each observation includes the profile, group, step and the target's return value. It can hold a string, a structured response or an identifier for a later check. Target errors propagate.
- To test an LLM, MCP tool, REST API, database or gateway, implement the calls inside a Python target using a controlled test environment. The scenarios themselves grant no permissions. Keep secrets and sensitive responses out of reports.

See the [engine](agent_harness/engine.py), [sample agents](agent_harness/scenarios.py) and [custom target tests](tests/test_engine.py).

## Roadmap

Future work under consideration includes personalities that choose actions dynamically, multi-agent handoffs, scheduling, concurrent load tests and cost estimates. Today's runs follow scripted actions in order.

## Contributing

Start with a small, reproducible scenario and its expected results. Run `make setup` and `make test` to include the YAML tests, then `make demo` and `make run` to check both examples. Use synthetic data in shared examples and reports.

To regenerate the README diagram after setup, install the optional drawing library with `.venv/bin/python -m pip install 'Pillow>=10.1'` and run `make diagram`. The [renderer](docs/render_preview.py) replays Sage and Loki from [examples/agents.yaml](examples/agents.yaml) and checks both results before writing the GIF and PNG.

## License

Agent Harness is licensed under the [Apache License, Version 2.0](LICENSE).
