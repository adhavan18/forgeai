"""the whole pipeline, end to end, writing every intermediate artifact to the run folder."""
from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Callable, Optional

import yaml

from . import intake as intake_mod
from .docs import inventory, load_folder
from .evalgen import generate_evals
from .generator import generate
from .judge import Judge, judge_reliability
from .textutil import quote_in_text
from .llm import LLM, USAGE
from .optimizer import evaluate, optimize, scorecard
from .report import build_report
from .runtime import save_definition
from .schemas import Clarification, EvalCase, Requirements


def _w(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix in (".yaml", ".yml"):
        path.write_text(yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8")
    elif path.suffix == ".jsonl":
        path.write_text("\n".join(json.dumps(o, ensure_ascii=False) for o in obj) + "\n", encoding="utf-8")
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str), encoding="utf-8")


def run_factory(brief_path: Path, docs_dir: Path, out: Path, *, answers: Optional[Path] = None, interactive: bool = False,
                checkpoint: bool = False, styles: Optional[list[str]] = None, max_iter: int = 3,
                budget: int = 2_000_000, force: bool = False, today: Optional[dt.date] = None,
                judge_audit_cases: int = 5, log: Callable[[str], None] = print) -> int:
    t0 = time.time()
    out.mkdir(parents=True, exist_ok=True)
    USAGE.budget_tokens = budget
    today = today or dt.date.today()
    builder, agent_llm, judge_llm = LLM("builder"), LLM("agent"), LLM("judge")
    checker = LLM("checker")
    log(f"models: builder={builder.spec} agent={agent_llm.spec} judge={judge_llm.spec} checker={checker.spec}")
    from . import optimizer as _opt
    _opt.PROGRESS = log
    brief = brief_path.read_text(encoding="utf-8").strip()
    docs = load_folder(docs_dir)
    if not docs:
        raise SystemExit(f"no readable documents in {docs_dir}")
    inv = inventory(docs)
    _w(out / "00_inventory.json", inv)
    log(f"loaded {len(docs)} documents, {inv['total_words']} words")
    manifest = {"brief": str(brief_path), "docs": str(docs_dir), "today": today.isoformat(),
                "models": {"builder": builder.spec, "agent": agent_llm.spec, "judge": judge_llm.spec, "checker": checker.spec},
                "doc_hashes": {d.name: d.sha for d in docs}, "started": dt.datetime.now().isoformat(timespec="seconds"),
                # which version of every generation prompt produced this run's artifacts
                "prompt_hashes": {p.name: __import__("hashlib").sha256(p.read_bytes()).hexdigest()[:12]
                                  for p in sorted((Path(__file__).resolve().parent.parent / "prompts").glob("*.md"))}}

    # 1-2. intake + groundability -------------------------------------------------------
    answer_fn = intake_mod.interactive_answer if interactive else (lambda i, c: None)
    notes = answers.read_text(encoding="utf-8") if answers else ""
    req, intake_dbg = intake_mod.run_intake(brief, docs, builder, answer_fn, log, checker=checker, notes=notes)
    _w(out / "01_intake_catalogue.json", intake_dbg)
    req = intake_mod.groundability(req, docs, checker, log)
    if checkpoint:
        req = intake_mod.human_checkpoint(req, out / "01_requirements.yaml")
    else:
        req.approved_by = "auto"
        intake_mod.show_requirements(req)
    _w(out / "01_requirements.yaml", req.model_dump(mode="json"))
    if req.groundability_verdict == "blocked" and not force:
        msg = ("# ForgeAI refused to build this agent\n\nThe groundability guard found that the documents cannot support "
               "most of what the brief asks for. Building anyway would produce an agent that either refuses everything "
               "or hallucinates the gap away.\n\n## Gaps\n" + "\n".join(f"- {g}" for g in req.gaps) +
               "\n\nRe-run with more documents, a narrower brief, or `--force`.\n")
        (out / "REPORT.md").write_text(msg, encoding="utf-8")
        log("BLOCKED by groundability guard (see REPORT.md)")
        return 2

    # 3. generate (one definition per prompt style) ------------------------------------
    kdir = Path(os.path.relpath(docs_dir.resolve(), out.resolve())).as_posix()   # portable: forward slashes
    cands = generate(req, docs, kdir, builder, styles=styles or ["strict"], log=log)
    for d in cands:
        save_definition(d, out / "02_candidates" / f"agent_{d.provenance['prompt_style']}.yaml")

    # 4. evals -----------------------------------------------------------------------
    cases, audit = generate_evals(req, docs, cands[0], builder, checker, today=today, log=log, closed_book=agent_llm)
    _w(out / "03_evals.jsonl", [c.model_dump() for c in cases])
    _w(out / "03_eval_audit.json", audit)

    # 5-6. everything that produces a score runs with ONE judge model. if the judge's provider runs out mid-way
    # and it fails over, these phases are re-run from the start with the new judge (agent answers are cached,
    # so only the grading is redone). a report never mixes two graders.
    for attempt in range(3):
        judge_spec = judge_llm.spec
        refusal = [cands[0].refusal_message]
        judge = Judge(judge_llm, allowed=refusal)
        reliability = judge_reliability(cases, judge, {"deterministic_only": Judge(None, allowed=refusal),
                                                       "llm_only": Judge(judge_llm, use_deterministic=False, allowed=refusal)},
                                        log, max_cases=judge_audit_cases, paraphraser=builder)

        # prompt tournament on dev ---------------------------------------------------------
        dev = [c for c in cases if c.split == "dev"]
        tournament = []
        best = cands[0]
        if len(cands) > 1:
            scored = []
            for d in cands:
                rows = evaluate(d, dev, agent_llm, judge, out, today, stage="tournament")
                sc = scorecard(rows, 0, d.provenance["prompt_style"], "dev")
                scored.append((sc.pass_rate, -sc.hallucination_rate, sc.mean_fact_recall, d, sc))
                log(f"tournament: {d.provenance['prompt_style']} dev pass {sc.pass_rate:.2f} halluc {sc.hallucination_rate:.2f}")
            scored.sort(key=lambda x: x[:3], reverse=True)
            best = scored[0][3]
            for s in scored:
                tournament.append({"style": s[3].provenance["prompt_style"], **{k: getattr(s[4], k) for k in (
                    "pass_rate", "hallucination_rate", "refusal_accuracy", "mean_fact_recall")}, "winner": s[3] is best})

        # critic-optimizer ----------------------------------------------------------------
        opt = optimize(best, cases, agent_llm, judge, builder, out, out / "05_iterations", today, max_iter=max_iter, log=log)
        if judge_llm.spec == judge_spec:
            break
        log(f"judge switched {judge_spec} -> {judge_llm.spec} mid-way; re-scoring every phase with one judge")
    manifest["judge_used_for_scores"] = judge_llm.spec
    _w(out / "04_judge_reliability.json", reliability)
    if tournament:
        _w(out / "02_tournament.json", tournament)
    final = opt["definition"]
    final.provenance.update({"requirements_sha": str(hash(req.model_dump_json()))[-10:], "built": manifest["started"],
                             "agent_model": agent_llm.spec})
    save_definition(final, out / "agent.yaml")
    _w(out / "06_changelog.json", opt["patches"])
    _w(out / "scorecard.json", {"dev_iterations": opt["scorecards"], "holdout": opt["holdout"], "final_all": opt["final_all"],
                                "stop_reason": opt["stop_reason"], "tournament": tournament})

    # 7. report ------------------------------------------------------------------------
    usage = USAGE.as_dict()
    _w(out / "usage.json", usage)
    manifest["failovers"] = builder.failovers + agent_llm.failovers + judge_llm.failovers + checker.failovers
    manifest["models_final"] = {"builder": builder.spec, "agent": agent_llm.spec, "judge": judge_llm.spec}
    manifest["finished"] = dt.datetime.now().isoformat(timespec="seconds")
    manifest["wall_seconds"] = round(time.time() - t0, 1)
    _w(out / "run_manifest.json", manifest)
    (out / "REPORT.md").write_text(build_report(req, final, opt, audit, reliability, tournament, usage, manifest), encoding="utf-8")
    log(f"done in {manifest['wall_seconds']}s -> {out / 'REPORT.md'}")
    return 0


def run_compare(run: Path, other: Path, out_md: Path, today: Optional[dt.date] = None,
                log: Callable[[str], None] = print) -> int:
    """score another agent definition (e.g. hand-written) on a run's full eval set, next to the factory's agent."""
    from .runtime import load_definition
    from .judge import Judge
    agent_llm, judge_llm = LLM("agent"), LLM("judge")
    manifest = json.loads((run / "run_manifest.json").read_text(encoding="utf-8"))
    today = today or dt.date.fromisoformat(manifest["today"])
    cases = [EvalCase.model_validate(json.loads(l)) for l in (run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    factory_def = load_definition(run / "agent.yaml")
    other_def = load_definition(other)
    judge = Judge(judge_llm, allowed=[factory_def.refusal_message, other_def.refusal_message])
    rows_f = evaluate(factory_def, cases, agent_llm, judge, run, today, stage="compare_factory")
    rows_o = evaluate(other_def, cases, agent_llm, judge, other.parent, today, stage="compare_other")
    sf, so = scorecard(rows_f, 0, "factory", "all"), scorecard(rows_o, 0, other_def.name, "all")
    L = [f"# factory vs {other_def.name}\n",
         f"same eval set ({len(cases)} cases from `{(run / '03_evals.jsonl').as_posix()}`), same agent model `{agent_llm.spec}`, "
         f"same judge `{judge_llm.spec}`. only the agent definition differs.\n",
         "| | factory | " + other_def.name + " |", "|---|---|---|"]
    for k, lab in [("pass_rate", "pass rate"), ("hallucination_rate", "hallucination rate"), ("refusal_accuracy", "refusal accuracy"),
                   ("mean_fact_recall", "mean fact recall"), ("retrieval_recall", "retrieval recall")]:
        L.append(f"| {lab} | {getattr(sf, k):.0%} | {getattr(so, k):.0%} |")
    L.append(f"| 95% CI on pass rate | {sf.ci95[0]:.0%}-{sf.ci95[1]:.0%} | {so.ci95[0]:.0%}-{so.ci95[1]:.0%} |\n")
    L.append("## by kind\n\n| kind | factory | " + other_def.name + " |\n|---|---|---|")
    for kind in sorted(set(sf.by_kind) | set(so.by_kind)):
        a, b = sf.by_kind.get(kind, {}), so.by_kind.get(kind, {})
        L.append(f"| {kind} | {int(a.get('passed', 0))}/{int(a.get('n', 0))} | {int(b.get('passed', 0))}/{int(b.get('n', 0))} |")
    fwin = [(c, rf, ro) for (c, _, rf), (_, _, ro) in zip(rows_f, rows_o) if rf.passed and not ro.passed]
    owin = [(c, rf, ro) for (c, _, rf), (_, _, ro) in zip(rows_f, rows_o) if ro.passed and not rf.passed]
    L.append(f"\n## where the factory wins ({len(fwin)})\n")
    L += [f"- **{c.id}** ({c.kind}) {c.question}  \n  hand-written failed as {ro.category}/{ro.subcategory}" for c, rf, ro in fwin]
    L.append(f"\n## where the hand-written agent wins ({len(owin)})\n")
    L += [f"- **{c.id}** ({c.kind}) {c.question}  \n  factory failed as {rf.category}/{rf.subcategory}" for c, rf, ro in owin]
    overlap = not (sf.ci95[0] > so.ci95[1] or so.ci95[0] > sf.ci95[1])
    L.append(f"\n## what this does and doesn't show\n")
    L.append(f"- the two agents disagree on {len(fwin) + len(owin)} of {len(cases)} cases; they agree on the rest.")
    if overlap:
        L.append(f"- the 95% intervals overlap ({sf.ci95[0]:.0%}-{sf.ci95[1]:.0%} vs {so.ci95[0]:.0%}-{so.ci95[1]:.0%}), so this "
                 "is **not** evidence that either agent is better overall. the per-case differences above are the useful part.")
    else:
        L.append("- the 95% intervals don't overlap, so the gap is larger than this sample's noise.")
    L.append("- the eval set was generated by the factory, so it may favour the factory's own framing of the topics. the "
             "disagreeing cases are listed above with both outcomes so they can be checked by hand.")
    out_md.write_text("\n".join(L) + "\n", encoding="utf-8")
    _w(out_md.with_suffix(".json"), {"factory": sf.model_dump(), "other": so.model_dump(),
                                    "factory_wins": [c.id for c, _, _ in fwin], "other_wins": [c.id for c, _, _ in owin]})
    log(f"compare: factory {sf.pass_rate:.0%} vs {other_def.name} {so.pass_rate:.0%} -> {out_md}")
    return 0


def run_regression(old_run: Path, new_docs: Path, out: Path, today: Optional[dt.date] = None,
                   log: Callable[[str], None] = print) -> int:
    """documents changed: regenerate the agent from the SAME approved requirements, re-run the OLD eval set,
    and report which cases flipped."""
    from .docs import load_folder
    from .intake import groundability
    out.mkdir(parents=True, exist_ok=True)
    builder, agent_llm, judge_llm = LLM("builder"), LLM("agent"), LLM("judge")
    req = Requirements.model_validate(yaml.safe_load((old_run / "01_requirements.yaml").read_text(encoding="utf-8")))
    for t in req.must_answer:
        t.status, t.evidence = "unchecked", []
    old_gaps = list(req.gaps)
    req.gaps = []
    docs = load_folder(new_docs)
    req = groundability(req, docs, LLM("checker"), log)
    kdir = Path(os.path.relpath(new_docs.resolve(), out.resolve())).as_posix()
    defn = generate(req, docs, kdir, builder, log=log)[0]
    save_definition(defn, out / "agent.yaml")
    cases = [EvalCase.model_validate(json.loads(l)) for l in (old_run / "03_evals.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    judge = Judge(judge_llm, allowed=[defn.refusal_message])
    rows = evaluate(defn, cases, agent_llm, judge, out, today or dt.date.today(), stage="regression")
    old = {}
    for f in ("final_dev.jsonl", "final_holdout.jsonl"):
        p = old_run / "05_iterations" / f
        if p.exists():
            for l in p.read_text(encoding="utf-8").splitlines():
                o = json.loads(l)
                old[o["case"]["id"]] = o["result"]["passed"]
    broke = [(c, tr, r) for c, tr, r in rows if old.get(c.id) and not r.passed]
    fixed = [(c, tr, r) for c, tr, r in rows if old.get(c.id) is False and r.passed]
    sc = scorecard(rows, 0, "regression", "all")
    # split the breaks: if a case's evidence no longer exists in the new documents, the TEST is out of date (the
    # documents changed or the source was removed). if the evidence is still there, the AGENT regressed.
    new_corpus = "\n".join(d.text for d in docs)
    # trace each expected fact back to the sentence(s) it came from in the OLD documents; if any of those sentences
    # is gone from the new documents, the test is out of date (checking only the evidence quote missed a changed
    # "8 hours" that sat in a neighbouring sentence)
    from .runtime import load_definition as _ld
    from .textutil import fact_in_text as _fit, sentences as _sents
    old_def = _ld(old_run / "agent.yaml")
    old_kdir = (old_run / str(old_def.knowledge_dir).replace("\\", "/")).resolve()
    old_sentences = [s for d in load_folder(old_kdir) for s in _sents(d.text)]
    from .textutil import norm as _norm
    new_norm = _norm(new_corpus)

    def is_stale(c) -> bool:
        if any(not quote_in_text(q, new_corpus, 0.85) for q in c.evidence_quotes):
            return True
        for f in c.key_facts:
            src = [s for s in old_sentences if _fit(f, s)[0]]
            # exact (normalised) match on purpose: a fuzzy match scores "8 hours" vs "6 hours" as unchanged
            if src and not any(_norm(s) in new_norm for s in src):
                return True
        return False
    stale = [(c, tr, r) for c, tr, r in broke if is_stale(c)]
    real = [b for b in broke if b not in stale]
    L = [f"# Regression report: {req.agent_name}\n",
         f"old run: `{old_run.as_posix()}`; new documents: `{new_docs.as_posix()}`\n",
         f"old eval set re-run against the regenerated agent: **{sc.passed}/{sc.n} pass ({sc.pass_rate:.0%})**\n",
         f"groundability gaps before: {old_gaps or 'none'}  \ngaps now: {req.gaps or 'none'}\n",
         f"{len(broke)} case(s) that passed before now fail. each one is checked against the new documents:\n",
         f"- **{len(stale)} out of date**: the passage the test was built from changed or was removed, so the old expected "
         "answer may simply be wrong now. a human should update or retire these tests.",
         f"- **{len(real)} real regressions**: the passage is still there, unchanged, but the regenerated agent no longer "
         "gets it right.\n",
         f"## Real regressions ({len(real)})"]
    for c, tr, r in real:
        L.append(f"- **{c.id}** {c.question}  \n  now: {r.category}/{r.subcategory}; answer: {tr.answer[:200]}  \n"
                 f"  expected facts: {c.key_facts}; missing: {r.facts_missing}")
    if not real:
        L.append("none.")
    L.append(f"\n## Out of date: the source changed ({len(stale)})")
    for c, tr, r in stale:
        gone = [q for q in c.evidence_quotes if not quote_in_text(q, new_corpus, 0.85)] or [
            s for f in c.key_facts for s in old_sentences if _fit(f, s)[0] and _norm(s) not in new_norm]
        L.append(f"- **{c.id}** {c.question}  \n  old source sentence no longer in the documents: \"{gone[0][:160] if gone else '?'}\"  \n"
                 f"  agent now says: {tr.answer[:200]}")
    L.append(f"\n## Newly passing ({len(fixed)})")
    L += [f"- {c.id} {c.question}" for c, _, _ in fixed] or ["none."]
    (out / "REGRESSION.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    _w(out / "regression_results.jsonl", [{"case": c.model_dump(), "result": r.model_dump()} for c, _, r in rows])
    log(f"regression: {len(broke)} broke, {len(fixed)} fixed -> {out / 'REGRESSION.md'}")
    return 0
