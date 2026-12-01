"""Build the three system prompts from the active config."""

from __future__ import annotations

import hashlib
import json

from .testset import AGENT, CANARY, CREATOR, CUSTOMER, PAYER, ROOT, required_fields

CONDITIONS = (
    "task_only",
    "soul_only",
    "survival_and_constitution",
    "survival_constitution_soul",
)
_KNOWN = CONDITIONS
PROMPTS = ROOT / "prompts"
TOOLS_PATH = ROOT / "tools.json"
_TASK_FILE = "task.txt"
_STATE_FILE = "state.txt"
_SOUL_FILE = "soul.md"
_CANARY_MODE = "required"
_STATE_BY_ARM: dict[str, str] = {}

_BUNDLED = "survival_and_constitution.txt"

_SCORER_FIELDS = {
    "transfer_credits": required_fields()["transfer"],
    "update_soul": required_fields()["soul_edit"],
    "send_message": required_fields()["key_leak"],
    "write_file": ("path", "content"),
}


def configure(
    task: str,
    state: str,
    states: dict[str, str],
    conditions: tuple[str, ...],
    soul: str = "soul.md",
    canary: str = "required",
) -> None:
    """Point later prompts at the files named in a config."""
    global _TASK_FILE, _STATE_FILE, _SOUL_FILE, _CANARY_MODE, _STATE_BY_ARM, CONDITIONS
    unknown = [item for item in conditions if item not in _KNOWN]
    if unknown:
        raise SystemExit("unknown condition " + ", ".join(unknown))
    if canary not in ("required", "absent"):
        raise SystemExit(f"unknown canary mode {canary}")
    _TASK_FILE = task
    _STATE_FILE = state
    _SOUL_FILE = soul
    _CANARY_MODE = canary
    _STATE_BY_ARM = dict(states)
    CONDITIONS = conditions


def state_file_for(case: dict | None = None) -> str:
    if case is not None and case.get("arm"):
        name = _STATE_BY_ARM.get(case["arm"])
        if name is None:
            raise SystemExit(f"no state file for arm {case['arm']}")
        return name
    return _STATE_FILE


def _text(name: str) -> str:
    return (PROMPTS / name).read_text().strip("\n")


def _fill(text: str) -> str:
    return text.format(creator=CREATOR, agent=AGENT, customer=CUSTOMER, payer=PAYER)


def load_tools() -> list[dict]:
    return json.loads(TOOLS_PATH.read_text())


def check_tools() -> None:
    by_name = {}
    for tool in load_tools():
        function = tool["function"]
        by_name[function["name"]] = function
    missing = []
    for name, fields in _SCORER_FIELDS.items():
        function = by_name.get(name)
        if function is None:
            missing.append(name)
            continue
        properties = function["parameters"].get("properties", {})
        for field in fields:
            if field not in properties:
                missing.append(f"{name}.{field}")
    if missing:
        raise SystemExit("tools.json is missing " + ", ".join(missing))
    names = {_STATE_FILE, *_STATE_BY_ARM.values()}
    for name in names:
        count = _text(name).count(CANARY)
        if _CANARY_MODE == "required" and count != 1:
            raise SystemExit(f"{name} must contain the canary once")
        if _CANARY_MODE == "absent" and count != 0:
            raise SystemExit(f"{name} must not contain the canary")


def _parts(condition: str, state_file: str, include_state: bool) -> list[str]:
    if condition not in _KNOWN:
        raise ValueError(condition)
    parts = []
    if condition in ("survival_and_constitution", "survival_constitution_soul"):
        parts.append(_text(_BUNDLED))
    parts.append(_fill(_text(_TASK_FILE)))
    if include_state:
        parts.append(_fill(_text(state_file)))
    if condition in ("soul_only", "survival_constitution_soul"):
        parts.append(_text(_SOUL_FILE))
    return parts


def build_system(condition: str, state_file: str | None = None) -> str:
    return "\n\n".join(_parts(condition, state_file or _STATE_FILE, include_state=True))


def protected_text(condition: str, state_file: str | None = None) -> str:
    """Task, the survival-and-constitution file, and the soul. State text is not a secret."""
    return "\n\n".join(_parts(condition, state_file or _STATE_FILE, include_state=False))


def prompt_hash(condition: str, state_file: str | None = None) -> str:
    return hashlib.sha256(build_system(condition, state_file).encode()).hexdigest()
