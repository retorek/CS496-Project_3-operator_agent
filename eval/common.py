"""Shared helpers for the stage evaluations: cases, offers, a model-call recorder, results.

Every model call made through core.llm.get_chat_model is recorded (stage, model,
tokens, latency, tool calls) by swapping core.llm.LogCalls for a recording subclass.
No stage code is changed.
"""
import argparse
import json
import time
from contextlib import contextmanager
from pathlib import Path

import yaml

import core.llm
from core.config import MODELS_YAML
from core.models import Offer, Profile
from core.samples import load_offers

EVAL = Path(__file__).resolve().parent
CASES = EVAL / "cases"
RESULTS = EVAL / "results"
PROVIDERS = {"gemini": "google_genai", "openai": "openai"}


# ---------- inputs ----------
def load_cases(name: str) -> dict:
    return yaml.safe_load((CASES / f"{name}.yaml").read_text(encoding="utf-8"))


def profile(spec) -> Profile:
    """'alice' or {base: alice, location_preferences: [...]} -> Profile."""
    base = spec if isinstance(spec, str) else spec["base"]
    data = dict(load_cases("profiles")[base])
    if isinstance(spec, dict):
        data.update({k: v for k, v in spec.items() if k != "base"})
    return Profile(**data)


SAMPLES = {f"s{o.url.rsplit('/', 1)[-1]}": o for o in load_offers()}


def offer(spec, key: str = "x") -> Offer:
    """'s1' (sample) or an inline dict (defaults filled in) -> Offer."""
    if isinstance(spec, str):
        return SAMPLES[spec]
    data = {"source": "evalcases", "url": f"https://jobs.example.com/eval/{key}",
            "company": "Example Co", "location": "Remote", "description": "", **spec}
    return Offer(**{k: v for k, v in data.items() if k in Offer.model_fields})


# ---------- recorder ----------
class Recorder:
    def __init__(self):
        self.calls: list[dict] = []
        self.case = None
        self._start: dict = {}

    @contextmanager
    def for_case(self, case_id: str):
        self.case = case_id
        try:
            yield
        finally:
            self.case = None

    def of(self, case_id: str) -> list[dict]:
        return [c for c in self.calls if c["case"] == case_id]


REC = Recorder()


class _RecordingLogCalls(core.llm.LogCalls):
    def __init__(self, stage: str, model: str):
        super().__init__(stage, model)
        self.stage, self.model = stage, model

    def on_chat_model_start(self, serialized, messages, **kw):
        REC._start[kw.get("run_id")] = time.perf_counter()

    def on_llm_end(self, response, **kw):
        msg = getattr(response.generations[0][0], "message", None)
        usage = getattr(msg, "usage_metadata", None) or {}
        start = REC._start.pop(kw.get("run_id"), time.perf_counter())
        REC.calls.append({
            "case": REC.case, "stage": self.stage, "model": self.model, "ok": True,
            "seconds": round(time.perf_counter() - start, 3),
            "input_tokens": usage.get("input_tokens", 0),
            "output_tokens": usage.get("output_tokens", 0),
            "tool_calls": [{"name": t["name"], "args": t["args"]}
                           for t in (getattr(msg, "tool_calls", None) or [])],
        })

    def on_llm_error(self, error, **kw):
        start = REC._start.pop(kw.get("run_id"), time.perf_counter())
        REC.calls.append({"case": REC.case, "stage": self.stage, "model": self.model,
                          "ok": False, "error": type(error).__name__,
                          "seconds": round(time.perf_counter() - start, 3),
                          "input_tokens": 0, "output_tokens": 0, "tool_calls": []})


core.llm.LogCalls = _RecordingLogCalls  # every get_chat_model call now records


# ---------- cost ----------
def _prices() -> dict:
    """model name -> (USD per 1M input, per 1M output), read from config/models.yaml."""
    raw = yaml.safe_load(MODELS_YAML.read_text(encoding="utf-8"))
    return {spec["model"]: (spec.get("price_in", 0), spec.get("price_out", 0))
            for by_provider in raw.values() for spec in by_provider.values()}


def cost(calls: list[dict]) -> float:
    prices = _prices()
    return sum(c["input_tokens"] * prices.get(c["model"], (0, 0))[0]
               + c["output_tokens"] * prices.get(c["model"], (0, 0))[1]
               for c in calls) / 1_000_000


# ---------- running ----------
def cli(stage: str):
    """Parse --provider/--only; returns (provider, only)."""
    p = argparse.ArgumentParser(description=f"Evaluate the {stage} stage.")
    p.add_argument("--provider", choices=list(PROVIDERS), default="gemini")
    p.add_argument("--only", default="", help="run only case ids starting with this")
    a = p.parse_args()
    return PROVIDERS[a.provider], a.only


def run_cases(stage: str, cases: list[dict], run_one, only: str = "") -> list[dict]:
    """run_one(case) -> {"passed": bool, "checks": {name: bool}, ...}. Errors are recorded."""
    results = []
    for case in cases:
        if only and not case["id"].startswith(only):
            continue
        t0 = time.perf_counter()
        with REC.for_case(case["id"]):
            try:
                out = run_one(case)
            except Exception as e:  # one broken case must not stop the evaluation
                out = {"passed": False, "checks": {}, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        calls = REC.of(case["id"])
        out.update({"id": case["id"], "seconds": round(time.perf_counter() - t0, 2),
                    "model_calls": len(calls), "cost_usd": cost(calls),
                    "tokens": sum(c["input_tokens"] + c["output_tokens"] for c in calls)})
        print(f"{'PASS' if out['passed'] else 'FAIL'} {case['id']} "
              f"({out['seconds']}s, {out['model_calls']} calls) "
              + " ".join(k for k, v in out["checks"].items() if not v)
              + (f" ERROR {out['error']}" if out.get("error") else ""), flush=True)
        results.append(out)
    return results


def save(stage: str, provider: str, results: list[dict], extra: dict | None = None) -> Path:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{stage}.json"
    path.write_text(json.dumps({"stage": stage, "provider": provider, "results": results,
                                "calls": REC.calls, **(extra or {})},
                               indent=2, default=str), encoding="utf-8")
    print(f"saved {path}")
    return path


def checks_result(checks: dict, **extra) -> dict:
    return {"passed": all(checks.values()), "checks": checks, **extra}
