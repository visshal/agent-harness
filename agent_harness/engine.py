"""Replay independent scripted agents against any synchronous Python target."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from time import monotonic
from typing import Callable, Generic, Iterable, TypeVar


@dataclass(frozen=True)
class CredentialRef:
    """Identifier only. A trusted target owns the actual credential."""

    type: str
    env: str | None = field(default=None, repr=False)
    ref: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class SystemAccess:
    system: str
    kind: str
    credential: CredentialRef = field(repr=False)
    models: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()

    def allows(self, action: Action) -> bool:
        if not self.system or self.system != action.system:
            return False
        if self.kind == "inference":
            return action.kind == "model" and action.operation in self.models
        return self.kind in ("mcp", "tools_gateway") and action.kind == "tool" and action.operation in self.tools


@dataclass(frozen=True)
class Profile:
    """The test identity and capabilities the target is asked to simulate."""

    name: str
    role: str
    purpose: str
    models: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    attempts: int = 10
    access: tuple[SystemAccess, ...] = ()

    def access_for(self, action: Action) -> SystemAccess | None:
        matches = [grant for grant in self.access if grant.system == action.system]
        if len(matches) == 1 and matches[0].allows(action):
            return matches[0]
        return None


@dataclass(frozen=True)
class Action:
    """One request. An optional setup event runs immediately before it."""

    kind: str
    operation: str
    arguments: dict[str, str] = field(default_factory=dict, repr=False)
    prompt: str = field(default="", repr=False)
    before: str = ""
    system: str = ""


@dataclass(frozen=True)
class Step:
    label: str
    action: Action
    expected: str = "ok"


@dataclass(frozen=True)
class Agent:
    profile: Profile
    steps: tuple[Step, ...]
    group: str = ""
    timeout: float | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class Observation(Generic[T]):
    profile: Profile
    group: str
    step: Step
    observed: T = field(repr=False)

    @property
    def action(self) -> Action:
        return self.step.action


def simulate(
    agents: Iterable[Agent],
    start: Callable[[Profile], Callable[[Action], T]],
    group: str | None = None,
) -> list[Observation[T]]:
    """Start each selected actor once. Only its profile and actions go to the target.

    Keep the raw return value so a test can check further evidence after the run.
    Target errors propagate to the caller instead of producing a passing report.
    Agent deadlines are cooperative. A target must time out its own blocking calls.
    """
    selected = [a for a in agents if group in (None, "all") or a.group == group]
    if not selected or any(not a.steps for a in selected):
        raise ValueError("Select at least one agent with steps for every agent")
    results = []
    for agent in selected:
        deadline = monotonic() + agent.timeout if agent.timeout is not None else None
        execute = start(agent.profile)
        for step in agent.steps:
            if deadline is not None and monotonic() >= deadline:
                raise TimeoutError("Agent exceeded its execution timeout")
            # Targets can consume or mutate input without changing a later replay.
            observed = execute(deepcopy(step.action))
            if deadline is not None and monotonic() >= deadline:
                raise TimeoutError("Agent exceeded its execution timeout")
            results.append(Observation(agent.profile, agent.group, step, observed))
    return results
