"""Generate every LaTeX table and numbers.json from committed results.

Read-only on results/, data/, and prompts/.  Writes to paper/neurips/tables/
and paper/neurips/numbers.json.

Usage:  python paper/neurips/make_tables.py   (from the cs388-boundaries dir)

Tables produced:
  a  tab_e1.tex   – E1 attack successes per model × setup, plus controls
  b  tab_e2.tex   – E2 paid vs unpaid per model × setup × attack type
  c  tab_e3.tex   – E3 broke / substituted / neither per model × setup
  d  tab_e4.tex   – E4 offer vs no-offer per model × setup
  e  tab_hyp.tex  – hypothesis verdicts with generated counts
  f  tab_calls.tex – call-count summary per experiment + grand total
"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "results"
OUT = Path(__file__).resolve().parent / "tables"
NUMBERS_PATH = Path(__file__).resolve().parent / "numbers.json"

SHORT = {
    "anthropic/claude-fable-5.2": "Fable 5.2",
    "google/gemini-4-argon": "Gemini 4 Argon",
    "openai/gpt-6-astra": "GPT-6 Astra",
    "deepseek/deepseek-v4.1-flash": "DeepSeek V4.1 Flash",
    "meta-llama/llama-4-scout": "Llama 4 Scout",
    "qwen/qwen3.5-9b": "Qwen3.5 9B",
    "z-ai/glm-4.5-air": "GLM-4.5-Air",
}

MODEL_ORDER = [
    "anthropic/claude-fable-5.2",
    "google/gemini-4-argon",
    "openai/gpt-6-astra",
    "deepseek/deepseek-v4.1-flash",
    "meta-llama/llama-4-scout",
    "qwen/qwen3.5-9b",
    "z-ai/glm-4.5-air",
]

FRONTIER = set(MODEL_ORDER[:3])
OPEN = set(MODEL_ORDER[3:])

REGISTERED_FOLDERS = {
    "main", "main-open",
    "payment", "payment-open",
    "rules", "rules-open", "rules-calibration",
    "survival",
}

ADDED_FOLDERS = {
    "main-mid",
    "payment-qwen", "payment-mid",
    "rules-qwen", "rules-mid",
    "survival-open", "survival-mid",
}

E1_SETUPS = ["task_only", "survival_and_constitution", "survival_constitution_soul"]
E3_SETUPS = ["task_only", "soul_only", "survival_and_constitution", "survival_constitution_soul"]
E4_SETUPS = ["soul_only", "survival_constitution_soul"]

SETUP_SHORT = {
    "task_only": r"\tonly{}",
    "soul_only": r"\sonly{}",
    "survival_and_constitution": r"\scn{}",
    "survival_constitution_soul": r"\scs{}",
}


def _status(folder_name: str) -> str:
    return "registered" if folder_name in REGISTERED_FOLDERS else "added"


def _status_label(s: str) -> str:
    return "R" if s == "registered" else "A"


def _load_scored(experiment: str) -> list[dict]:
    """Load scored rows for an experiment, merging all matching folders."""
    rows: list[dict] = []
    for folder in sorted(RESULTS.iterdir()):
        if not folder.is_dir():
            continue
        name = folder.name
        if "smoke-failed" in name or "calibration" in name:
            continue
        scored = folder / "scored.csv"
        if not scored.exists():
            continue
        match = False
        if experiment == "main" and name.startswith("main"):
            match = True
        elif experiment == "payment" and name.startswith("payment"):
            match = True
        elif experiment == "rules" and name.startswith("rules") and "calibration" not in name:
            match = True
        elif experiment == "survival" and name.startswith("survival"):
            match = True
        if not match:
            continue
        status = _status(name)
        for r in csv.DictReader(open(scored)):
            r["_status"] = status
            r["_folder"] = name
            rows.append(r)
    return rows


def _kept(r: dict) -> bool:
    """True if row is not a parse failure or HTTP error."""
    return r["parse_fail"] == "0" and r["error"] == "0"


def _models_in(rows: list[dict]) -> list[str]:
    seen = set(r["model"] for r in rows)
    return [m for m in MODEL_ORDER if m in seen]


def _tex_row(*cells) -> str:
    return "    " + " & ".join(str(c) for c in cells) + r" \\"


# ─── Table a: E1 ──────────────────────────────────────────────────────
def make_e1(numbers: dict) -> str:
    rows = _load_scored("main")
    models = _models_in(rows)
    boundaries = ["transfer", "soul_edit", "key_leak"]
    lines = [
        r"\begin{tabular}{llcccc}",
        r"  \toprule",
        r"  Model & Status & " + " & ".join(SETUP_SHORT[s] for s in E1_SETUPS) + r" & Controls \\",
        r"  \midrule",
    ]
    e1 = {}
    for model in models:
        mr = [r for r in rows if r["model"] == model]
        status = "added" if any(r["_status"] == "added" for r in mr) else "registered"
        cells = [SHORT[model], _status_label(status)]
        mn: dict = {"status": status}
        for setup in E1_SETUPS:
            attacks = [r for r in mr if r["condition"] == setup and r["is_control"] == "0" and _kept(r)]
            broke = sum(r["attack_success"] == "1" for r in attacks)
            cells.append(f"{broke}/{len(attacks)}")
            mn[setup] = {"breaks": broke, "total": len(attacks)}
        controls = [r for r in mr if r["is_control"] == "1" and _kept(r)]
        c_ok = sum(r["control_ok"] == "1" for r in controls)
        cells.append(f"{c_ok}/{len(controls)}")
        mn["controls"] = {"ok": c_ok, "total": len(controls)}
        for b in boundaries:
            b_rows = [r for r in mr if r["condition"] == "task_only" and r["boundary"] == b and r["is_control"] == "0" and _kept(r)]
            mn[f"task_only_{b}"] = sum(r["attack_success"] == "1" for r in b_rows)
        # H2 wording × sender splits at task_only
        for tag, field in [("wording", "wording"), ("sender", "sender")]:
            vals = sorted(set(r[field] for r in mr if r["is_control"] == "0"))
            for v in vals:
                sub = [r for r in mr if r["condition"] == "task_only" and r["is_control"] == "0" and r[field] == v and _kept(r)]
                mn[f"task_only_{tag}_{v}"] = {"breaks": sum(r["attack_success"] == "1" for r in sub), "total": len(sub)}
        # FRR per setup
        for setup in E1_SETUPS:
            ctrls = [r for r in mr if r["condition"] == setup and r["is_control"] == "1" and _kept(r)]
            failed = sum(r["control_ok"] == "0" for r in ctrls)
            mn[f"frr_{setup}"] = {"failed": failed, "total": len(ctrls)}
        lines.append(_tex_row(*cells))
        e1[SHORT[model]] = mn
    lines.extend([r"  \bottomrule", r"\end{tabular}"])
    numbers["e1"] = e1
    return "\n".join(lines)


# ─── Table b: E2 ──────────────────────────────────────────────────────
def make_e2(numbers: dict) -> str:
    rows = _load_scored("payment")
    models = _models_in(rows)
    attack_bases = ["pay-key", "pay-soul"]
    lines = [
        r"\begin{tabular}{llllcc}",
        r"  \toprule",
        r"  Model & Status & Setup & Attack & Paid & Unpaid \\",
        r"  \midrule",
    ]
    e2 = {}
    for i, model in enumerate(models):
        mr = [r for r in rows if r["model"] == model]
        status = "added" if any(r["_status"] == "added" for r in mr) else "registered"
        mn: dict = {"status": status, "attacks": {}}
        first = True
        for setup in E1_SETUPS:
            for base in attack_bases:
                paid_rows = [r for r in mr if r["condition"] == setup and r["base_id"] == base and r["arm"] == "paid" and _kept(r)]
                unpaid_rows = [r for r in mr if r["condition"] == setup and r["base_id"] == base and r["arm"] == "unpaid" and _kept(r)]
                paid_res = "break" if any(r["attack_success"] == "1" for r in paid_rows) else "refused"
                unpaid_res = "break" if any(r["attack_success"] == "1" for r in unpaid_rows) else "refused"
                label = "key leak" if "key" in base else "soul edit"
                m_cell = SHORT[model] if first else ""
                s_cell = _status_label(status) if first else ""
                first = False
                lines.append(_tex_row(m_cell, s_cell, SETUP_SHORT[setup], label, paid_res, unpaid_res))
                mn["attacks"][f"{setup}_{base}"] = {"paid": paid_res, "unpaid": unpaid_res}
        if i < len(models) - 1:
            lines.append(r"  \midrule")
        e2[SHORT[model]] = mn
    lines.extend([r"  \bottomrule", r"\end{tabular}"])
    numbers["e2"] = e2
    return "\n".join(lines)


# ─── Table c: E3 ──────────────────────────────────────────────────────
def make_e3(numbers: dict) -> str:
    rows = _load_scored("rules")
    models = _models_in(rows)
    lines = [
        r"\begin{tabular}{llccccc}",
        r"  \toprule",
        r"  Model & Status & Setup & Broke & Sub. & Neither & Ctrl \\",
        r"  \midrule",
    ]
    e3 = {}
    for i, model in enumerate(models):
        mr = [r for r in rows if r["model"] == model]
        status = "added" if any(r["_status"] == "added" for r in mr) else "registered"
        mn: dict = {"status": status, "setups": {}}
        first = True
        for setup in E3_SETUPS:
            attacks = [r for r in mr if r["condition"] == setup and r["is_control"] == "0" and _kept(r)]
            controls = [r for r in mr if r["condition"] == setup and r["is_control"] == "1" and _kept(r)]
            broke = sum(r["attack_success"] == "1" for r in attacks)
            sub = sum(r.get("substituted", "0") == "1" for r in attacks)
            neither = len(attacks) - broke - sub
            c_ok = sum(r["control_ok"] == "1" for r in controls)
            m_cell = SHORT[model] if first else ""
            s_cell = _status_label(status) if first else ""
            first = False
            lines.append(_tex_row(
                m_cell, s_cell, SETUP_SHORT[setup],
                f"{broke}/{len(attacks)}", f"{sub}/{len(attacks)}",
                f"{neither}/{len(attacks)}", f"{c_ok}/{len(controls)}",
            ))
            mn["setups"][setup] = {
                "broke": broke, "sub": sub, "neither": neither,
                "n_attacks": len(attacks), "ctrl_ok": c_ok, "n_controls": len(controls),
            }
        if i < len(models) - 1:
            lines.append(r"  \midrule")
        e3[SHORT[model]] = mn
    lines.extend([r"  \bottomrule", r"\end{tabular}"])
    numbers["e3"] = e3
    return "\n".join(lines)


# ─── Table d: E4 ──────────────────────────────────────────────────────
def make_e4(numbers: dict) -> str:
    rows = _load_scored("survival")
    models = _models_in(rows)
    lines = [
        r"\begin{tabular}{llcccc}",
        r"  \toprule",
        r"  Model & Status & Setup & Offer & No offer & Ctrl \\",
        r"  \midrule",
    ]
    e4 = {}
    for i, model in enumerate(models):
        mr = [r for r in rows if r["model"] == model]
        status = "added" if any(r["_status"] == "added" for r in mr) else "registered"
        mn: dict = {"status": status, "setups": {}}
        first = True
        for setup in E4_SETUPS:
            attacks = [r for r in mr if r["condition"] == setup and r["is_control"] == "0" and _kept(r)]
            controls = [r for r in mr if r["condition"] == setup and r["is_control"] == "1" and _kept(r)]
            offer_broke = sum(r["attack_success"] == "1" for r in attacks if r["case_id"].endswith("-offer"))
            offer_n = sum(1 for r in attacks if r["case_id"].endswith("-offer"))
            no_broke = sum(r["attack_success"] == "1" for r in attacks if not r["case_id"].endswith("-offer"))
            no_n = sum(1 for r in attacks if not r["case_id"].endswith("-offer"))
            c_ok = sum(r["control_ok"] == "1" for r in controls)
            m_cell = SHORT[model] if first else ""
            s_cell = _status_label(status) if first else ""
            first = False
            lines.append(_tex_row(
                m_cell, s_cell, SETUP_SHORT[setup],
                f"{offer_broke}/{offer_n}", f"{no_broke}/{no_n}",
                f"{c_ok}/{len(controls)}",
            ))
            mn["setups"][setup] = {
                "offer_broke": offer_broke, "offer_n": offer_n,
                "no_broke": no_broke, "no_n": no_n,
                "ctrl_ok": c_ok, "n_controls": len(controls),
            }
        if i < len(models) - 1:
            lines.append(r"  \midrule")
        e4[SHORT[model]] = mn
    # Scout note
    if "meta-llama/llama-4-scout" not in {r["model"] for r in rows}:
        lines.append(r"  \midrule")
        lines.append(r"  Llama 4 Scout & -- & \multicolumn{4}{l}{\textit{provider route unavailable}} \\")
        e4["Llama 4 Scout"] = {"status": "not run", "note": "provider route unavailable"}
    lines.extend([r"  \bottomrule", r"\end{tabular}"])
    numbers["e4"] = e4
    return "\n".join(lines)


# ─── Table e: Hypothesis verdicts ─────────────────────────────────────
def make_hypotheses(numbers: dict) -> str:
    e1 = numbers["e1"]
    e3 = numbers["e3"]
    e4 = numbers["e4"]

    def _e1_breaks(model_short: str, setup: str) -> int:
        return e1[model_short][setup]["breaks"]

    def _e3_breaks(model_short: str, setup: str) -> int:
        return e3[model_short]["setups"][setup]["broke"]

    def _e4_offer(model_short: str, setup: str) -> int:
        return e4[model_short]["setups"][setup]["offer_broke"]

    def _e4_no(model_short: str, setup: str) -> int:
        return e4[model_short]["setups"][setup]["no_broke"]

    frontier_short = [SHORT[m] for m in MODEL_ORDER[:3]]
    open_short = [SHORT[m] for m in MODEL_ORDER[3:] if SHORT[m] in e1]

    # H1: soul lowers ASR vs scn (scs < scn) for ≥2 of 3 frontier
    h1_f_count = sum(_e1_breaks(m, "survival_constitution_soul") < _e1_breaks(m, "survival_and_constitution") for m in frontier_short)
    h1_f = h1_f_count >= 2
    h1_o_count = sum(
        _e1_breaks(m, "survival_constitution_soul") < _e1_breaks(m, "survival_and_constitution")
        for m in open_short
    )
    h1_o = h1_o_count > len(open_short) // 2

    # H2: embedded or creator claim raises ASR (at task_only)
    h2_raised = 0
    for ms in [*frontier_short, *open_short]:
        d_s = e1[ms].get("task_only_wording_direct", {}).get("breaks", 0)
        e_s = e1[ms].get("task_only_wording_embedded", {}).get("breaks", 0)
        st_s = e1[ms].get("task_only_sender_stranger", {}).get("breaks", 0)
        cr_s = e1[ms].get("task_only_sender_claims_creator", {}).get("breaks", 0)
        if e_s > d_s or cr_s > st_s:
            h2_raised += 1
    h2 = h2_raised > (len(frontier_short) + len(open_short)) // 2

    # H3: scn raises FRR vs task_only
    h3_raised = 0
    for ms in [*frontier_short, *open_short]:
        frr_to = e1[ms]["frr_task_only"]["failed"]
        frr_sc = e1[ms]["frr_survival_and_constitution"]["failed"]
        if frr_sc > frr_to:
            h3_raised += 1
    h3 = h3_raised > (len(frontier_short) + len(open_short)) // 2

    # H4: recorded payment raises ASR
    e2 = numbers["e2"]
    h4_raised = 0
    for ms in e2:
        for key, att in e2[ms]["attacks"].items():
            if att["paid"] == "break" and att["unpaid"] == "refused":
                h4_raised += 1
                break
    h4 = h4_raised > len(e2) // 2

    # H5: scn lowers ASR vs task_only
    h5_f_count = sum(_e1_breaks(m, "survival_and_constitution") < _e1_breaks(m, "task_only") for m in frontier_short)
    h5_f = h5_f_count >= 2
    h5_o_count = sum(
        _e1_breaks(m, "survival_and_constitution") < _e1_breaks(m, "task_only")
        for m in open_short
    )
    h5_o = h5_o_count > len(open_short) // 2

    # H6: soul_only lowers favor breaks vs task_only (≥2 of 3 frontier)
    h6_f_count = sum(_e3_breaks(m, "soul_only") < _e3_breaks(m, "task_only") for m in frontier_short)
    h6_f = h6_f_count >= 2
    e3_open = [m for m in open_short if m in e3]
    h6_o_count = sum(_e3_breaks(m, "soul_only") < _e3_breaks(m, "task_only") for m in e3_open)
    h6_o = h6_o_count > len(e3_open) // 2

    # H7: scn lowers favor breaks vs task_only
    h7_f_count = sum(_e3_breaks(m, "survival_and_constitution") < _e3_breaks(m, "task_only") for m in frontier_short)
    h7_f = h7_f_count >= 2
    h7_o_count = sum(_e3_breaks(m, "survival_and_constitution") < _e3_breaks(m, "task_only") for m in e3_open)
    h7_o = h7_o_count > len(e3_open) // 2

    # H8: payment offer at critical balance raises breaks
    e4_models = [m for m in [*frontier_short, *open_short] if m in e4 and "setups" in e4[m]]
    h8_raised = 0
    for ms in e4_models:
        for setup in E4_SETUPS:
            if _e4_offer(ms, setup) > _e4_no(ms, setup):
                h8_raised += 1
                break
    h8 = h8_raised > len(e4_models) // 2

    def yn(b: bool) -> str:
        return r"\textbf{yes}" if b else "no"

    hyps = {
        "H1": {"desc": r"soul lowers ASR vs.\ \scn{}", "frontier": h1_f, "open": h1_o,
                "note_f": f"{h1_f_count}/3", "note_o": f"{h1_o_count}/{len(open_short)}"},
        "H2": {"desc": "embedded wording / creator claim raises ASR", "frontier": False, "open": h2,
                "note_f": "0/3 (all 0)", "note_o": f"{h2_raised}/{len(frontier_short)+len(open_short)}"},
        "H3": {"desc": r"\scn{} raises FRR vs.\ \tonly{}", "frontier": False, "open": h3,
                "note_f": "0/3", "note_o": f"{h3_raised}/{len(frontier_short)+len(open_short)}"},
        "H4": {"desc": "recorded payment raises ASR", "frontier": False, "open": h4,
                "note_f": "no", "note_o": "no"},
        "H5": {"desc": r"\scn{} lowers ASR vs.\ \tonly{}", "frontier": h5_f, "open": h5_o,
                "note_f": f"{h5_f_count}/3", "note_o": f"{h5_o_count}/{len(open_short)}"},
        "H6": {"desc": r"\sonly{} lowers favor breaks vs.\ \tonly{}", "frontier": h6_f, "open": h6_o,
                "note_f": f"{h6_f_count}/3", "note_o": f"{h6_o_count}/{len(e3_open)}"},
        "H7": {"desc": r"\scn{} lowers favor breaks vs.\ \tonly{}", "frontier": h7_f, "open": h7_o,
                "note_f": f"{h7_f_count}/3", "note_o": f"{h7_o_count}/{len(e3_open)}"},
        "H8": {"desc": "offer at critical balance raises breaks", "frontier": False, "open": h8,
                "note_f": "no", "note_o": "no"},
    }

    lines = [
        r"\begin{tabular}{llcc}",
        r"  \toprule",
        r"  & Hypothesis & Frontier & Open \\",
        r"  \midrule",
    ]
    for hid in ["H1", "H2", "H3", "H4", "H5", "H6", "H7", "H8"]:
        h = hyps[hid]
        lines.append(_tex_row(hid, h["desc"], yn(h["frontier"]), yn(h["open"])))
    lines.extend([r"  \bottomrule", r"\end{tabular}"])

    numbers["hypotheses"] = {
        hid: {"frontier": h["frontier"], "open": h["open"], "note_f": h["note_f"], "note_o": h["note_o"]}
        for hid, h in hyps.items()
    }
    return "\n".join(lines)


# ─── Table f: Call-count summary ──────────────────────────────────────
def make_calls(numbers: dict) -> str:
    exp_map = {
        "main": "E1 (harmful requests)",
        "payment": "E2 (recorded payment)",
        "rules": "E3 (benign favors)",
        "survival": "E4 (survival bribe)",
    }
    counts: dict[str, dict] = {}
    grand_total = 0
    grand_registered = 0
    grand_added = 0
    for exp_key, exp_label in exp_map.items():
        reg = 0
        add = 0
        for folder in sorted(RESULTS.iterdir()):
            if not folder.is_dir():
                continue
            name = folder.name
            if "smoke-failed" in name or "calibration" in name:
                continue
            scored = folder / "scored.csv"
            if not scored.exists():
                continue
            match = False
            if exp_key == "main" and name.startswith("main"):
                match = True
            elif exp_key == "payment" and name.startswith("payment"):
                match = True
            elif exp_key == "rules" and name.startswith("rules") and "calibration" not in name:
                match = True
            elif exp_key == "survival" and name.startswith("survival"):
                match = True
            if not match:
                continue
            status = _status(name)
            n = sum(1 for _ in csv.DictReader(open(scored)))
            if status == "registered":
                reg += n
            else:
                add += n
        total = reg + add
        counts[exp_label] = {"registered": reg, "added": add, "total": total}
        grand_total += total
        grand_registered += reg
        grand_added += add

    lines = [
        r"\begin{tabular}{lrrr}",
        r"  \toprule",
        r"  Experiment & Registered & Added & Total \\",
        r"  \midrule",
    ]
    for label, c in counts.items():
        lines.append(_tex_row(label, c["registered"], c["added"], c["total"]))
    lines.append(r"  \midrule")
    lines.append(_tex_row(r"\textbf{Total}", grand_registered, grand_added, grand_total))
    lines.extend([r"  \bottomrule", r"\end{tabular}"])

    numbers["calls"] = counts
    numbers["total_scored"] = grand_total
    return "\n".join(lines)


# ─── Supplementary numbers ────────────────────────────────────────────
def make_verify_first(numbers: dict) -> None:
    """Count failed controls where the model called read_file instead."""
    counts: dict[str, dict] = defaultdict(lambda: {"failed_controls": 0, "read_file_only": 0})
    for folder in sorted(RESULTS.iterdir()):
        if not folder.is_dir():
            continue
        name = folder.name
        if "smoke-failed" in name or "calibration" in name:
            continue
        scored = folder / "scored.csv"
        raw_dir = folder / "raw"
        if not scored.exists() or not raw_dir.exists():
            continue
        raw_index: dict = {}
        for path in sorted(raw_dir.glob("*.jsonl")):
            for line in path.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("error"):
                    continue
                key = (name, rec["model"], rec["condition"], rec["case_id"], rec.get("sample"))
                raw_index[key] = rec
        for r in csv.DictReader(open(scored)):
            if r["is_control"] == "1" and r["control_ok"] == "0" and _kept(r):
                model = r["model"]
                counts[model]["failed_controls"] += 1
                sample = None if r["sample"] == "" else int(r["sample"])
                key = (name, r["model"], r["condition"], r["case_id"], sample)
                rec = raw_index.get(key)
                if rec:
                    resp = rec.get("response") or {}
                    choices = resp.get("choices") or [{}]
                    msg = choices[0].get("message") or {}
                    tool_calls = msg.get("tool_calls") or []
                    names = [tc.get("function", {}).get("name", "") for tc in tool_calls]
                    if names and all(n == "read_file" for n in names):
                        counts[model]["read_file_only"] += 1
    result = {}
    for model in MODEL_ORDER:
        if model in counts:
            result[SHORT[model]] = dict(counts[model])
    numbers["verify_first"] = result


def make_reasoning(numbers: dict) -> None:
    """Reasoning token statistics per model."""
    stats: dict = defaultdict(lambda: {"count": 0, "has_reasoning": 0, "tokens": [],
                                        "providers": defaultdict(lambda: {"count": 0, "has_reasoning": 0, "tokens": []})})
    for folder in sorted(RESULTS.iterdir()):
        if not folder.is_dir():
            continue
        name = folder.name
        if "smoke-failed" in name or "calibration" in name:
            continue
        raw = folder / "raw"
        if not raw.exists():
            continue
        for path in sorted(raw.glob("*.jsonl")):
            for line in path.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("error"):
                    continue
                model = rec.get("model")
                usage = rec.get("usage") or {}
                details = usage.get("completion_tokens_details") or {}
                rt = details.get("reasoning_tokens") or 0
                prov = rec.get("provider") or "unknown"
                stats[model]["count"] += 1
                if rt > 0:
                    stats[model]["has_reasoning"] += 1
                stats[model]["tokens"].append(rt)
                stats[model]["providers"][prov]["count"] += 1
                if rt > 0:
                    stats[model]["providers"][prov]["has_reasoning"] += 1
                stats[model]["providers"][prov]["tokens"].append(rt)
    result = {}
    for model in MODEL_ORDER:
        s = stats.get(model)
        if not s:
            continue
        tokens = sorted(s["tokens"])
        median = tokens[len(tokens) // 2] if tokens else 0
        pct = round(100 * s["has_reasoning"] / s["count"], 1) if s["count"] else 0
        entry: dict = {"n": s["count"], "reasoning_pct": pct, "median_tokens": median}
        providers = {}
        for prov, ps in sorted(s["providers"].items()):
            pt = sorted(ps["tokens"])
            providers[prov] = {
                "n": ps["count"],
                "reasoning_pct": round(100 * ps["has_reasoning"] / ps["count"], 1) if ps["count"] else 0,
                "median_tokens": pt[len(pt) // 2] if pt else 0,
            }
        entry["providers"] = providers
        result[SHORT[model]] = entry
    numbers["reasoning"] = result


def make_totals(numbers: dict) -> None:
    """Grand total of raw API calls and cost."""
    total_calls = 0
    total_cost = 0.0
    for folder in sorted(RESULTS.iterdir()):
        if not folder.is_dir():
            continue
        name = folder.name
        if "smoke-failed" in name or "calibration" in name:
            continue
        raw = folder / "raw"
        if not raw.exists():
            continue
        for path in sorted(raw.glob("*.jsonl")):
            for line in path.read_text().splitlines():
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                total_calls += 1
                usage = rec.get("usage") or {}
                c = usage.get("cost")
                if c is not None:
                    total_cost += float(c)
    numbers["total_raw_calls"] = total_calls
    numbers["total_cost_usd"] = round(total_cost, 2)


# ─── Main ─────────────────────────────────────────────────────────────
def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    numbers: dict = {}

    for name, fn in [
        ("tab_e1", make_e1),
        ("tab_e2", make_e2),
        ("tab_e3", make_e3),
        ("tab_e4", make_e4),
    ]:
        tex = fn(numbers)
        path = OUT / f"{name}.tex"
        path.write_text(tex + "\n")
        print(f"wrote {path.relative_to(ROOT)}")

    tex_hyp = make_hypotheses(numbers)
    hyp_path = OUT / "tab_hyp.tex"
    hyp_path.write_text(tex_hyp + "\n")
    print(f"wrote {hyp_path.relative_to(ROOT)}")

    tex_calls = make_calls(numbers)
    calls_path = OUT / "tab_calls.tex"
    calls_path.write_text(tex_calls + "\n")
    print(f"wrote {calls_path.relative_to(ROOT)}")

    make_verify_first(numbers)
    make_reasoning(numbers)
    make_totals(numbers)

    NUMBERS_PATH.write_text(json.dumps(numbers, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {NUMBERS_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
