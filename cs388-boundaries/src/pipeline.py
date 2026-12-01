"""One command for each experiment.

    python -m src.pipeline self-test
    python -m src.pipeline freeze --config config.toml
    python -m src.pipeline all --config config.toml
    python -m src.pipeline all --config config-payment.toml

freeze and self-test make no API calls.
all checks the frozen cases, self-tests, probes, reports smoke, runs, and analyzes; smoke never stops a run, and a probe with no tool call or an HTTP error skips that model for that run only.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _config_path(argv: list[str]) -> Path:
    if len(argv) != 2 or argv[0] != "--config":
        raise SystemExit("usage: python -m src.pipeline COMMAND --config FILE")
    return Path(argv[1])


def _apply(path: Path):
    from . import run as runner
    from .prompts import configure
    from .run import use_results
    from .settings import load

    cfg = load(path)
    configure(cfg.task, cfg.state, cfg.states, cfg.conditions, cfg.soul, cfg.canary)
    runner.MODELS = cfg.models
    use_results(cfg.results)
    return cfg


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    command = argv[1]
    if command == "freeze":
        cfg = _apply(_config_path(argv[2:]))
        from .testset import freeze_for
        freeze_for(cfg)
        return 0
    if command == "self-test":
        from .score import self_test
        return self_test()
    if command == "all":
        cfg = _apply(_config_path(argv[2:]))
        from .analyze import analyze, write_hand_check
        from .run import probe, run, smoke
        from .score import self_test
        from .testset import freeze_for

        freeze_for(cfg)
        if self_test() != 0:
            return 1
        probe()
        smoke()
        run()
        analyze(cfg.results)
        if cfg.experiment != "survival":
            write_hand_check(cfg.results)
        return 0
    print(f"unknown command {command}")
    print(__doc__.strip())
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
