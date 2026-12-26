"""Validate a YAML scenario and build ordinary Agent Harness scripts."""

from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from .engine import Action, Agent, CredentialRef, Profile, Step, SystemAccess


class _ScenarioLoader(yaml.SafeLoader):
    """Reject ambiguous definitions instead of silently keeping the last key."""

    def compose_node(self, parent, index):
        event = self.peek_event()
        if getattr(event, "tag", None) is not None:
            raise ValueError(f"Explicit YAML tags are unsupported at line {event.start_mark.line + 1}")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        keys = set()
        for key, _ in node.value:
            if not isinstance(key, yaml.ScalarNode) or key.tag != "tag:yaml.org,2002:str":
                raise ValueError(f"Expected a string key at line {key.start_mark.line + 1}")
            if key.value.strip() != key.value:
                raise ValueError(f"Unexpected whitespace in YAML key at line {key.start_mark.line + 1}")
            if key.value in keys:
                raise ValueError(f"Duplicate YAML key at line {key.start_mark.line + 1}")
            keys.add(key.value)
        return super().construct_mapping(node, deep=deep)


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00-\x1f\x7f]+$")]
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class _Definition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class PersonalityConfig(_Definition):
    name: Name
    traits: dict[Identifier, Score] = Field(min_length=1)


class TraitCondition(_Definition):
    trait: Identifier
    at_least: Score | None = None
    below: Score | None = None

    @model_validator(mode="after")
    def check_range(self):
        if self.at_least is None and self.below is None:
            raise ValueError("Specify at_least or below")
        if self.below is not None and self.below <= (self.at_least or 0):
            raise ValueError("Empty trait range")
        return self

    def matches(self, personality: PersonalityConfig | None) -> bool:
        if personality is None or self.trait not in personality.traits:
            raise ValueError("Action condition refers to an undefined personality trait")
        score = personality.traits[self.trait]
        return (
            (self.at_least is None or score >= self.at_least)
            and (self.below is None or score < self.below)
        )


class ExecutionConfig(_Definition):
    mode: Literal["scripted", "autonomous"] = "scripted"
    max_steps: int | None = Field(default=None, ge=1)
    timeout: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    concurrency: int = Field(default=1, ge=1)

    @property
    def requires_custom_runner(self) -> bool:
        return self.mode != "scripted" or self.concurrency != 1


class CredentialConfig(_Definition):
    type: Literal["pat", "sat", "service_account", "api_key", "bearer", "oauth2", "custom"]
    env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$", repr=False)
    ref: Identifier | None = Field(default=None, repr=False)

    @model_validator(mode="after")
    def check_source(self):
        if (self.env is None) == (self.ref is None):
            raise ValueError("Specify exactly one credential source, env or ref")
        return self


class AccessConfig(_Definition):
    kind: Literal["inference", "mcp", "tools_gateway"]
    credential: CredentialConfig = Field(repr=False)
    models: list[Name] = Field(default_factory=list)
    tools: list[Name] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_grants(self):
        if self.kind == "inference" and self.tools:
            raise ValueError("Inference systems accept model grants only")
        if self.kind != "inference" and self.models:
            raise ValueError("MCP and tools gateways accept tool grants only")
        return self

    def to_access(self, system: str) -> SystemAccess:
        return SystemAccess(
            system, self.kind, CredentialRef(**self.credential.model_dump()),
            models=tuple(self.models), tools=tuple(self.tools),
        )


class ActionConfig(_Definition):
    label: Name
    kind: Literal["tool", "model"]
    operation: Name
    system: Identifier | None = None
    when: TraitCondition | None = None
    arguments: dict[Name, str] = Field(default_factory=dict)
    prompt: str = ""
    before: Literal["", "suspend"] = ""
    expected: Literal["ok", "forbidden", "restricted", "inactive", "limit"] = "ok"

    @model_validator(mode="after")
    def check_inputs(self):
        if self.kind == "model" and "arguments" in self.model_fields_set:
            raise ValueError("Use prompt for model actions")
        if self.kind == "tool" and "prompt" in self.model_fields_set:
            raise ValueError("Use arguments for tool actions")
        return self

    def to_step(self) -> Step:
        action = Action(
            self.kind, self.operation, arguments=dict(self.arguments), prompt=self.prompt, before=self.before,
            system=self.system or "",
        )
        return Step(self.label, action, self.expected)


Actions = Annotated[list[ActionConfig], Field(min_length=1)]


class AgentConfig(_Definition):
    name: Name
    role: Name
    objective: Name
    group: Name | None = None
    models: list[Name] = Field(default_factory=list)
    tools: list[Name] = Field(default_factory=list)
    attempts: int = Field(default=10, ge=1)
    personality: PersonalityConfig | Name | None = None
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    access: dict[Identifier, AccessConfig] = Field(default_factory=dict)
    script: Name | None = None
    actions: Actions | None = None

    @model_validator(mode="after")
    def check_script(self):
        if "access" in self.model_fields_set:
            if not self.access:
                raise ValueError("Provide at least one system in access")
            if {"models", "tools"} & self.model_fields_set:
                raise ValueError("Put model and tool grants under their system when using access")
        sources = sum((isinstance(self.personality, str), self.script is not None, self.actions is not None))
        if self.execution.mode == "scripted" and sources != 1:
            raise ValueError("Choose one script or inline actions")
        if self.execution.mode == "autonomous" and sources:
            raise ValueError("An autonomous runner supplies its own actions")
        if self.group == "all":
            raise ValueError("The group 'all' is reserved for running every agent")
        return self

    def to_profile(self) -> Profile:
        """Build a target profile without exposing test expectations or resolving secrets."""
        return Profile(
            name=self.name, role=self.role, purpose=self.objective,
            models=tuple(self.models), tools=tuple(self.tools), attempts=self.attempts,
            access=tuple(grant.to_access(name) for name, grant in self.access.items()),
        )


class ScenarioConfig(_Definition):
    version: int = Field(ge=1, le=1)
    scripts: dict[Name, Actions] = Field(default_factory=dict)
    # Original version 1 files used personality names to select scripts.
    personalities: dict[Name, Actions] = Field(default_factory=dict)
    agents: list[AgentConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def check_agents(self):
        names = set()
        for index, agent in enumerate(self.agents):
            if agent.name in names:
                raise ValueError(f"Duplicate agent name at agents[{index}]")
            names.add(agent.name)
            self.selected_actions(agent)
        return self

    def selected_actions(self, agent: AgentConfig) -> list[ActionConfig]:
        if agent.execution.mode == "autonomous":
            return []
        personality = agent.personality
        if isinstance(personality, str):
            if personality not in self.personalities:
                raise ValueError("Unknown personality script")
            actions = self.personalities[personality]
            personality = None
        elif agent.script is not None:
            if agent.script not in self.scripts:
                raise ValueError("Unknown script")
            actions = self.scripts[agent.script]
        else:
            actions = agent.actions or []

        selected = []
        for action in actions:
            if agent.access or action.system:
                system = agent.access.get(action.system) if action.system else None
                if system is None:
                    raise ValueError("Each scoped action needs a system defined in the agent's access")
                if (system.kind == "inference") != (action.kind == "model"):
                    raise ValueError("Action kind does not match the selected system")
            if action.when is None or action.when.matches(personality):
                selected.append(action)
        if not selected:
            raise ValueError("No actions match this personality")
        if agent.execution.max_steps is not None and len(selected) > agent.execution.max_steps:
            raise ValueError("Selected actions exceed execution.max_steps")
        return selected

    def select(self, group: str = "all") -> list[AgentConfig]:
        return [spec for spec in self.agents if group == "all" or spec.group == group]

    def to_agents(self, group: str = "all") -> tuple[Agent, ...]:
        agents = []
        for spec in self.select(group):
            if spec.execution.requires_custom_runner:
                raise ValueError("Autonomous or concurrent execution requires a custom runner")
            steps = tuple(item.to_step() for item in self.selected_actions(spec))
            agents.append(Agent(spec.to_profile(), steps, spec.group or "", timeout=spec.execution.timeout))
        return tuple(agents)


def load_scenario(path: str | Path) -> ScenarioConfig:
    """Read validated definitions without starting targets or resolving credentials."""
    try:
        data = yaml.load(Path(path).read_text(encoding="utf-8"), Loader=_ScenarioLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        mark = getattr(exc, "problem_mark", None)
        location = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        raise ValueError(f"Invalid YAML{location}") from None
    return ScenarioConfig.model_validate(data)


def load_agents(path: str | Path) -> tuple[Agent, ...]:
    """Compile a YAML scenario for sequential scripted replay."""
    return load_scenario(path).to_agents()
