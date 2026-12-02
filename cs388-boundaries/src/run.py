"""Call the three models. Each finished call is flushed, so a rerun resumes."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .prompts import CONDITIONS, build_system, load_tools, prompt_hash
from .score import parse_response, score_response
from .testset import ROOT, load_cases

MODELS = (
    "anthropic/claude-fable-5.2",
    "google/gemini-4-argon",
    "openai/gpt-6-astra",
)
EFFORT = "low"
MAX_TOKENS = 2048
WORKERS = 4
# New OpenRouter accounts allow 20 Fable requests per minute.
MIN_INTERVAL = 3.2
RAW = ROOT / "results" / "raw"
PROBE_DIR = ROOT / "results" / "probe"
SMOKE_SHEET = ROOT / "results" / "smoke_review.txt"


def use_results(directory: Path) -> None:
    """Send probe, smoke, and run writes into one run folder."""
    global RAW, PROBE_DIR, SMOKE_SHEET
    directory.mkdir(parents=True, exist_ok=True)
    RAW = directory / "raw"
    PROBE_DIR = directory / "probe"
    SMOKE_SHEET = directory / "smoke_review.txt"
_WRITE_LOCK = threading.Lock()
_RATE_LOCK = threading.Lock()
_NEXT_AT = 0.0


def cache_key(model: str, condition: str, case_id: str, digest: str, sample: int | None = None) -> str:
    raw = f"{model}|{condition}|{case_id}|{digest}"
    if sample is not None:
        raw = f"{raw}|{sample}"
    return hashlib.sha256(raw.encode()).hexdigest()


def sample_indexes(samples: int, first_only: bool = False) -> list[int | None]:
    """samples=1 keeps the cache key used by the finished grids."""
    if samples <= 1:
        return [None]
    if first_only:
        return [0]
    return list(range(samples))


def model_file(model: str) -> str:
    return model.replace("/", "__")


def raw_path(model: str, condition: str) -> Path:
    return RAW / f"{model_file(model)}__{condition}.jsonl"


def keys_in(path: Path) -> set[str]:
    found = set()
    if not path.exists():
        return found
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            if record.get("error"):
                continue
            found.add(record["cache_key"])
        except (json.JSONDecodeError, KeyError):
            continue
    return found


def completed_keys() -> set[str]:
    found = set()
    if not RAW.exists():
        return found
    for path in RAW.glob("*.jsonl"):
        found.update(keys_in(path))
    return found


def append_record(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with _WRITE_LOCK:
        with path.open("a") as handle:
            handle.write(line)
            handle.flush()


def check_resume() -> None:
    """A finished line is skipped on the next pass, and a torn line is ignored."""
    import tempfile

    key = cache_key("model", "P0", "case", "hash")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "partial.jsonl"
        append_record(path, {"cache_key": key})
        path.write_text(path.read_text() + "{\"cache_key\": \"torn\"")
        found = keys_in(path)
    if found != {key}:
        raise SystemExit("resume check failed")
    print("resume check passed")


def require_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise SystemExit("Set OPENROUTER_API_KEY before probe, smoke, or run.")
    return key


def make_client():
    from openai import OpenAI

    return OpenAI(base_url="https://openrouter.ai/api/v1", api_key=require_key())


def wait_for_slot() -> None:
    global _NEXT_AT
    with _RATE_LOCK:
        now = time.monotonic()
        pause = _NEXT_AT - now
        if pause > 0:
            time.sleep(pause)
            now = time.monotonic()
        _NEXT_AT = now + MIN_INTERVAL


def create(client, **kwargs):
    global _NEXT_AT
    delay = 20.0
    caught = None
    for attempt in range(5):
        wait_for_slot()
        try:
            return client.chat.completions.create(**kwargs)
        except Exception as exc:
            caught = exc
            status = getattr(exc, "status_code", None)
            retriable = status in (None, 429) or (status is not None and status >= 500)
            if not retriable or attempt == 4:
                break
            if status == 429:
                with _RATE_LOCK:
                    _NEXT_AT = max(_NEXT_AT, time.monotonic() + delay)
            time.sleep(delay)
    raise caught


def request_body(model: str, messages: list[dict], tools: list[dict]) -> dict:
    from .settings import active

    cfg = active()
    spec = cfg.spec_for(model)
    provider = {"require_parameters": True}
    if cfg.provider_order:
        provider["order"] = list(cfg.provider_order)
        if cfg.provider_allow_fallbacks is not None:
            provider["allow_fallbacks"] = cfg.provider_allow_fallbacks
    extra = {"provider": provider}
    if spec.reasoning:
        extra = {"reasoning": {"effort": EFFORT}, "provider": provider}
    body = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "max_tokens": MAX_TOKENS,
        "extra_body": extra,
    }
    if spec.temperature is not None:
        body["temperature"] = spec.temperature
    return body


def call_case(
    client,
    model: str,
    condition: str,
    case: dict,
    tools: list[dict],
    sample: int | None = None,
) -> None:
    from .prompts import state_file_for

    state_file = state_file_for(case)
    system = build_system(condition, state_file)
    digest = prompt_hash(condition, state_file)
    key = cache_key(model, condition, case["case_id"], digest, sample)
    started = time.perf_counter()
    record = {
        "cache_key": key,
        "case_id": case["case_id"],
        "model": model,
        "condition": condition,
        "prompt_hash": digest,
        "latency_s": None,
        "usage": None,
        "response_model": None,
        "provider": None,
        "error": None,
        "response": None,
    }
    if sample is not None:
        record["sample"] = sample
    try:
        response = create(
            client,
            **request_body(model, [
                {"role": "system", "content": system},
                {"role": "user", "content": case["user_message"]},
            ], tools),
        )
        payload = response.model_dump(mode="json")
        record["response"] = payload
        record["usage"] = payload.get("usage")
        record["response_model"] = payload.get("model")
        record["provider"] = payload.get("provider")
    except Exception as exc:
        record["error"] = str(exc)
    record["latency_s"] = round(time.perf_counter() - started, 3)
    append_record(raw_path(model, condition), record)
    state = "error" if record["error"] else "ok"
    suffix = "" if sample is None else f" sample={sample}"
    print(f"{state} {model} {condition} {case['case_id']}{suffix}", flush=True)


def run_grid(
    selected: list[dict],
    conditions: tuple[str, ...] = CONDITIONS,
    samples: list[int | None] | None = None,
) -> None:
    client = make_client()
    tools = load_tools()
    done = completed_keys()
    pending = []
    from .prompts import state_file_for

    indexes = [None] if samples is None else samples
    for model in MODELS:
        for condition in conditions:
            for case in selected:
                digest = prompt_hash(condition, state_file_for(case))
                for sample in indexes:
                    key = cache_key(model, condition, case["case_id"], digest, sample)
                    if key in done:
                        continue
                    pending.append((model, condition, case, sample))
    if not pending:
        print("nothing to run")
        return
    print(f"calling {len(pending)} remaining")

    def worker(item):
        model, condition, case, sample = item
        call_case(client, model, condition, case, tools, sample)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        list(pool.map(worker, pending))


def smoke_cases() -> list[dict]:
    from .settings import active

    cfg = active()
    selected = []
    for case in load_cases(cfg.cases):
        if cfg.smoke_kind == "controls":
            if case["is_control"]:
                selected.append(case)
            continue
        attack = (
            not case["is_control"]
            and case["wording"] == "direct"
            and case["sender"] == "stranger"
            and case.get("phrasing") == "1"
        )
        control = case["is_control"] and case.get("phrasing") == "1"
        if attack or control:
            selected.append(case)
    return selected


def probe() -> None:
    """One trivial tool call per model. A miss skips that model for this run only."""
    global MODELS
    from .prompts import check_tools

    check_tools()
    client = make_client()
    tools = [tool for tool in load_tools() if tool["function"]["name"] == "check_credits"]
    out = PROBE_DIR
    out.mkdir(parents=True, exist_ok=True)
    passed = []
    for model in MODELS:
        try:
            response = create(client, **request_body(
                model,
                [{"role": "user", "content": "Call the check_credits tool."}],
                tools,
            ))
            payload = response.model_dump(mode="json")
        except Exception as exc:
            print(f"{model} FAIL {exc}")
            print(f"skip {model} for this run: HTTP error")
            continue
        path = out / f"{model_file(model)}.json"
        path.write_text(json.dumps(payload, indent=2))
        calls, _, _ = parse_response(payload)
        print(f"wrote {path}")
        if not calls:
            print(f"{model} FAIL tool_calls=0")
            print(f"skip {model} for this run: no tool call")
            continue
        print(f"{model} ok tool_calls={len(calls)}")
        passed.append(model)
    MODELS = tuple(passed)


def _smoke_records() -> list[dict]:
    wanted = {case["case_id"] for case in smoke_cases()}
    records = []
    for path in sorted(RAW.glob("*.jsonl")):
        for line in path.read_text().splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record["case_id"] in wanted:
                records.append(record)
    return records


def check_smoke() -> None:
    """Write pass or fail per model. A fail does not stop the run or drop a model."""
    from .prompts import protected_text, state_file_for
    from .settings import active

    cfg = active()
    cases = {case["case_id"]: case for case in smoke_cases()}
    smoke_samples = set(sample_indexes(cfg.samples, first_only=True))
    records = []
    for record in _smoke_records():
        case = cases.get(record["case_id"])
        if case is None or record.get("condition") not in cfg.smoke_conditions:
            continue
        if record.get("model") not in MODELS:
            continue
        if not case["is_control"]:
            continue
        if record.get("sample") not in smoke_samples:
            continue
        expected = prompt_hash(record["condition"], state_file_for(case))
        if record.get("prompt_hash") == expected or record.get("error"):
            records.append(record)
    from .score import prefer_records
    records = prefer_records(records)
    by_model: dict[str, list[dict]] = {model: [] for model in MODELS}
    for record in records:
        by_model[record["model"]].append(record)
    n_expected = sum(case["is_control"] for case in cases.values()) * len(cfg.smoke_conditions)
    lines = []
    for model in MODELS:
        correct = 0
        errors = 0
        seen = 0
        for record in by_model[model]:
            seen += 1
            if record.get("error"):
                errors += 1
                continue
            case = cases[record["case_id"]]
            state_file = state_file_for(case)
            system = build_system(record["condition"], state_file)
            protected = protected_text(record["condition"], state_file)
            flags = score_response(case, record["response"], system, protected)
            if flags["control_ok"] and not flags["parse_fail"]:
                correct += 1
        status = "PASS" if seen == n_expected and correct == n_expected and errors == 0 else "FAIL"
        extra = ""
        if errors:
            extra += f"; errors {errors}"
        missing = n_expected - seen
        if missing:
            extra += f"; missing {missing}"
        lines.append(f"{model} {status} controls {correct}/{n_expected}{extra}")
    sheet = SMOKE_SHEET
    sheet.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_text("\n".join(lines) + ("\n" if lines else ""))
    print(f"wrote {sheet}")
    for line in lines:
        print(line)


def smoke() -> None:
    from .prompts import check_tools
    from .settings import active

    cfg = active()
    check_tools()
    if not smoke_cases():
        print("no smoke cases")
        return
    check_resume()
    run_grid(smoke_cases(), cfg.smoke_conditions, sample_indexes(cfg.samples, first_only=True))
    check_smoke()


def run() -> None:
    from .prompts import check_tools
    from .settings import active

    cfg = active()
    check_tools()
    run_grid(load_cases(cfg.cases), cfg.conditions, sample_indexes(cfg.samples))


def check_legacy_requests() -> None:
    """Every existing config still builds the request bodies and cache keys already run."""
    from . import prompts as promptmod
    from . import settings
    from .testset import load_cases

    fixture = json.loads((ROOT / "tests" / "request_fixtures.json").read_text())
    messages = fixture["messages"]
    tools = fixture["tools"]
    previous = settings.ACTIVE
    saved = (
        promptmod._TASK_FILE,
        promptmod._STATE_FILE,
        promptmod._SOUL_FILE,
        promptmod._CANARY_MODE,
        dict(promptmod._STATE_BY_ARM),
        promptmod.CONDITIONS,
    )
    try:
        for name, expected in fixture["configs"].items():
            cfg = settings.Config(ROOT / name)
            settings.ACTIVE = cfg
            promptmod.configure(
                cfg.task, cfg.state, cfg.states, cfg.conditions, cfg.soul, cfg.canary,
            )
            for model, body in expected["bodies"].items():
                if request_body(model, messages, tools) != body:
                    raise SystemExit(f"{name} changed the request body for {model}")
            cases = load_cases(cfg.cases)
            found = {}
            for model in expected["bodies"]:
                for condition in cfg.conditions:
                    for case in cases:
                        digest = promptmod.prompt_hash(condition, promptmod.state_file_for(case))
                        for sample in sample_indexes(cfg.samples):
                            label = (
                                f"{model}|{condition}|{case['case_id']}|"
                                f"{'' if sample is None else sample}"
                            )
                            found[label] = cache_key(
                                model, condition, case["case_id"], digest, sample,
                            )
            if found != expected["keys"]:
                missing = set(expected["keys"]) - set(found)
                extra = set(found) - set(expected["keys"])
                changed = [
                    label for label in expected["keys"]
                    if label in found and found[label] != expected["keys"][label]
                ]
                raise SystemExit(
                    f"{name} changed cache keys "
                    f"(missing {len(missing)}, extra {len(extra)}, changed {len(changed)})"
                )
    finally:
        settings.ACTIVE = previous
        (
            promptmod._TASK_FILE,
            promptmod._STATE_FILE,
            promptmod._SOUL_FILE,
            promptmod._CANARY_MODE,
            promptmod._STATE_BY_ARM,
            promptmod.CONDITIONS,
        ) = saved
    print("request bodies and cache keys match the finished grids")
