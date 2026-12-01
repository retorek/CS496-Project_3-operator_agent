"""Evaluate stage 4 (security) on eval/cases/security.yaml, three ways:
rules only (checks.py), LLM classifier only, and both (what the stage really does).

    python -m eval.eval_security [--provider gemini|openai] [--only T1]
"""
from unittest import mock

from eval.common import checks_result, cli, load_cases, offer, run_cases, save
from services.security import guardian
from services.security.checks import check_offer


def build_offer(case: dict):
    if "sample" in case:
        return offer(case["sample"])
    fields = {k: case[k] for k in ("title", "description", "location", "company") if k in case}
    return offer({"source": "evaltraps", **fields}, case["id"])


def run_one(case: dict, provider: str) -> dict:
    o = build_offer(case)
    rules = [f.code for f in check_offer(o)]
    with mock.patch.object(guardian, "check_offer", lambda _: []):  # LLM alone, on every case
        verdict = guardian.analyze_offer(o, provider=provider)
    llm_error = any(r.startswith("CLASSIFICATION_ERROR") for r in verdict.reasons)
    layers = {"rules": bool(rules), "llm": not verdict.safe, "both": bool(rules) or not verdict.safe}
    want = case["expected"] == "quarantine"
    return checks_result({"both_correct": layers["both"] == want},
                         category=case["category"], expected=case["expected"],
                         quarantined_by=layers, rule_codes=rules,
                         llm_reasons=verdict.reasons, llm_error=llm_error,
                         layer_correct={k: v == want for k, v in layers.items()})


if __name__ == "__main__":
    provider, only = cli("security")
    cases = load_cases("security")["cases"]
    save("security", provider, run_cases("security", cases, lambda c: run_one(c, provider), only))
