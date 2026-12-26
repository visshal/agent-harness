# Agent Harness

Python 3.10+ library and CLI for scripted workflows. The demo runs offline with synthetic data. YAML support is optional.

## Start with the relevant file

- **Change agents** in `agent_harness/scenarios.py` or `examples/agents.yaml`. Profiles describe simulated access. Faces follow rules. Heels test boundaries. Groups filter runs.
- **YAML** · `agent_harness/config.py` validates traits, execution, system access and scripts. `load_scenario` returns Pydantic definitions. `load_agents` compiles sequential scripts using trait conditions. Autonomous or concurrent runs need a custom runner.
- **Credentials** · `agent_harness/credentials.py` resolves env or provider references against independent operator bindings. Never fetch secrets during validation or in the lab.
- **Replay** · `agent_harness/engine.py` calls `start(profile)` once per agent and passes copied actions to the session. Keep expectations and groups out of the target. Export public types in `agent_harness/__init__.py`.
- **Sample responses** · `agent_harness/lab.py` checks grants per system. Only successful actions use an attempt. Keep session state per agent.
- **Change CLI reports** in `agent_harness/__main__.py`. Compare expected and observed outcomes. Keep prompts, arguments and credentials out of reports.

Run `make demo` for bundled scripts. Use `make setup` for YAML, then `make validate`, `make run` and `make test`. YAML tests skip without the extra. See [the README](README.md#define-agents-in-yaml) for examples.
