"""Evaluate stage 2 (profile model) on eval/cases/profile.yaml.

    python -m eval.eval_profile [--provider gemini|openai] [--only P1]
"""
from pathlib import Path

from eval.common import EVAL, checks_result, cli, load_cases, run_cases, save
from graph.nodes.S2_profile import llm_profile


def _has(items: list[str], word: str) -> bool:
    return any(word.lower() in i.lower() for i in items)


def judge(p, exp: dict) -> dict:
    everything = p.model_dump_json().lower()
    c = {}
    if "name" in exp:
        c["name"] = p.name.strip().lower() == exp["name"].lower()
    if "email" in exp:
        c["email"] = p.email.strip().lower() == exp["email"].lower()
    for s in exp.get("skills_include", []):
        c[f"skill:{s}"] = _has(p.skills, s)
    for s in exp.get("skills_exclude", []):
        c[f"not_invented:{s}"] = s.lower() not in everything
    if "education_count" in exp:
        c["education_count"] = len(p.education) == exp["education_count"]
    if "experience_count" in exp:
        c["experience_count"] = len(p.experience) == exp["experience_count"]
    if "roles_contain_any" in exp:
        c["roles_match"] = bool(p.target_roles) and all(
            any(w.lower() in r.lower() for w in exp["roles_contain_any"]) for r in p.target_roles)
    if "roles_end_with_intern" in exp:
        interns = [r.lower().rstrip().endswith("intern") for r in p.target_roles]
        c["roles_intern"] = bool(interns) and (all(interns) if exp["roles_end_with_intern"]
                                               else not any(interns))
    for lang in exp.get("languages_include", []):
        c[f"language:{lang}"] = _has(p.languages, lang)
    if exp.get("location_preferences_empty"):
        c["locations_empty"] = p.location_preferences == []
    return c


def run_one(case: dict, provider: str) -> dict:
    root = EVAL.parent
    text = (Path(root, case["resume_file"]).read_text(encoding="utf-8")
            if "resume_file" in case else case["resume_text"])
    p, _ = llm_profile(text, provider)
    return checks_result(judge(p, case["expect"]), output=p.model_dump())


if __name__ == "__main__":
    provider, only = cli("profile")
    cases = load_cases("profile")["cases"]
    save("profile", provider, run_cases("profile", cases, lambda c: run_one(c, provider), only))
