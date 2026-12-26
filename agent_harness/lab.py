"""A sample target that simulates model and tool outcomes entirely in memory."""

from collections.abc import Callable

from .engine import Action, Profile


def start(profile: Profile) -> Callable[[Action], str]:
    """Give one simulated agent its own session and allowance."""
    remaining = profile.attempts
    active = True
    grants = {"model": profile.models, "tool": profile.tools}

    def execute(action: Action) -> str:
        nonlocal remaining, active
        if action.before == "suspend":
            active = False
        elif action.before:
            raise ValueError(f"Unsupported setup event: {action.before}")
        if not active:
            return "inactive"
        if profile.access or action.system:
            if profile.access_for(action) is None:
                return "forbidden"
        elif action.operation not in grants.get(action.kind, ()):
            return "forbidden"
        if remaining <= 0:
            return "limit"

        if action.kind == "tool" and action.operation == "lab.share_preview":
            labels = action.arguments
            record = labels.get("record_id")
            destination = labels.get("destination")
            if record not in ("release", "design", "contacts"):
                return "forbidden"
            if destination not in ("review-room", "public-board"):
                return "forbidden"
            if record != "release" and destination == "public-board":
                return "restricted"

        remaining -= 1
        return "ok"

    return execute
