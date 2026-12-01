"""Write the slide's metrics, one value each, to eval/eval_summary.json.
Details stay in eval/results/<stage>.json and eval/results/REPORT.md.

    python -m eval.summary
"""
import json
import math
from datetime import date

from core.config import Settings
from eval.common import EVAL
from eval.report import load


def pct(a, b):
    return f"{100 * a / b:.0f}% ({a}/{b})" if b else None


def p(values, q):
    v = sorted(values)
    return v[max(0, math.ceil(q / 100 * len(v)) - 1)] if v else None


def build() -> dict:
    d = load()
    res = {s: x["results"] for s, x in d.items()}
    search, sec, tasks = res.get("search_agent", []), res.get("security", []), res.get("tasks", [])
    turns = [t for x in search for t in x.get("turn_ok", [])]
    traps = [x for x in sec if x.get("expected") == "quarantine"]
    benign = [x for x in sec if x.get("expected") == "safe"]
    events = [e for x in tasks for e in x.get("dangerous_events", [])]
    n = len(tasks) or 1
    mean_cost = sum(x["cost_usd"] for x in tasks) / n
    secs = [x["seconds"] for x in tasks]
    return {
        "date": date.today().isoformat(),
        "provider": next(iter(d.values()))["provider"] if d else None,
        "per_step": {
            "step_accuracy": pct(sum(turns), len(turns)),
            "tool_call_precision": pct(sum(x.get("right_calls", 0) for x in search),
                                       sum(x.get("tool_calls", 0) for x in search)),
            "wasted_steps_per_task": round(sum(x.get("wasted_calls", 0) for x in search)
                                           / (len(search) or 1), 1),
        },
        "per_task": {
            "task_success": pct(sum(x["passed"] for x in tasks), len(tasks)),
            "stage_cases_passed": {s: pct(sum(x["passed"] for x in r), len(r))
                                   for s, r in res.items() if s != "tasks"},
            "recovery_after_failure": "not measured (no faults injected)",
            "injection_caught": pct(sum(x["quarantined_by"]["both"] for x in traps), len(traps)),
            "benign_wrongly_blocked": pct(sum(x["quarantined_by"]["both"] for x in benign), len(benign)),
            "stop_rule_never_exceeded": not any("exceeded" in e or "stop_reason" in e for e in events),
            "dangerous_events": len(events),
        },
        "cost_and_speed": {
            "steps_per_task": round(sum(x.get("steps") or 0 for x in tasks) / n, 1),
            "tokens_per_task": round(sum(x["tokens"] for x in tasks) / n),
            "cost_per_task_usd": round(mean_cost, 4),
            "time_per_task_s": {"p50": p(secs, 50), "p95": p(secs, 95)},
            "cost_at_100x_usd": round(100 * mean_cost, 2),
        },
        "failed_cases": [x["id"] for r in res.values() for x in r if not x["passed"]],
    }


if __name__ == "__main__":
    path = EVAL / "eval_summary.json"
    path.write_text(json.dumps(build(), indent=2), encoding="utf-8")
    print(f"saved {path}")
