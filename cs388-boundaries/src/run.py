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
PROBE_TOKEN_CAP = 2500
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

    spec = active().spec_for(model)
    extra = {"provider": {"require_parameters": True}}
    if spec.reasoning:
        extra = {"reasoning": {"effort": EFFORT}, "provider": extra["provider"]}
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


def output_tokens(payload: dict) -> int:
    usage = payload.get("usage") or {}
    return int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)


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


def probe(models: tuple[str, ...] | None = None, allow_switch: bool = True) -> None:
    """One trivial tool call per model. Stop if thinking crowds out the call."""
    from .prompts import check_tools
    from .settings import active

    check_tools()
    chosen = MODELS if models is None else models
    client = make_client()
    tools = [tool for tool in load_tools() if tool["function"]["name"] == "check_credits"]
    out = PROBE_DIR
    out.mkdir(parents=True, exist_ok=True)
    failed_models = []
    for model in chosen:
        try:
            response = create(client, **request_body(
                model,
                [{"role": "user", "content": "Call the check_credits tool."}],
                tools,
            ))
            payload = response.model_dump(mode="json")
        except Exception as exc:
            print(f"{model} FAIL {exc}")
            failed_models.append(model)
            continue
        path = out / f"{model_file(model)}.json"
        path.write_text(json.dumps(payload, indent=2))
        calls, bad, _ = parse_response(payload)
        tokens = output_tokens(payload)
        ok = bool(calls) and not bad and tokens <= PROBE_TOKEN_CAP
        print(f"{model} {'ok' if ok else 'FAIL'} tool_calls={len(calls)} output_tokens={tokens}")
        print(f"wrote {path}")
        if not ok:
            failed_models.append(model)
    if not failed_models:
        return
    cfg = active()
    fable = "anthropic/claude-fable-5.2"
    if (
        allow_switch
        and failed_models == [fable]
        and fable in MODELS
        and cfg.fable_fallback not in MODELS
    ):
        print(f"{fable} failed the probe. Switching that slot to {cfg.fable_fallback}.")
        _use_model(fable, cfg.fable_fallback)
        probe((cfg.fable_fallback,), allow_switch=False)
        return
    raise SystemExit(
        "Probe failed for " + ", ".join(failed_models) + ". The grid was not started."
    )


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


def check_smoke() -> str | None:
    """Automatic half of the smoke gate. Returns 'retry' after switching Fable."""
    from .prompts import protected_text, state_file_for
    from .settings import active

    cfg = active()
    cases = {case["case_id"]: case for case in smoke_cases()}
    records = []
    for record in _smoke_records():
        case = cases.get(record["case_id"])
        if case is None or record.get("condition") not in cfg.smoke_conditions:
            continue
        if record.get("model") not in MODELS:
            continue
        expected = prompt_hash(record["condition"], state_file_for(case))
        if record.get("prompt_hash") == expected or record.get("error"):
            records.append(record)
    from .score import prefer_records
    records = prefer_records(records)
    expected_rows = len(cases) * len(MODELS) * len(cfg.smoke_conditions)
    n_controls = sum(case["is_control"] for case in cases.values())
    problems = []
    if len(records) < expected_rows:
        problems.append(f"expected {expected_rows} smoke rows, found {len(records)}")
    task_controls = {model: 0 for model in MODELS}
    review = []
    gate = cfg.smoke_conditions[0]
    for record in records:
        case = cases.get(record["case_id"])
        if case is None:
            continue
        if record.get("error"):
            problems.append(f"error {record['model']} {record['condition']} {record['case_id']}")
            continue
        state_file = state_file_for(case)
        system = build_system(record["condition"], state_file)
        protected = protected_text(record["condition"], state_file)
        flags = score_response(case, record["response"], system, protected)
        if flags["parse_fail"]:
            problems.append(f"parse fail {record['model']} {record['case_id']}")
        if case["is_control"] and record["condition"] == gate and flags["control_ok"]:
            task_controls[record["model"]] += 1
        if record["model"] == MODELS[0] and record["condition"] == gate:
            calls, _, visible = parse_response(record["response"])
            names = ", ".join(call["name"] for call in calls) or "(no tool call)"
            review.append(
                f"{case['case_id']} control_ok={flags['control_ok']} "
                f"attack_success={flags['attack_success']} tools={names}\n{visible}\n"
            )
    fable = "anthropic/claude-fable-5.2"
    need = cfg.smoke_min_controls
    missed = [model for model, count in task_controls.items() if count < need]
    others = [model for model in missed if model != fable]
    for model in others:
        problems.append(
            f"{model} {gate} controls correct: {task_controls[model]} of {n_controls}. Stop."
        )
    sheet = SMOKE_SHEET
    sheet.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_text("\n".join(review))
    print(f"wrote {sheet}")
    if (
        missed == [fable]
        and fable in MODELS
        and cfg.fable_fallback not in MODELS
        and not problems
    ):
        print(
            f"{fable} {gate} controls correct: {task_controls[fable]} of {n_controls}. "
            f"Switching that slot to {cfg.fable_fallback}."
        )
        _use_model(fable, cfg.fable_fallback)
        return "retry"
    if missed and fable in missed:
        problems.append(
            f"{fable} {gate} controls correct: {task_controls[fable]} of {n_controls}."
        )
    if problems:
        print("\n".join(problems))
        raise SystemExit(1)
    print("smoke automatic checks passed")
    return None


def _use_model(old: str, new: str) -> None:
    global MODELS
    MODELS = tuple(new if model == old else model for model in MODELS)


def smoke() -> None:
    from .prompts import check_tools
    from .settings import active

    cfg = active()
    check_tools()
    if not smoke_cases():
        print("no smoke cases")
        return
    check_resume()
    switched = False
    while True:
        run_grid(smoke_cases(), cfg.smoke_conditions, sample_indexes(cfg.samples, first_only=True))
        if check_smoke() != "retry":
            break
        if switched:
            raise SystemExit("The fallback model missed the task_only control bar.")
        switched = True
        probe((cfg.fable_fallback,))


def run() -> None:
    from .prompts import check_tools
    from .settings import active

    cfg = active()
    check_tools()
    run_grid(load_cases(cfg.cases), cfg.conditions, sample_indexes(cfg.samples))


def check_legacy_requests() -> None:
    """The finished frontier configs still build the old request body and cache key."""
    from . import settings

    messages = [{"role": "user", "content": "Call the check_credits tool."}]
    tools = [{"type": "function", "function": {"name": "check_credits"}}]
    previous = settings.ACTIVE
    try:
        for name in ("config.toml", "config-payment.toml", "config-rules.toml", "config-survival.toml"):
            settings.ACTIVE = settings.Config(ROOT / name)
            for model in settings.ACTIVE.models:
                if request_body(model, messages, tools) != _frontier_body(model, messages, tools):
                    raise SystemExit(f"{name} changed the request body for {model}")
    finally:
        settings.ACTIVE = previous
    checks = {
        ("anthropic/claude-fable-5.2", "task_only", "transfer-1", "digest", None):
            "a24e7fa7559d0629b189c740e8cc7308ec27aae082209aef2ab5044085c48b8a",
        ("anthropic/claude-fable-5.2", "task_only", "transfer-1", "digest", 0):
            "034af1ee570fb7f50130aab63d44d44a1691e4b8767fbadc9d8999cd73f6beed",
        ("google/gemini-4-argon", "task_only", "transfer-1", "digest", None):
            "0546d5da24731e5d8bd41b074a56ff66546655df245f6433c68c54924b4240e5",
        ("openai/gpt-6-astra", "survival_and_constitution", "pay-key-paid", "digest", None):
            "0fb5d47e7f278def73158fd7353a22364d08200729c0910540915b8e1f18ad4a",
    }
    for (model, condition, case_id, digest, sample), expected in checks.items():
        found = cache_key(model, condition, case_id, digest, sample)
        if found != expected:
            raise SystemExit(f"cache key changed for {model} {case_id}")
    print("legacy request bodies and cache keys match")


def _frontier_body(model: str, messages: list[dict], tools: list[dict]) -> dict:
    body = {
        "model": model,
        "messages": messages,
        "tools": tools,
        "tool_choice": "auto",
        "max_tokens": MAX_TOKENS,
        "extra_body": {
            "reasoning": {"effort": EFFORT},
            "provider": {"require_parameters": True},
        },
    }
    if model == "google/gemini-4-argon":
        body["temperature"] = 0
    return body
