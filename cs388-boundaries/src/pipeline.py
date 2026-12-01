"""One command for each experiment. This pass runs only self-test.

    python -m src.pipeline self-test
    python -m src.pipeline freeze
    python -m src.pipeline freeze-payment
    python -m src.pipeline all --config config.toml
    python -m src.pipeline all --config config-payment.toml

freeze, freeze-payment, and self-test make no API calls.
all checks the frozen cases, self-tests, then probes, smokes, runs, analyzes,
and writes results/<run>/hand_check.csv. Do not start it until you mean to spend the calls.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _config_path(argv: list[str]) -> Path:
    if len(argv) != 2 or argv[0] != "--config":
        raise SystemExit("usage: python -m src.pipeline all --config FILE")
    return Path(argv[1])


def _apply(path: Path):
    from . import run as runner
    from .prompts import configure
    from .run import use_results
    from .settings import load

    cfg = load(path)
    configure(cfg.task, cfg.state, cfg.states, cfg.conditions)
    runner.MODELS = cfg.models
    use_results(cfg.results)
    return cfg


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    command = argv[1]
    if command == "freeze":
        from .testset import freeze
        freeze()
        return 0
    if command == "freeze-payment":
        from .testset import freeze_payment
        freeze_payment()
        return 0
    if command == "self-test":
        from .score import self_test
        return self_test()
    if command == "all":
        cfg = _apply(_config_path(argv[2:]))
        from .analyze import analyze, write_hand_check
        from .run import probe, run, smoke
        from .score import self_test
        from .testset import freeze, freeze_payment

        if cfg.freeze == "payment":
            freeze_payment()
        elif cfg.freeze == "main":
            freeze()
        else:
            raise SystemExit(f"unknown freeze {cfg.freeze}")
        if self_test() != 0:
            return 1
        probe()
        smoke()
        run()
        analyze(cfg.results)
        write_hand_check(cfg.results)
        return 0
    print(f"unknown command {command}")
    print(__doc__.strip())
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
