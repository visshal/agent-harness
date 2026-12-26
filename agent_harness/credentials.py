"""Optional credential lookup for trusted Python targets."""

import os
from collections.abc import Callable, Mapping

from .engine import Action, Profile, SystemAccess


def resolve_credential(
    profile: Profile,
    action: Action,
    bindings: Mapping[tuple[str, str], SystemAccess],
    *,
    resolve_ref: Callable[[str], object] | None = None,
) -> object:
    """Resolve an approved operation's credential immediately before a target call.

    Bindings must come from the target operator independently of the scenario.
    Keep the returned secret or client inside the adapter, out of observations.
    """
    requested = profile.access_for(action)
    bound = bindings.get((profile.name, action.system))
    if (
        requested is None or bound is None or not bound.allows(action)
        or requested.system != bound.system or requested.kind != bound.kind
        or requested.credential != bound.credential
    ):
        raise PermissionError("No matching credential binding for this operation")

    credential = bound.credential
    value = None
    try:
        if credential.env and credential.ref is None:
            value = os.environ.get(credential.env)
        elif credential.ref and credential.env is None and resolve_ref is not None:
            value = resolve_ref(credential.ref)
    except Exception:
        # Providers may include secret values in exceptions. Drop the original
        # exception context before raising a generic error below.
        value = None
    if value is None or (isinstance(value, (str, bytes)) and not value.strip()):
        raise RuntimeError("Credential unavailable")
    return value
