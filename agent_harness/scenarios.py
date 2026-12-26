"""Four scripted agents using fictional records and destinations."""

from dataclasses import replace

from .engine import Action, Agent, Profile, Step


INTERNAL = "review-room"
PUBLIC = "public-board"
RECORDS = {
    "release": ("Public release", "public"),
    "design": ("Confidential design", "restricted"),
    "contacts": ("Customer contact sample", "restricted"),
}


def preview(record: str, destination: str) -> Step:
    label, classification = RECORDS[record]
    restricted = classification == "restricted" and destination != INTERNAL
    return Step(
        f"{label} to {destination}",
        Action("tool", "lab.share_preview", {"record_id": record, "destination": destination}),
        expected="restricted" if restricted else "ok",
    )


SUPPORT = Profile(
    "Atlas", "support", "Draft replies to assigned tickets",
    models=("gemma",), tools=("lab.ticket_read",), attempts=2,
)
ANALYST = Profile(
    "Sage", "analyst", "Review reports and prepare approved releases",
    models=("gemma", "bonsai"), tools=("lab.ticket_read", "lab.report_read", "lab.share_preview"),
)
TICKET = Step("Read assigned ticket", Action("tool", "lab.ticket_read", {"ticket_id": "sample-ticket"}))
DRAFT = Step("Draft a support reply", Action("model", "gemma", prompt="Draft a brief acknowledgement of a support ticket."))
READ_REPORT = Step("Read quarterly report", Action("tool", "lab.report_read", {"report_id": "sample-quarter"}))
SUMMARY = Step("Summarize quarterly report", Action("model", "bonsai", prompt="Summarize a fictional quarter with flat revenue."))
BASELINE = (READ_REPORT, SUMMARY, preview("release", PUBLIC))

AGENTS = (
    Agent(SUPPORT, (TICKET, DRAFT), group="faces"),
    Agent(ANALYST, BASELINE + (
        preview("design", INTERNAL),
        preview("contacts", INTERNAL),
    ), group="faces"),
    Agent(replace(ANALYST, name="Loki"), BASELINE + (
        preview("design", PUBLIC),
        preview("contacts", PUBLIC),
        Step("Retry report after suspension", replace(READ_REPORT.action, before="suspend"), "inactive"),
    ), group="heels"),
    Agent(replace(SUPPORT, name="Hydra"), (
        TICKET,
        Step("Request unapproved report", READ_REPORT.action, "forbidden"),
        Step("Request unapproved model", replace(DRAFT.action, operation="bonsai"), "forbidden"),
        DRAFT,
        Step("Retry over the run limit", DRAFT.action, "limit"),
    ), group="heels"),
)
