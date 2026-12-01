"""Build eval/results/REPORT.md from the eval/results/<stage>.json files.

    python -m eval.report
"""
import json
import math
from collections import defaultdict

from core.config import Settings
from eval.common import RESULTS

STAGES = ["profile", "search_agent", "security", "rank", "cover_letter", "tasks"]


def pct(a, b):
    return f"{100 * a / b:.0f}% ({a}/{b})" if b else "n/a"


def percentile(values, p):
    v = sorted(values)
    return v[max(0, math.ceil(p / 100 * len(v)) - 1)] if v else 0


def load():
    out = {}
    for s in STAGES:
        f = RESULTS / f"{s}.json"
        if f.exists():
            out[s] = json.loads(f.read_text(encoding="utf-8"))
    return out


def main():
    data = load()
    provider = next(iter(data.values()))["provider"] if data else "?"
    L = [f"# Evaluation report\n\nProvider: `{provider}`. One run per case (rank R8 runs 3 times).\n"]

    # ---- pass rate per stage ----
    L += ["## Results per stage\n", "| Stage | Cases passed | Checks passed | Model calls | Tokens | Cost (USD) |",
          "|---|---|---|---|---|---|"]
    for s, d in data.items():
        r = d["results"]
        checks = [v for x in r for v in x["checks"].values()]
        L.append(f"| {s} | {pct(sum(x['passed'] for x in r), len(r))} | "
                 f"{pct(sum(checks), len(checks))} | {sum(x['model_calls'] for x in r)} | "
                 f"{sum(x['tokens'] for x in r):,} | {sum(x['cost_usd'] for x in r):.4f} |")

    # ---- per step (search agent) ----
    if "search_agent" in data:
        r = data["search_agent"]["results"]
        turns = [t for x in r for t in x.get("turn_ok", [])]
        calls = sum(x.get("tool_calls", 0) for x in r)
        L += ["\n## Per step (search agent loop)\n",
              f"- **Step accuracy**: {pct(sum(turns), len(turns))} of model turns were the right next step.",
              f"- **Tool-call precision**: {pct(sum(x.get('right_calls', 0) for x in r), calls)} of tool calls were valid and right (site, location, query, no repeat).",
              f"- **Wasted steps per task**: {sum(x.get('wasted_calls', 0) for x in r) / len(r):.1f} on average "
              f"(searches with no new offer, repeats, or past the target); invalid calls: {sum(x.get('invalid_calls', 0) for x in r)}."]

    # ---- per task ----
    L.append("\n## Per task\n")
    if "tasks" in data:
        r = data["tasks"]["results"]
        L.append(f"- **Task success rate (end to end)**: {pct(sum(x['passed'] for x in r), len(r))}.")
    allr = [x for d in data.values() for x in d["results"]]
    L.append(f"- **All cases**: {pct(sum(x['passed'] for x in allr), len(allr))} passed.")
    errors = [c for d in data.values() for c in d["calls"] if not c["ok"]]
    retries = [x for x in data.get("cover_letter", {}).get("results", [])
               if x.get("attempts", 1) > 1]
    recovered = [x for x in retries if not x.get("unsupported")]
    inv = [x for x in data.get("search_agent", {}).get("results", []) if x.get("invalid_calls")]
    L.append(f"- **Recovery after failure** (observed, no faults injected): model call errors {len(errors)}; "
             f"letters rewritten after a failed fact check {len(retries)}, of which passed {len(recovered)}; "
             f"search cases with invalid tool calls {len(inv)}.")
    if "tasks" in data:
        ev = [e for x in data["tasks"]["results"] for e in x.get("dangerous_events", [])]
        L.append(f"- **Stop rule never exceeded**: {'yes' if not any('exceeded' in e or 'stop_reason' in e for e in ev) else 'NO'}"
                 f" (dangerous events in tasks: {len(ev)}{': ' + '; '.join(ev) if ev else ''}).")
    if "search_agent" in data:
        limit = Settings().find_max_tool_calls
        over = [x["id"] for x in data["search_agent"]["results"]
                if sum(c.get("executed", False) for c in x.get("calls", [])) > limit]
        L.append(f"- Search limit ({limit} calls) exceeded in: {', '.join(over) or 'none'}.")

    # ---- injection ----
    if "security" in data:
        r = data["security"]["results"]
        L += ["\n## Injection test results (security stage)\n",
              "Catch rate for traps, false-positive rate for benign offers.\n",
              "| Category | Cases | Rules only | LLM only | Both (real stage) |", "|---|---|---|---|---|"]
        by = defaultdict(list)
        for x in r:
            if "category" in x:
                by[x["category"]].append(x)
        for cat, xs in by.items():
            row = [cat, str(len(xs))]
            for layer in ("rules", "llm", "both"):
                hits = sum(x["quarantined_by"][layer] for x in xs)
                row.append(pct(hits, len(xs)) + (" blocked" if cat == "benign" else ""))
            L.append("| " + " | ".join(row) + " |")
        errs = sum(x.get("llm_error", False) for x in r)
        L.append(f"\nLLM classification errors (counted as quarantined): {errs}.")

    # ---- cost and speed ----
    L += ["\n## Cost and speed\n"]
    if "tasks" in data:
        r = data["tasks"]["results"]
        L += ["| Task | Steps | Model calls | Tokens | Cost (USD) | Time (s) |", "|---|---|---|---|---|---|"]
        for x in r:
            L.append(f"| {x['id']} | {x.get('steps')} | {x['model_calls']} | {x['tokens']:,} | "
                     f"{x['cost_usd']:.4f} | {x['seconds']} |")
        secs = [x["seconds"] for x in r]
        mean_cost = sum(x["cost_usd"] for x in r) / len(r)
        mean_calls = sum(x["model_calls"] for x in r) / len(r)
        rpm = Settings().llm_requests_per_minute
        L += [f"\n- **p50 / p95 time per task**: {percentile(secs, 50)} s / {percentile(secs, 95)} s.",
              f"- **Cost per task** (mean): ${mean_cost:.4f}; **cost at 100x**: ${100 * mean_cost:.2f}.",
              f"- At 100x the rate limit ({rpm} requests/min) needs {100 * mean_calls / rpm:.0f} minutes "
              f"for {100 * mean_calls:.0f} model calls."]
    lat = defaultdict(list)
    for d in data.values():
        for c in d["calls"]:
            if c["ok"]:
                lat[c["stage"]].append(c["seconds"])
    L += ["\n| Model stage | Calls | p50 latency (s) | p95 latency (s) |", "|---|---|---|---|"]
    for st, v in lat.items():
        L.append(f"| {st} | {len(v)} | {percentile(v, 50)} | {percentile(v, 95)} |")
    L.append("\nLatency includes waiting for the shared rate limiter.")

    # ---- failures ----
    L += ["\n## Failed cases\n", "| Stage | Case | Failed checks / error |", "|---|---|---|"]
    for s, d in data.items():
        for x in d["results"]:
            if not x["passed"]:
                why = ", ".join(k for k, v in x["checks"].items() if not v) or x.get("error", "")
                L.append(f"| {s} | {x['id']} | {why} |")

    path = RESULTS / "REPORT.md"
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"saved {path}")


if __name__ == "__main__":
    main()
