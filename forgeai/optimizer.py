"""stage 6: critic -> optimizer loop.

run dev evals -> every failure already carries a category from the judge -> one targeted operator per
category -> re-run -> keep the patch set only if dev score goes up without breaking more than it fixes,
otherwise roll back and try the next operator next round. max 3 iterations, early stop when an
iteration stops paying for itself, hard stop on token budget.

operators are deliberately boring and specific:
  retrieval_miss  -> retrieval params searched OFFLINE by recall@k on dev evidence (no llm calls at all)
  wrong_refusal   -> calibrate the abstain gate from dev similarity scores, or add refusal rules
  hallucination   -> switch on the numeric grounding firewall, then add grounding rules
  prompt_defect   -> add 1-2 rules to the section that failed (tools / citations / answer rules)
rule text written by the llm passes a leak guard: if it contains test answers it's thrown away.
"""
from __future__ import annotations

import concurrent.futures as cf
import json
import os
from pathlib import Path
from typing import Callable, Optional

from rapidfuzz import fuzz

from .llm import LLM, USAGE, BudgetExceeded, LLMError, load_prompt
from .runtime import Agent
from .schemas import AgentDefinition, AgentTrace, CaseResult, EvalCase, Patch, Scorecard
from .judge import Judge
from .textutil import norm, numbers, quote_in_text, wilson

WORKERS = int(os.getenv("FORGE_WORKERS", "3"))


# ------------------------------------------------------------------ evaluation

PROGRESS: Callable[[str], None] = lambda m: None   # set by the factory so long evals show signs of life


def evaluate(defn: AgentDefinition, cases: list[EvalCase], agent_llm: LLM, judge: Judge, base_dir: Path,
             today=None, stage: str = "eval") -> list[tuple[EvalCase, AgentTrace, CaseResult]]:
    agent = Agent(defn, agent_llm, base_dir=base_dir, today=today)
    done = [0]
    lock = __import__("threading").Lock()

    def one(c: EvalCase):
        try:
            tr = agent.answer(c.question, stage=f"{stage}_agent")
            res = c, tr, judge.judge(c, tr)
        except BudgetExceeded:
            raise
        except Exception as e:   # one bad case must not take down an unattended run; it's recorded, not scored
            tr = AgentTrace(question=c.question, error=f"{type(e).__name__}: {str(e)[:200]}")
            res = c, tr, judge.judge(c, tr)
        with lock:
            done[0] += 1
            if done[0] % 5 == 0 or done[0] == len(cases):
                PROGRESS(f"  {stage}: {done[0]}/{len(cases)} cases")
        return res

    workers = 1 if agent_llm.provider == "ollama" else WORKERS
    with cf.ThreadPoolExecutor(workers) as ex:
        return list(ex.map(one, cases))


def scorecard(rows: list[tuple[EvalCase, AgentTrace, CaseResult]], iteration: int, label: str, split: str) -> Scorecard:
    infra = sum(r.subcategory == "infra_error" for _, _, r in rows)
    res = [r for _, _, r in rows if r.subcategory != "infra_error"]     # outages are not measurements
    n, k = len(res), sum(r.passed for r in res)
    by_kind: dict[str, dict[str, float]] = {}
    for r in res:
        d = by_kind.setdefault(r.kind, {"n": 0, "passed": 0})
        d["n"] += 1
        d["passed"] += int(r.passed)
    for d in by_kind.values():
        d["pass_rate"] = round(d["passed"] / d["n"], 3)
    cats: dict[str, int] = {}
    for r in res:
        if r.category:
            cats[r.category] = cats.get(r.category, 0) + 1
    answerable = [r for r in res if r.kind not in ("out_of_scope", "gap", "injection")]
    hits = [r.retrieval_hit for r in res if r.retrieval_hit is not None]
    return Scorecard(
        iteration=iteration, label=label, split=split, n=n, passed=k, pass_rate=round(k / n, 3) if n else 0,
        ci95=wilson(k, n), by_kind=by_kind, by_category=cats,
        hallucination_rate=round(sum(not r.grounded for r in res) / n, 3) if n else 0,
        refusal_accuracy=round(sum(r.refusal_correct for r in res) / n, 3) if n else 0,
        mean_fact_recall=round(sum(r.fact_recall for r in answerable) / len(answerable), 3) if answerable else 0,
        retrieval_recall=round(sum(hits) / len(hits), 3) if hits else 0,
        infra_errors=infra,
    )


# ------------------------------------------------------------------ operators

def retrieval_recall(defn: AgentDefinition, cases: list[EvalCase], base_dir: Path) -> float:
    agent = Agent(defn, llm=_NoLLM(), base_dir=base_dir)
    tot = hit = 0
    for c in cases:
        if not c.evidence_quotes or c.should_refuse:
            continue
        hits, _ = agent.index.search(c.question)
        tot += 1
        hit += all(any(quote_in_text(q, ch.text, 0.85) for ch, _ in hits) for q in c.evidence_quotes)
    return hit / tot if tot else 1.0


class _NoLLM:
    provider = "none"
    spec = "none"


def op_retrieval(defn: AgentDefinition, dev: list[EvalCase], base_dir: Path, tried: set[str]
                 ) -> Optional[tuple[AgentDefinition, str, str, float, float]]:
    r = defn.retrieval
    base = retrieval_recall(defn, dev, base_dir)
    cands = {
        f"top_k={min(10, r.top_k + 2)}": {"top_k": min(10, r.top_k + 2)},
        f"top_k={min(12, r.top_k + 4)}": {"top_k": min(12, r.top_k + 4)},
        "bm25_weight=2.0": {"bm25_weight": 2.0},
        "dense_weight=2.0": {"dense_weight": 2.0},
        f"chunk_size={max(100, int(r.chunk_size * 0.6))}": {"chunk_size": max(100, int(r.chunk_size * 0.6)),
                                                            "chunk_overlap": max(20, int(r.chunk_size * 0.12))},
        f"chunk_size={min(500, int(r.chunk_size * 1.5))}": {"chunk_size": min(500, int(r.chunk_size * 1.5)),
                                                            "chunk_overlap": int(r.chunk_size * 0.3)},
    }
    best = None
    for name, upd in cands.items():
        if name in tried:
            continue
        d2 = defn.model_copy(deep=True)
        d2.retrieval = r.model_copy(update=upd)
        rec = retrieval_recall(d2, dev, base_dir)
        # prefer real gains; on ties prefer cheaper (smaller top_k)
        key = (rec, -d2.retrieval.top_k)
        if rec > base + 1e-9 and (best is None or key > best[0]):
            best = (key, d2, name, rec)
    if not best:
        return None
    _, d2, name, rec = best
    return d2, name, f"offline search over {len(cands)} retrieval configs: recall@k on dev evidence {base:.2f} -> {rec:.2f}", base, rec


def calibrate_gate(rows: list[tuple[EvalCase, AgentTrace, CaseResult]]) -> Optional[float]:
    """pick the abstain threshold that best separates answerable from must-refuse dev questions by best
    dense similarity. false abstentions on answerable questions cost double: refusing a valid question is
    worse for users than letting the model's own refusal logic handle an off-topic one."""
    pos = sorted(tr.best_similarity for c, tr, _ in rows if not c.should_refuse and c.kind != "tool")
    neg = sorted(tr.best_similarity for c, tr, _ in rows if c.should_refuse and c.kind != "injection")
    if not pos or not neg:
        return None
    best_t, best_s = 0.0, -1e9
    for t in sorted(set(pos + neg)):
        t = round(t - 1e-4, 4)
        s = sum(p >= t for p in pos) * 2 + sum(n < t for n in neg) - 2 * len(pos)
        if s > best_s:
            best_t, best_s = t, s
    if sum(p < best_t for p in pos) > 0 or sum(n < best_t for n in neg) == 0:
        return None      # gate would refuse a valid question or catch nothing: don't use it
    return best_t


def leak_check(rules: list[str], cases: list[EvalCase]) -> Optional[str]:
    fact_nums = set()
    for c in cases:
        for f in c.key_facts:
            fact_nums |= {n for n in numbers(f) if len(n) >= 2}
    for rule in rules:
        if numbers(rule) & fact_nums:
            return f"rule contains eval answer number(s) {sorted(numbers(rule) & fact_nums)}"
        for c in cases:
            if fuzz.partial_ratio(norm(c.question), norm(rule)) > 85 and len(c.question) > 25:
                return f"rule copies eval question {c.id}"
            for f in c.key_facts:
                if len(f) > 12 and fuzz.partial_ratio(norm(f), norm(rule)) > 90:
                    return f"rule copies key fact of {c.id}"
    return None


def op_rules(defn: AgentDefinition, section: str, category: str, sub: str, fails, llm: LLM, all_cases: list[EvalCase],
             tried_rules: list[str]) -> tuple[list[str], str, Optional[str]]:
    current = getattr(defn.prompt, section) if section != "extra_rules" else "\n".join(defn.prompt.extra_rules)
    examples = []
    for c, tr, r in fails[:4]:
        examples.append({"question": c.question, "assistant_answer": tr.answer[:400],
                         "what_went_wrong": r.subcategory + (f"; unsupported: {r.unsupported_claims[:2]}" if r.unsupported_claims else "")
                         + ("; " + "; ".join(r.judge_notes[:2]) if r.judge_notes else ""),
                         "should_have": "refused" if c.should_refuse else "answered from the passages"})
    out = llm.json([{"role": "user", "content": load_prompt(
        "optimizer_rule", section=section, current=current or "(empty)", category=category, subcategory=sub,
        tried="\n".join(f"- {r}" for r in tried_rules) or "(none)",
        examples=json.dumps(examples, indent=1, ensure_ascii=False))}], stage="optimizer", temperature=0.3,
        seed=7 + len(tried_rules))
    rules = [str(x).strip() for x in (out.get("rules") or []) if str(x).strip()][:2]
    rules = [r for r in rules if all(fuzz.ratio(norm(r), norm(t)) < 85 for t in tried_rules)]
    leak = leak_check(rules, all_cases)
    return rules, str(out.get("rationale", "")), leak


def propose(defn: AgentDefinition, rows, it: int, llm: LLM, base_dir: Path, all_cases: list[EvalCase],
            tried: set[str], log: Callable[[str], None]) -> tuple[AgentDefinition, list[Patch]]:
    d = defn.model_copy(deep=True)
    patches: list[Patch] = []
    fails = [(c, tr, r) for c, tr, r in rows if not r.passed and r.subcategory != "infra_error"]
    groups: dict[str, list] = {}
    for f in fails:
        groups.setdefault(f[2].category or "prompt_defect", []).append(f)
    dev = [c for c, _, _ in rows]

    for cat, fs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        ids = [c.id for c, _, _ in fs]
        subs: dict[str, list] = {}
        for f in fs:
            subs.setdefault(f[2].subcategory, []).append(f)
        top_sub = max(subs, key=lambda s: len(subs[s]))

        if cat == "retrieval_miss":
            got = op_retrieval(d, dev, base_dir, tried)
            if got:
                d2, name, why, b, a = got
                patches.append(Patch(iteration=it, operator=f"retrieval:{name}", target="retrieval", category="retrieval_miss",
                                     addressed_cases=ids, why=why, before=d.retrieval.model_dump(exclude={"rationale", "query_expansion"}),
                                     after=d2.retrieval.model_dump(exclude={"rationale", "query_expansion"})))
                d.retrieval = d2.retrieval
                d.retrieval.rationale[f"patch_it{it}"] = why
                tried.add(name)
            else:
                patches.append(Patch(iteration=it, operator="retrieval:search", target="retrieval", category="retrieval_miss",
                                     addressed_cases=ids, status="no_change",
                                     why="searched top_k / fusion weights / chunk size offline; none raised dev recall, so nothing was changed"))
                log(f"  optimizer: no retrieval config improves dev recall; retrieval misses left as-is")
            continue

        if cat == "wrong_refusal" and "gate" not in tried:
            thr = None
            if top_sub == "under_refusal" and d.retrieval.abstain_threshold == 0:
                thr = calibrate_gate(rows)
            elif top_sub == "abstain_gate":
                thr = 0.0
            if thr is not None:
                patches.append(Patch(iteration=it, operator="abstain_gate", target="retrieval.abstain_threshold",
                                     category="wrong_refusal", addressed_cases=ids,
                                     why=("calibrated the similarity gate on dev: answerable questions all score above it, "
                                          "off-topic ones mostly below" if thr else "gate was refusing answerable questions; disabled"),
                                     before=d.retrieval.abstain_threshold, after=thr))
                d.retrieval.abstain_threshold = thr
                tried.add("gate")
                continue

        if cat == "hallucination" and not d.strict_grounding and "firewall" not in tried:
            patches.append(Patch(iteration=it, operator="grounding_firewall", target="strict_grounding",
                                 category="hallucination", addressed_cases=ids,
                                 why="answers contained figures that appear in no passage or tool result; runtime now drops such sentences",
                                 before=False, after=True))
            d.strict_grounding = True
            tried.add("firewall")
            continue

        # rule patches
        section = {"wrong_refusal": "refusal_policy", "hallucination": "answer_rules"}.get(cat)
        if cat == "prompt_defect":
            section = {"tool_not_used": "tool_rules", "missing_or_wrong_citation": "citation_rules"}.get(top_sub, "answer_rules")
        key = f"rules:{section}:{top_sub}:{it}"
        tried_rules = [r for t in tried if t.startswith(f"rule_text:{section}:") for r in [t.split(":", 2)[2]]]
        try:
            rules, rationale, leak = op_rules(d, section, cat, top_sub, subs[top_sub], llm, all_cases, tried_rules)
        except LLMError as e:
            log(f"  optimizer: rule writer failed: {e}")
            continue
        p = Patch(iteration=it, operator=f"add_rules:{section}", target=f"prompt.{section}", category=cat,
                  addressed_cases=[c.id for c, _, _ in subs[top_sub]], why=rationale or top_sub,
                  before=getattr(d.prompt, section), after=rules)
        if leak:
            p.status = "rejected_leak"
            p.why += f" | REJECTED by leak guard: {leak}"
            patches.append(p)
            log(f"  optimizer: rule patch rejected by leak guard ({leak})")
            continue
        if not rules:
            p.status, p.why = "no_change", p.why + " | the rule writer only repeated rules that already failed"
            patches.append(p)
            continue
        setattr(d.prompt, section, (getattr(d.prompt, section) + "\n" + "\n".join(f"- {r}" for r in rules)).strip())
        tried.add(key)
        tried.update(f"rule_text:{section}:{r}" for r in rules)
        patches.append(p)
    d.version = defn.version + 1
    return d, patches


# ------------------------------------------------------------------ the loop

def optimize(defn: AgentDefinition, cases: list[EvalCase], agent_llm: LLM, judge: Judge, builder: LLM,
             base_dir: Path, out_dir: Path, today=None, max_iter: int = 3, min_gain: float = 0.02,
             log: Callable[[str], None] = print) -> dict:
    dev = [c for c in cases if c.split == "dev"]
    hold = [c for c in cases if c.split == "holdout"]
    out_dir.mkdir(parents=True, exist_ok=True)

    def dump(rows, name):
        with open(out_dir / name, "w", encoding="utf-8") as f:
            for c, tr, r in rows:
                f.write(json.dumps({"case": c.model_dump(), "trace": tr.model_dump(), "result": r.model_dump()},
                                   ensure_ascii=False) + "\n")

    rows = evaluate(defn, dev, agent_llm, judge, base_dir, today, stage="eval_it0")
    dump(rows, "iter0_dev.jsonl")
    cards = [scorecard(rows, 0, "baseline", "dev")]
    kept_card = cards[0]
    log(f"optimizer: iteration 0 dev pass {cards[-1].passed}/{cards[-1].n} {cards[-1].by_category}")
    patches: list[Patch] = []
    tried: set[str] = set()
    stop_reason = "max iterations reached"
    initial = defn
    for it in range(1, max_iter + 1):
        if all(r.passed for _, _, r in rows):
            stop_reason = "all dev cases pass"
            break
        try:
            cand, ps = propose(defn, rows, it, builder, base_dir, cases, tried, log)
            live = [p for p in ps if p.status == "proposed"]
            if not live:
                patches += ps
                stop_reason = "no further targeted fix available"
                break
            new_rows = evaluate(cand, dev, agent_llm, judge, base_dir, today, stage=f"eval_it{it}")
        except BudgetExceeded as e:
            stop_reason = f"budget: {e}"
            break
        # cases where either version hit a provider error say nothing about the patch
        bad = {c.id for c, _, r in rows + new_rows if r.subcategory == "infra_error"}
        old = {c.id: r.passed for c, _, r in rows if c.id not in bad}
        new = {c.id: r.passed for c, _, r in new_rows if c.id not in bad}
        fixed = [k for k in new if new[k] and not old[k]]
        broke = [k for k in new if old[k] and not new[k]]
        # compare against the last KEPT version, never against a rolled-back candidate's score
        # (that bug once let a no-op patch in as "85% -> 95%" when the kept version was already at 95%)
        before = kept_card.pass_rate
        card = scorecard(new_rows, it, f"iteration {it}", "dev")
        after = card.pass_rate
        halluc_better = card.hallucination_rate < kept_card.hallucination_rate
        accept = (after > before or (after == before and halluc_better)) and len(broke) <= len(fixed)
        for p in live:
            p.score_before, p.score_after = before, after
            p.status = "accepted" if accept else "rolled_back"
            p.why += f" | fixed {fixed or '-'} broke {broke or '-'}"
        patches += ps
        dump(new_rows, f"iter{it}_dev.jsonl")
        log(f"optimizer: iteration {it} {'ACCEPT' if accept else 'ROLLBACK'} dev {before:.2f} -> {after:.2f} "
            f"(fixed {len(fixed)}, broke {len(broke)}) via {[p.operator for p in live]}")
        if accept:
            defn, rows = cand, new_rows
            card.label += " (accepted)"
            cards.append(card)
            kept_card = card
            if after - before < min_gain and it >= 2:
                stop_reason = f"early stop: iteration {it} gained {after - before:+.2f} (< {min_gain}); not worth the tokens"
                break
        else:
            card.label = f"iteration {it} candidate (rolled back, previous version kept)"
            cards.append(card)
        if USAGE.spent > USAGE.budget_tokens:
            stop_reason = "budget exhausted"
            break

    # holdout: never seen by the optimizer. scored for the initial and the final definition.
    hold_rows0 = evaluate(initial, hold, agent_llm, judge, base_dir, today, stage="holdout_initial") if hold else []
    hold_rows1 = evaluate(defn, hold, agent_llm, judge, base_dir, today, stage="holdout_final") if hold else []
    dump(hold_rows1, "final_holdout.jsonl")
    dump(rows, "final_dev.jsonl")
    final_all = rows + hold_rows1
    return {
        "definition": defn,
        "scorecards": [c.model_dump() for c in cards],
        "holdout": {"initial": scorecard(hold_rows0, 0, "initial definition", "holdout").model_dump() if hold else None,
                    "final": scorecard(hold_rows1, len(cards) - 1, "final definition", "holdout").model_dump() if hold else None},
        "final_all": scorecard(final_all, len(cards) - 1, "final, dev+holdout", "all").model_dump(),
        "patches": [p.model_dump() for p in patches],
        "stop_reason": stop_reason,
        "final_rows": final_all,
    }
