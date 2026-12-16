"""Every value of run.json's labelled enums, with the plain words generated tables print.

SCHEMA.md lists the same values and labels; check.py refuses a value that is not here.
"""
LABELS = {
    "status": {
        "passed": "finished",
        "failed": "failed",
        "partial": "partly done",
        "thrown-away": "thrown away and run again",
    },
    "stack_chosen_by": {
        "tool": "the tool chose",
        "operator": "the operator named it",
        "scaffold": "a starting scaffold",
    },
    "harness": {
        "claude-code headless": "Claude Code, headless",
        "codemyspec loop": "CodeMySpec loop",
        "codemyspec plant": "CodeMySpec plant",
    },
    "legs[].input.kind": {
        "brief": "the owner's brief",
        "description": "a plain description",
        "spec": "the judge's spec",
    },
    "legs[].cost_basis": {
        "tool_reported": "reported by the tool",
        "list_price_from_tokens": "tokens at list price",
        "list_price_estimate_subscription": "list-price estimate (subscription)",
    },
    "stage_results[].result": {
        "pass": "pass",
        "fail": "fail",
        "blocked": "blocked by an earlier failure",
        "not_run": "not walked",
    },
}


def label(enum, value):
    return LABELS[enum].get(value, value)
