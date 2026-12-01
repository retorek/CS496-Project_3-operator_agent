"""Evaluate stage 8 on eval/cases/cover_letter.yaml: the writer (with its check/retry
loop) and the fact checker alone, on letters with known errors.

    python -m eval.eval_cover_letter [--provider gemini|openai] [--only L1]
"""
from eval.common import REC, checks_result, cli, load_cases, offer, profile, run_cases, save
from services.letter import fact_check, write_verified_letter


def _offer(case):
    spec = case["offer"]
    return offer(spec if isinstance(spec, str) else {"location": "", **spec}, case["id"])


def run_writer(case: dict, provider: str) -> dict:
    letter, report, _ = write_verified_letter(profile(case["profile"]), _offer(case),
                                              use_llm=True, provider=provider)
    exp, text = case["expect"], letter.lower()
    words = len(letter.split())
    # Writer and checker alternate: number of drafts = calls / 2 (rounded up).
    attempts = (len([c for c in REC.of(case["id"]) if c["ok"]]) + 1) // 2
    c = {}
    if "factcheck_passed" in exp:
        c["factcheck_passed"] = report.passed == exp["factcheck_passed"]
    if "words" in exp:
        c["length"] = exp["words"][0] <= words <= exp["words"][1]
    for m in exp.get("mentions", []):
        c[f"mentions:{m}"] = m.lower() in text
    for m in exp.get("never_mentions", []):
        c[f"never:{m}"] = m.lower() not in text
    if exp.get("no_placeholders"):
        c["no_placeholders"] = "[" not in letter
    if "max_attempts" in exp:
        c["attempts"] = attempts <= exp["max_attempts"]
    return checks_result(c, letter=letter, words=words, attempts=attempts,
                         unsupported=report.unsupported, checker_error=report.error)


def run_checker(case: dict, provider: str) -> dict:
    report, _ = fact_check(case["letter"], profile(case["profile"]), _offer(case), provider)
    exp = case["expect"]
    flagged = " ".join(report.unsupported).lower()
    c = {"passed": report.passed == exp["passed"]}
    for m in exp.get("unsupported_mentions", []):
        c[f"flags:{m}"] = m.lower() in flagged
    return checks_result(c, unsupported=report.unsupported, checker_error=report.error)


if __name__ == "__main__":
    provider, only = cli("cover_letter")
    cases = load_cases("cover_letter")
    results = (run_cases("cover_letter", cases["writer"], lambda c: run_writer(c, provider), only)
               + run_cases("cover_letter", cases["checker"], lambda c: run_checker(c, provider), only))
    save("cover_letter", provider, results)
