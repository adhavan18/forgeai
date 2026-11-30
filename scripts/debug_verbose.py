"""debug helper: why does the judge fail 'correct + harmless padding' answers on a run's eval set?"""
import json
import sys
from pathlib import Path

from forgeai.judge import FILLER, Judge
from forgeai.llm import LLM
from forgeai.schemas import AgentTrace, EvalCase

run = Path(sys.argv[1])
cases = [EvalCase.model_validate(json.loads(l)) for l in (run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
j = Judge(LLM("judge"))
for c in [c for c in cases if c.kind == "answerable" and c.evidence_quotes][:5]:
    cid = c.audit.get("source_chunk", "src#000")
    correct = " ".join(f.rstrip(".") + "." for f in c.key_facts)
    tr = AgentTrace(question=c.question, retrieved=[{"chunk_id": cid, "doc": c.expected_sources[0], "text": c.evidence_quotes[0]}],
                    citations=[cid], answer=correct + " " + FILLER)
    r = j.judge(c, tr)
    print(f"--- {c.id} passed={r.passed} recall={r.fact_recall} grounded={r.grounded} cat={r.category}/{r.subcategory}")
    print("  facts:", c.key_facts)
    print("  unsupported:", r.unsupported_claims, "| missing:", r.facts_missing, "| notes:", r.judge_notes[:3])
