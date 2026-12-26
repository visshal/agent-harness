"""Run scripted agents against the in-memory sample target."""

import argparse
import json

from .engine import simulate
from .lab import start
from .scenarios import AGENTS


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--group", choices=("all", "faces", "heels"), default="all")
    parser.add_argument("--json", action="store_true", help="Print a JSON report")
    args = parser.parse_args(argv)

    results = [
        {
            "agent": record.profile.name,
            "group": record.group,
            "scenario": record.step.label,
            "operation": record.action.operation,
            "expected": record.step.expected,
            "observed": record.observed,
        }
        for record in simulate(AGENTS, start, group=args.group)
    ]
    passed = sum(row["expected"] == row["observed"] for row in results)
    failed = len(results) - passed
    if args.json:
        print(json.dumps({"results": results, "summary": {"passed": passed, "failed": failed}}, indent=2))
    else:
        print("Agent Harness  |  In-memory simulation\n")
        print("Agent   Expected    Observed    Scenario")
        for row in results:
            print(f"{row['agent']:<8}{row['expected']:<12}{row['observed']:<12}{row['scenario']}")
        print(f"\n{passed} passed  |  {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
