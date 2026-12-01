# eval

Evaluates how the models behave in each stage that calls one (profile, search agent,
security, ranking, cover letter) and on whole tasks. See [PLAN.md](PLAN.md).

```bash
python -m eval.eval_<stage> [--provider gemini|openai] [--only <case id prefix>]
python -m eval.report     # results/REPORT.md
python -m eval.summary    # eval_summary.json
```

Runs call the real models (a key is needed); job sites are faked and mail stays in dry-run.
