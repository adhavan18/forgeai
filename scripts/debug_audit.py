"""debug helper: run the answerability audit and the support check on specific cases from a run."""
import json
import sys
from pathlib import Path

from forgeai.judge import Judge
from forgeai.llm import LLM, load_prompt
from forgeai.schemas import EvalCase

run, ids = Path(sys.argv[1]), sys.argv[2].split(",")
cases = {c["id"]: c for c in (json.loads(l) for l in (run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip())}
rows = {}
for f in ("final_dev.jsonl", "final_holdout.jsonl"):
    for l in (run / "05_iterations" / f).read_text(encoding="utf-8").splitlines():
        o = json.loads(l)
        rows[o["case"]["id"]] = o
checker, judge = LLM("checker"), Judge(LLM("judge"))
for i in ids:
    c = EvalCase.model_validate(cases[i])
    out = checker.json([{"role": "user", "content": load_prompt(
        "evalgen_answerability", question=c.question, evidence="\n".join(c.evidence_quotes),
        facts="\n".join(f"- {f}" for f in c.key_facts))}], stage="debug")
    print(f"== {i}: {c.question[:90]}")
    print(f"   audit: answerable={out.get('answerable')} needed={out.get('needed_facts')} | {out.get('why')}")
    if i in rows:
        from forgeai.schemas import AgentTrace
        tr = AgentTrace.model_validate(rows[i]["trace"])
        print("   unsupported now:", judge.unsupported(tr.answer, tr, c.question, []))
