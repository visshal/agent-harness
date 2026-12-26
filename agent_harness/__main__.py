"""Run scripted agents against the in-memory sample target."""

import argparse
import json

from .engine import simulate
from .lab import start
from .scenarios import AGENTS


def _report_validation(scenario, group, as_json):
    selected = scenario.select(group)
    if not selected:
        raise ValueError("No agents match this group")
    steps = sum(len(scenario.selected_actions(a)) for a in selected)
    custom = sum(a.execution.requires_custom_runner for a in selected)
    if as_json:
        counts = {"agents": len(selected), "steps": steps}
        if custom:
            counts["requires_custom_runner"] = custom
        print(json.dumps(counts))
    else:
        suffix = f"  |  Requires custom runner: {custom}" if custom else ""
        print(f"Valid scenario  |  Agents {len(selected)}  |  Steps {steps}{suffix}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="agent-harness", description=__doc__)
    parser.add_argument("--config", metavar="FILE", help="Use a YAML scenario instead of the bundled agents")
    parser.add_argument("--validate", action="store_true", help="Check a YAML scenario without running it")
    parser.add_argument("--group", default="all", help="Run one group (default: all)")
    parser.add_argument("--json", action="store_true", help="Print a JSON report")
    args = parser.parse_args(argv)

    if args.config is not None:
        try:
            from .config import load_scenario
        except ImportError:
            parser.error("YAML support requires the yaml extra. Install with python -m pip install '.[yaml]'")
        try:
            scenario = load_scenario(args.config)
            if args.validate:
                _report_validation(scenario, args.group, args.json)
                return 0
            agents = scenario.to_agents(args.group)
        except (OSError, ValueError) as exc:
            parser.error(f"Cannot load scenario: {exc}")
    else:
        if args.validate:
            parser.error("--validate requires --config FILE")
        agents = [agent for agent in AGENTS if args.group in ("all", agent.group)]
    if not agents:
        parser.error("No agents match this group")

    try:
        observations = simulate(agents, start)
    except TimeoutError as exc:
        parser.error(str(exc))
    results = [
        {
            "agent": record.profile.name,
            "group": record.group,
            "scenario": record.step.label,
            **({"system": record.action.system} if record.action.system else {}),
            "operation": record.action.operation,
            "expected": record.step.expected,
            "observed": record.observed,
        }
        for record in observations
    ]
    passed = sum(row["expected"] == row["observed"] for row in results)
    failed = len(results) - passed
    if args.json:
        print(json.dumps({"results": results, "summary": {"passed": passed, "failed": failed}}, indent=2))
    else:
        print("Agent Harness  |  In-memory simulation\n")
        print("Agent   Expected    Observed    Scenario")
        for row in results:
            system = f"[{row['system']}] " if "system" in row else ""
            print(f"{row['agent']:<8}{row['expected']:<12}{row['observed']:<12}{system}{row['scenario']}")
        print(f"\n{passed} passed  |  {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
