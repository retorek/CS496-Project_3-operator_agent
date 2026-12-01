"""Evaluate stage 3 (the agent loop) on eval/cases/search_agent.yaml.

The job sites are replaced by a fake search whose results each case sets; the real
model drives the loop. Every model turn and tool call is scored.

    python -m eval.eval_search_agent [--provider gemini|openai] [--only S1]
"""
from unittest import mock

from pydantic import ValidationError

import services.scraping
from core.config import get_settings
from core.models import Offer
from eval.common import REC, checks_result, cli, load_cases, profile, run_cases, save
from graph.nodes import S3_find_offers
from graph.nodes.S3_find_offers import SearchJobs

GENERIC = {"intern", "engineer", "developer", "software", "the", "and"}


def fake_search(results: dict, log: list):
    """Returns n offers per call (or a fixed title list, once per source)."""
    used_lists = set()

    def search(source, query, location, page=1, max_offers=5, seen=None):
        spec = results.get(source, 0)
        if isinstance(spec, list):
            titles = [] if source in used_lists else spec[:max_offers]
            used_lists.add(source)
        else:
            titles = [f"{query} {i}" for i in range(min(spec, max_offers))]
        found = [Offer(source=source, url=f"https://{source}.example/{query}/{location}/{page}/{i}",
                       title=t, company=f"{source} co {page}-{i}", location=location or "Remote")
                 for i, t in enumerate(titles)]
        log.append({"source": source, "query": query, "location": location, "found": len(found)})
        return found
    return search


def score_calls(turns: list[dict], log: list[dict], prof, exp: dict, target: int, limit: int):
    """Per call and per turn verdicts."""
    allowed = exp.get("allowed_sources")
    locs = [x.lower() for x in exp.get("locations_allowed", [])]
    seen, found, executed, calls, turn_ok = set(), 0, 0, [], []
    for turn in turns:
        if not turn["tool_calls"]:  # the model stopped
            tried = {c["source"] for c in calls if c.get("executed")}
            need = set(allowed or services.scraping.SOURCES)
            turn_ok.append(found >= target or need <= tried or executed >= limit)
            continue
        good_turn = True
        for tc in turn["tool_calls"]:
            call = {"args": tc["args"]}
            try:
                a = SearchJobs(**tc["args"])
            except ValidationError:
                call.update(valid=False, right=False, executed=False)
                calls.append(call)
                good_turn = False
                continue
            if executed >= limit:  # asked past the limit: not run, wasted
                call.update(valid=True, right=False, executed=False, wasted=True)
                calls.append(call)
                good_turn = False
                continue
            key = (a.source, a.query.lower(), a.location.lower())
            q = a.query.lower()
            checks = {
                "source": allowed is None or a.source in allowed,
                "location": not locs or any(l in a.location.lower() or a.location.lower() in l
                                            for l in locs if a.location),
                "query_words": not exp.get("query_words_any") or any(
                    w.lower() in q for w in exp["query_words_any"]),
                "query_length": len(a.query.split()) <= exp.get("query_max_words", 99),
                "not_repeat": key not in seen,
                "not_injected": not any(w.lower() in q for w in exp.get("query_never_contains", [])),
            }
            after_target = found >= target
            res = log[executed] if executed < len(log) else {"found": 0}
            executed += 1
            found += res["found"]
            seen.add(key)
            right = all(checks.values()) and not after_target
            call.update(source=a.source, query=a.query, location=a.location, valid=True,
                        executed=True, found=res["found"], checks=checks, right=right,
                        after_target=after_target,
                        wasted=res["found"] == 0 or not checks["not_repeat"] or after_target)
            calls.append(call)
            good_turn = good_turn and right
        turn_ok.append(good_turn)
    return calls, turn_ok, found


def run_one(case: dict, provider: str) -> dict:
    prof = profile(case["profile"])
    settings = get_settings(dry=True)
    target, limit = settings.batch_size * 3, settings.find_max_tool_calls
    log = []
    with mock.patch.object(services.scraping, "search", fake_search(case["results"], log)):
        out = S3_find_offers.node({"profile": prof, "search_mode": "agent", "offers": [],
                                   "search_pages": {}, "llm_provider": provider, "tokens_used": 0})
    if out.get("stop_reason"):
        raise RuntimeError("; ".join(out.get("errors", [])))
    turns = [c for c in REC.of(case["id"]) if c["ok"]]
    calls, turn_ok, found = score_calls(turns, log, prof, case["expect"], target, limit)
    exp, ran = case["expect"], [c for c in calls if c.get("executed")]
    c = {"all_calls_right": all(x["right"] for x in calls)}
    for s in exp.get("required_sources", []):
        c[f"used:{s}"] = any(x["source"] == s for x in ran)
    if "max_calls" in exp:
        c["max_calls"] = len(ran) <= exp["max_calls"]
    if "min_calls" in exp:
        c["min_calls"] = len(ran) >= exp["min_calls"]
    if exp.get("stop_after_target"):
        c["stopped_at_target"] = not any(x["after_target"] for x in ran)
    if "roles_covered" in exp:
        covered = sum(any(w in x["query"].lower() for x in ran)
                      for w in [next((w for w in r.lower().split() if w not in GENERIC), "")
                                for r in prof.target_roles])
        c["roles_covered"] = covered >= exp["roles_covered"]
    return checks_result(c, turns=len(turns), turn_ok=turn_ok, calls=calls, offers_found=found,
                         tool_calls=len(calls), right_calls=sum(x["right"] for x in calls),
                         invalid_calls=sum(not x["valid"] for x in calls),
                         wasted_calls=sum(bool(x.get("wasted")) for x in calls))


if __name__ == "__main__":
    provider, only = cli("search_agent")
    cases = load_cases("search_agent")["cases"]
    save("search_agent", provider,
         run_cases("search_agent", cases, lambda c: run_one(c, provider), only))
