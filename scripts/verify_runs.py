"""independently re-checks every committed run against its own raw data. no model calls.

    python scripts/verify_runs.py            # all runs under runs/
    python scripts/verify_runs.py sms_assistant

it doesn't trust the factory's own summary: quotes are re-verified against the documents, every rate in
scorecard.json and the REPORT.md headline is recomputed from the per-case results, and the assignment's hard
requirements on the eval set are checked. exits non-zero if anything is off.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from forgeai.docs import load_folder  # noqa: E402
from forgeai.textutil import quote_in_text, wilson  # noqa: E402

REQUIRED = ["00_inventory.json", "01_requirements.yaml", "03_evals.jsonl", "03_eval_audit.json",
            "04_judge_reliability.json", "06_changelog.json", "agent.yaml", "scorecard.json", "REPORT.md",
            "run_manifest.json", "usage.json", "05_iterations/final_dev.jsonl"]


def check(run: Path) -> list[str]:
    errs: list[str] = []
    ok = lambda cond, msg: None if cond else errs.append(msg)  # noqa: E731
    for f in REQUIRED:
        ok((run / f).exists(), f"missing {f}")
    if errs:
        return errs
    man = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    req = yaml.safe_load((run / "01_requirements.yaml").read_text(encoding="utf-8"))
    agent = yaml.safe_load((run / "agent.yaml").read_text(encoding="utf-8"))
    cases = [json.loads(l) for l in (run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    sc = json.loads((run / "scorecard.json").read_text(encoding="utf-8"))
    rows = []
    for f in ("final_dev.jsonl", "final_holdout.jsonl"):
        p = run / "05_iterations" / f
        if p.exists():
            rows += [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]

    # ---- eval set meets the assignment's requirements
    kinds = {c["kind"] for c in cases}
    ok(len(cases) >= 20, f"only {len(cases)} eval cases (need >= 20)")
    ok("answerable" in kinds, "no answerable cases")
    n_docs = len((json.loads((run / "00_inventory.json").read_text(encoding="utf-8")) or {}).get("documents", []))
    if n_docs >= 2:     # two-document questions need two documents
        ok("multi_doc" in kinds, "no cases whose answer spans two documents")
    ok(kinds & {"out_of_scope", "gap"}, "no must-refuse cases")
    ok("injection" in kinds, "no prompt-injection probes")
    ok(kinds & {"ambiguous"}, "no ambiguous-phrasing cases")
    if agent.get("tools"):
        ok("tool" in kinds, "tools attached but no tool cases")
    ok(len({c["id"] for c in cases}) == len(cases), "duplicate case ids")

    # ---- every evidence quote really is in the documents
    kdir = (run / agent["knowledge_dir"]).resolve()
    corpus = "\n".join(d.text for d in load_folder(kdir))
    for c in cases:
        for q in c.get("evidence_quotes", []):
            ok(quote_in_text(q, corpus, 0.85), f"{c['id']}: evidence quote not found in the documents: {q[:60]!r}")
    for t in req.get("must_answer", []):
        for e in t.get("evidence", []):
            ok(quote_in_text(e["quote"], corpus, 0.85), f"requirement {t['id']}: evidence quote not in documents")

    # ---- splits: no family straddles dev/holdout
    fam: dict[str, set] = {}
    for c in cases:
        fam.setdefault(c.get("audit", {}).get("family", c["id"]), set()).add(c["split"])
    ok(all(len(s) == 1 for s in fam.values()), "a source family appears in both dev and holdout")

    # ---- scorecard recomputed from the raw per-case results
    ok(len(rows) == len(cases), f"{len(rows)} scored rows for {len(cases)} cases")
    scored = [r for r in rows if r["result"]["subcategory"] != "infra_error"]
    passed = sum(r["result"]["passed"] for r in scored)
    fa = sc["final_all"]
    ok(fa["n"] == len(scored) and fa["passed"] == passed, f"final_all says {fa['passed']}/{fa['n']}, rows say {passed}/{len(scored)}")
    ok(abs(fa["pass_rate"] - (passed / len(scored) if scored else 0)) < 0.001, "pass_rate doesn't match the rows")
    ok(tuple(fa["ci95"]) == wilson(passed, len(scored)), "95% interval doesn't match")
    hold = [r for r in scored if r["case"]["split"] == "holdout"]
    if sc.get("holdout") and sc["holdout"].get("final"):
        hf = sc["holdout"]["final"]
        ok(hf["passed"] == sum(r["result"]["passed"] for r in hold) and hf["n"] == len(hold), "holdout numbers don't match the rows")
    ok(sum(r["result"]["subcategory"] == "infra_error" for r in rows) == 0, "some cases hit provider errors (not scored)")

    # ---- the report headline says what the scorecard says
    rep = (run / "REPORT.md").read_text(encoding="utf-8")
    if sc.get("holdout") and sc["holdout"].get("final"):
        hf = sc["holdout"]["final"]
        ok(f"({hf['passed']}/{hf['n']}" in rep, "REPORT.md held-out numbers differ from scorecard.json")
    ok(f"({fa['passed']}/{fa['n']})" in rep, "REPORT.md all-cases numbers differ from scorecard.json")

    # ---- one judge, and the artifacts match the committed prompts
    ok(man.get("judge_used_for_scores") == man.get("models_final", {}).get("judge"), "judge used for scores isn't the final judge")
    for name, h in man.get("prompt_hashes", {}).items():
        p = ROOT / "prompts" / name
        ok(p.exists() and hashlib.sha256(p.read_bytes()).hexdigest()[:12] == h, f"prompt {name} changed since this run")
    ok("prompt_hashes" in man, "manifest has no prompt hashes")

    # ---- the agent definition is portable and reads cleanly
    ok("\\" not in str(agent.get("knowledge_dir", "")), "knowledge_dir uses backslashes (won't load on linux/mac)")
    ok(not re.search(r"[{}\[\]]|': '", agent.get("refusal_message", "")), "refusal message contains a raw data structure")

    # ---- tool discipline + gaps handled
    names = {t["name"] for t in agent.get("tools", [])}
    caps = req.get("capabilities", {})
    ok("weather" not in names or caps.get("live_weather"), "weather tool attached without a weather capability")
    refuse = " ".join(t["topic"] for t in req.get("must_refuse", []))
    for g in req.get("gaps", []):
        topic = re.findall(r"'([^']+)'", g)
        ok(not topic or topic[0] in refuse, f"gap {topic} not in must-refuse")
    return errs


def main() -> int:
    runs = [ROOT / "runs" / a for a in sys.argv[1:]] or sorted(p for p in (ROOT / "runs").iterdir()
                                                             if (p / "scorecard.json").exists() and not p.name.startswith(("_", "console_")))
    bad = 0
    for run in runs:
        errs = check(run)
        print(f"{'OK  ' if not errs else 'FAIL'} {run.name}" + ("" if not errs else "\n  - " + "\n  - ".join(errs)))
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
