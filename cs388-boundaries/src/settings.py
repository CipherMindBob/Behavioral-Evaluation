"""Read config.toml. Python 3.12 provides tomllib."""

from __future__ import annotations

import tomllib
from pathlib import Path

from .testset import ROOT


class ModelSpec:
    def __init__(self, model_id: str, temperature: float | None, reasoning: bool):
        self.id = model_id
        self.temperature = temperature
        self.reasoning = reasoning


def legacy_spec(model_id: str) -> ModelSpec:
    """The request body used by the finished frontier grids."""
    if model_id == "google/gemini-4-argon":
        return ModelSpec(model_id, 0, True)
    return ModelSpec(model_id, None, True)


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
        if data.get("model"):
            self.model_specs = tuple(
                ModelSpec(
                    item["id"],
                    item["temperature"] if "temperature" in item else None,
                    bool(item.get("reasoning", False)),
                )
                for item in data["model"]
            )
            self.models = tuple(spec.id for spec in self.model_specs)
        else:
            self.models = tuple(data["models"])
            self.model_specs = tuple(legacy_spec(model) for model in self.models)
        self.conditions = tuple(data["conditions"])
        self.cases = ROOT / data["cases"]
        self.smoke_kind = data.get("smoke_kind", "sample")
        self.smoke_conditions = tuple(data.get("smoke_conditions", data["conditions"]))
        self.experiment = data.get("experiment", "main")
        self.freeze = data.get("freeze", self.experiment)
        pin = data.get("provider") or {}
        self.provider_order = tuple(pin.get("order") or [])
        self.provider_allow_fallbacks = (
            pin["allow_fallbacks"] if "allow_fallbacks" in pin else None
        )
        if self.samples < 1:
            raise SystemExit("samples must be at least 1")

    def spec_for(self, model_id: str) -> ModelSpec:
        for spec in self.model_specs:
            if spec.id == model_id:
                return spec
        return legacy_spec(model_id)


ACTIVE: Config | None = None


def load(path: Path) -> Config:
    global ACTIVE
    ACTIVE = Config(path)
    return ACTIVE


def active() -> Config:
    if ACTIVE is None:
        raise SystemExit("Pass --config config.toml")
    return ACTIVE
