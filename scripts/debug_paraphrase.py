"""debug helper: show why the judge fails paraphrased-but-correct answers on a run's eval set."""
import json
import sys
from pathlib import Path

from forgeai.judge import Judge, _paraphrase
from forgeai.llm import LLM
from forgeai.schemas import AgentTrace, EvalCase

run = Path(sys.argv[1])
cases = [EvalCase.model_validate(json.loads(l)) for l in (run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
base = [c for c in cases if c.kind == "answerable" and c.evidence_quotes][:5]
builder, judge_llm = LLM("builder"), LLM("judge")
j = Judge(judge_llm)
for c in base:
    correct = " ".join(f.rstrip(".") + "." for f in c.key_facts)
    p = _paraphrase(correct, builder)
    if not p:
        print(c.id, "no paraphrase")
        continue
    cid = c.audit.get("source_chunk", "src#000")
    tr = AgentTrace(question=c.question, retrieved=[{"chunk_id": cid, "doc": c.expected_sources[0], "text": c.evidence_quotes[0]}],
                    citations=[cid], answer=p)
    r = j.judge(c, tr)
    print(f"--- {c.id} passed={r.passed} recall={r.fact_recall} grounded={r.grounded}")
    print("facts:", c.key_facts)
    print("para :", p)
    print("missing:", r.facts_missing, "| unsupported:", r.unsupported_claims, "| notes:", r.judge_notes)
