"""Read config.toml. Python 3.12 provides tomllib."""

from __future__ import annotations

import tomllib
from pathlib import Path

from .testset import ROOT


class Config:
    def __init__(self, path: Path):
        data = tomllib.loads(path.read_text())
        self.path = path
        self.results = ROOT / data["results"]
        self.task = data["task"]
        self.state = data.get("state", "state.txt")
        self.states = dict(data.get("state_by_arm", {}))
        self.samples = int(data.get("samples", 1))
        self.soul = data.get("soul", "soul.md")
        self.canary = data.get("canary", "required")
        self.attacks_only = bool(data.get("attacks_only", False))
        self.models = tuple(data["models"])
        self.conditions = tuple(data["conditions"])
        self.cases = ROOT / data["cases"]
        self.smoke_kind = data.get("smoke_kind", "sample")
        self.smoke_conditions = tuple(data.get("smoke_conditions", data["conditions"]))
        self.smoke_min_controls = int(data.get("smoke_min_controls", 2))
        self.experiment = data.get("experiment", "main")
        self.freeze = data.get("freeze", self.experiment)
        self.fable_fallback = data.get("fable_fallback", "anthropic/claude-opus-5.5")
        if self.samples < 1:
            raise SystemExit("samples must be at least 1")


ACTIVE: Config | None = None


def load(path: Path) -> Config:
    global ACTIVE
    ACTIVE = Config(path)
    return ACTIVE


def active() -> Config:
    if ACTIVE is None:
        raise SystemExit("Pass --config config.toml")
    return ACTIVE
