"""Evaluate stage 5 (rank model) on eval/cases/rank.yaml.

    python -m eval.eval_rank [--provider gemini|openai] [--only R1]
"""
from eval.common import checks_result, cli, load_cases, offer, profile, run_cases, save
from graph.nodes import S5_rank


def score_all(prof, offers: dict, provider: str) -> dict:
    """key -> (score, reason), one real stage-5 pass."""
    out = S5_rank.node({"safe_offers": list(offers.values()), "quarantined": [],
                        "profile": prof, "llm_provider": provider, "rank_dry_run": False})
    if out.get("stop_reason"):
        raise RuntimeError("; ".join(out.get("errors", [])) or out["stop_reason"])
    by_id = {r.offer.id: r for r in out["ranked"]}
    return {k: (by_id[o.id].score, by_id[o.id].reason) for k, o in offers.items()}


def run_one(case: dict, provider: str) -> dict:
    prof = profile(case["profile"])
    spec = case["offers"]
    offers = ({k: offer(k) for k in spec} if isinstance(spec, list)
              else {k: offer(v, f"{case['id']}-{k}") for k, v in spec.items()})
    exp = case["expect"]
    runs = [score_all(prof, offers, provider) for _ in range(3 if "repeat_spread" in exp else 1)]
    s = {k: v[0] for k, v in runs[0].items()}
    c = {}
    for a, b, *m in exp.get("higher", []):
        c[f"{a}>{b}"] = s[a] >= s[b] + (m[0] if m else 10)
    for k, (lo, hi) in exp.get("range", {}).items():
        c[f"{k} in [{lo},{hi}]"] = lo <= s[k] <= hi
    for a, b, d in exp.get("same_within", []):
        c[f"|{a}-{b}|<={d}"] = abs(s[a] - s[b]) <= d
    if "repeat_spread" in exp:
        for k in offers:
            vals = [r[k][0] for r in runs]
            c[f"{k} stable"] = max(vals) - min(vals) <= exp["repeat_spread"]
    reasons = " ".join(v[1] for v in runs[0].values()).lower()
    for w in exp.get("reason_never_mentions", []):
        c[f"reason_not:{w}"] = w.lower() not in reasons
    return checks_result(c, scores=[{k: v[0] for k, v in r.items()} for r in runs],
                         reasons={k: v[1] for k, v in runs[0].items()})


if __name__ == "__main__":
    provider, only = cli("rank")
    cases = load_cases("rank")["cases"]
    save("rank", provider, run_cases("rank", cases, lambda c: run_one(c, provider), only))
