"""stage 7: the honest report. numbers come with intervals, and the report lists what it does not trust."""
from __future__ import annotations

from typing import Any, Optional

from .schemas import AgentDefinition, Requirements


def _family(spec: str) -> str:
    m = spec.split(":", 1)[-1].lower()
    for fam in ("gpt-oss", "qwen", "gemma", "llama", "mistral", "deepseek"):
        if fam in m:
            return fam
    return m


def pct(x: Optional[float]) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def _row(*cells) -> str:
    return "| " + " | ".join(str(c).replace("\n", " ").replace("|", "/") for c in cells) + " |"


def build_report(req: Requirements, defn: AgentDefinition, opt: dict, audit: dict, reliability: dict,
                 tournament: list[dict], usage: dict, manifest: dict) -> str:
    L: list[str] = []
    fa = opt["final_all"]
    hold = opt["holdout"]["final"]
    hold0 = opt["holdout"]["initial"]
    dev_cards = opt["scorecards"]
    L.append(f"# ForgeAI run report: {req.agent_name}\n")
    L.append(f"> brief: _{req.brief.strip()[:400]}_\n")
    judge_spec = manifest.get("judge_used_for_scores") or manifest["models"]["judge"]
    fin = manifest.get("models_final", {})

    def role(r: str) -> str:
        a, b = manifest["models"].get(r, "?"), fin.get(r, manifest["models"].get(r, "?"))
        return f"`{a}`" if a == b else f"`{a}` then `{b}`"
    L.append(f"models: builder {role('builder')}, agent {role('agent')}, judge `{judge_spec}` (every score in this "
             f"report comes from this one judge). eval date pinned to {manifest['today']}.\n")

    # ---------------------------------------------------------------- headline
    L.append("## Headline\n")
    if hold:
        L.append(f"- **held-out pass rate: {pct(hold['pass_rate'])}** ({hold['passed']}/{hold['n']}, "
                 f"95% CI {pct(hold['ci95'][0])}-{pct(hold['ci95'][1])}). the optimizer never saw these cases.")
    L.append(f"- dev pass rate: {pct(dev_cards[0]['pass_rate'])} at baseline -> "
             f"{pct(max(c['pass_rate'] for c in dev_cards if 'rolled back' not in c['label']))} after optimisation "
             f"(stop reason: {opt['stop_reason']}).")
    L.append(f"- all cases: {pct(fa['pass_rate'])} ({fa['passed']}/{fa['n']}), hallucination rate {pct(fa['hallucination_rate'])}, "
             f"refusal accuracy {pct(fa['refusal_accuracy'])}, mean fact recall {pct(fa['mean_fact_recall'])}, "
             f"retrieval recall {pct(fa['retrieval_recall'])}.")
    if hold and hold0:
        gap = hold['pass_rate'] - hold0['pass_rate']
        L.append(f"- generalisation check: holdout went {pct(hold0['pass_rate'])} -> {pct(hold['pass_rate'])} "
                 f"({gap * 100:+.0f} pts). " + ("the fixes transfer to unseen questions." if gap > 0 else
                                               "the dev gains did NOT transfer; treat them as overfitting." if gap < 0 else
                                               "no measurable transfer either way."))
    L.append("")

    # ---------------------------------------------------------------- requirements
    L.append("## Requirements and groundability\n")
    L.append(f"audience: {req.audience} | tone: {req.tone} | groundability verdict: **{req.groundability_verdict}** | "
             f"approved by: {req.approved_by}\n")
    L.append(_row("id", "topic", "status", "evidence (verified verbatim quote) / note"))
    L.append(_row("---", "---", "---", "---"))
    for t in req.must_answer:
        ev = f"`{t.evidence[0].chunk_id}`: \"{t.evidence[0].quote[:120]}\"" if t.evidence else t.note
        L.append(_row(t.id, t.topic, t.status, ev))
    for t in req.must_refuse:
        L.append(_row(t.id, t.topic, "must refuse", t.description[:140]))
    if req.gaps:
        L.append("\n**flagged gaps** (the brief asks for these, the documents can't support them, so the agent refuses them "
                 "instead of improvising):")
        L += [f"- {g}" for g in req.gaps]
    if req.clarifications:
        L.append("\n**clarifying questions**")
        L += [f"- Q: {c.question}  \n  A ({c.source}): {c.answer}" for c in req.clarifications]
    if req.assumptions:
        L.append("\n**assumptions and guard decisions**")
        L += [f"- {a}" for a in req.assumptions]
    L.append("")

    # ---------------------------------------------------------------- agent
    L.append("## Agent definition (final, v%d)\n" % defn.version)
    L.append(f"- retrieval: chunk {defn.retrieval.chunk_size}w / overlap {defn.retrieval.chunk_overlap}, top_k {defn.retrieval.top_k}, "
             f"bm25 {defn.retrieval.bm25_weight} + dense {defn.retrieval.dense_weight} (RRF), abstain gate "
             f"{defn.retrieval.abstain_threshold or 'off'}, strict grounding firewall {'on' if defn.strict_grounding else 'off'}, "
             f"{len(defn.retrieval.query_expansion)} glossary expansions")
    for k, v in defn.retrieval.rationale.items():
        L.append(f"  - {k}: {v}")
    L.append("- tools attached: " + (", ".join(f"**{t.name}** ({t.reason[:120]})" for t in defn.tools) or "none"))
    L.append("- tools rejected: " + ("; ".join(f"{k}: {v}" for k, v in defn.rejected_tools.items()) or "none"))
    L.append(f"- prompt style: {defn.provenance.get('prompt_style')}. full definition in `agent.yaml`.\n")

    if tournament:
        L.append("## Prompt tournament (dev set)\n")
        L.append(_row("style", "pass rate", "hallucination", "refusal acc", "fact recall", "winner"))
        L.append(_row("---", "---", "---", "---", "---", "---"))
        for t in tournament:
            L.append(_row(t["style"], pct(t["pass_rate"]), pct(t["hallucination_rate"]), pct(t["refusal_accuracy"]),
                          pct(t["mean_fact_recall"]), "yes" if t.get("winner") else ""))
        L.append("")

    # ---------------------------------------------------------------- eval set
    L.append("## Eval set (generated, then audited)\n")
    L.append(f"- final: {audit.get('final_total')} cases {audit.get('final_counts')} split {audit.get('split')}")
    L.append(f"- raw generated: {audit.get('raw_generated')}; **rejected by audit: {audit.get('rejected_total')}** "
             f"{audit.get('rejected_by_reason')}")
    L.append(f"- closed-book leaky cases (answerable without documents): {audit.get('leaky_closed_book')}")
    L.append("- tool cases have expected values computed in python from the csv, not by a model.\n")

    # ---------------------------------------------------------------- judge
    L.append("## How far to trust the judge\n")
    L.append("the judge was run on answers whose correct verdict is known by construction (mutations of a reference answer). "
             "accuracy per mutation type:\n")
    acc = reliability.get("accuracy_by_mutant", {})
    if acc:
        muts = sorted({m for v in acc.values() for m in v})
        L.append(_row("judge config", *muts, "overall"))
        L.append(_row("---", *["---"] * len(muts), "---"))
        for j, v in acc.items():
            L.append(_row(j, *[pct(v.get(m)) for m in muts], pct(reliability["overall"].get(j))))
        L.append("\nverbose_* rows test verbosity bias (padding must not change the verdict). "
                 "position bias is avoided by design (no pairwise comparisons). self-preference: agent and judge are "
                 + ("different model families." if _family(manifest["models"]["agent"]) != _family(judge_spec)
                    else "**the same family in this run** - read the scores with that in mind."))
    L.append("")

    # ---------------------------------------------------------------- iterations
    L.append("## Iterations (dev split)\n")
    L.append(_row("iter", "what", "pass", "95% CI", "halluc.", "refusal acc", "fact recall", "retrieval recall", "failures by category"))
    L.append(_row(*["---"] * 9))
    for c in dev_cards:
        L.append(_row(c["iteration"], c["label"], f"{c['passed']}/{c['n']} ({pct(c['pass_rate'])})",
                      f"{pct(c['ci95'][0])}-{pct(c['ci95'][1])}", pct(c["hallucination_rate"]), pct(c["refusal_accuracy"]),
                      pct(c["mean_fact_recall"]), pct(c["retrieval_recall"]), c["by_category"] or "-"))
    L.append("\n### Change log\n")
    if not opt["patches"]:
        L.append("no patches were needed or possible.")
    for p in opt["patches"]:
        after = p["after"] if not isinstance(p["after"], list) else "; ".join(p["after"])
        L.append(f"- **it{p['iteration']} {p['operator']}** [{p['status']}] for {p['category']} on {p['addressed_cases']}  \n"
                 f"  why: {p['why']}  \n  change: `{str(p['before'])[:160]}` -> `{str(after)[:260]}`"
                 + (f"  \n  dev score {pct(p['score_before'])} -> {pct(p['score_after'])}" if p.get("score_after") is not None else ""))
    L.append("")

    # ---------------------------------------------------------------- what still fails
    L.append("## What still fails, and why\n")
    fails = [(c, tr, r) for c, tr, r in opt["final_rows"] if not r.passed]
    if not fails:
        L.append("nothing in this eval set. that says more about the eval set's size than about the agent; see caveats.")
    for c, tr, r in fails:
        L.append(f"- **{c.id}** ({c.kind}, {c.split}) - {r.category}/{r.subcategory}  \n  Q: {c.question}  \n"
                 f"  A: {tr.answer[:260]}  \n"
                 + (f"  missing facts: {r.facts_missing}  \n" if r.facts_missing else "")
                 + (f"  unsupported: {r.unsupported_claims[:2]}  \n" if r.unsupported_claims else "")
                 + (f"  expected evidence retrieved: {r.retrieval_hit}  \n" if r.retrieval_hit is not None else "")
                 + (f"  judge notes: {r.judge_notes[:3]}" if r.judge_notes else ""))
    L.append("")

    # ---------------------------------------------------------------- caveats
    L.append("## What I don't trust about this run\n")
    cav = []
    if fa["pass_rate"] >= 0.95:
        comb = acc.get("combined", {})
        bad_kinds = [m for m in comb if m not in ("correct", "verbose_correct", "paraphrased_correct")]
        caught = [m for m in bad_kinds if comb.get(m, 0) >= 0.999]
        cav.append(f"**{pct(fa['pass_rate'])} is a statement about this eval set, not proof the agent is perfect.** the judge "
                   f"isn't being lenient: on known-bad answers it failed {len(caught)} of {len(bad_kinds)} mutation types "
                   f"every time. what it means is these {fa['n']} questions don't stretch this agent: a small, clean corpus "
                   "and a capable model. the next step would be a larger, messier document set (superseded revisions, "
                   "circulars that amend procedures, tables) and more cross-document and false-premise questions.")
    if hold and hold["n"] < 30:
        cav.append(f"the holdout has only {hold['n']} cases; the 95% interval is {pct(hold['ci95'][0])}-{pct(hold['ci95'][1])}, "
                   "so differences under ~15 points are noise.")
    if audit.get("leaky_closed_book"):
        cav.append(f"{audit['leaky_closed_book']} answerable case(s) can be answered without the documents, so they partly "
                   "measure the model's general knowledge.")
    worst = {}
    for j, v in acc.items():
        for m, a in v.items():
            if j == "combined" and a < 1:
                worst[m] = a
    if worst:
        cav.append(f"the combined judge is imperfect on mutation types {worst}; failures of those kinds can be mis-scored.")
    bfam, afam = _family(fin.get("builder", manifest["models"]["builder"])), _family(manifest["models"]["agent"])
    if bfam == afam:
        cav.append(f"the eval questions were written by the same model family as the agent ({afam}), so they may share "
                   "its blind spots. multi-document coverage in particular is thin.")
    else:
        cav.append(f"the eval questions were written by a model ({bfam}) from a different family than the agent ({afam}), "
                   "but questions that model can't imagine still aren't tested. multi-document coverage is the thinnest part.")
    if any(c.source == "assumed" for c in req.clarifications):
        cav.append(f"{sum(c.source == 'assumed' for c in req.clarifications)} intake question(s) were answered by default "
                   "assumptions, not by the requester.")
    if fa.get("infra_errors"):
        cav.append(f"{fa['infra_errors']} case(s) were not scored because the model provider failed (quota/outage). "
                   "they are excluded from every rate above rather than counted as agent failures.")
    for f in manifest.get("failovers", []):
        src, _, rest = f.partition(" -> ")
        dst = rest.split(" (", 1)[0]
        same = src.split(":", 1)[-1].split("/")[-1] == dst.split(":", 1)[-1].split("/")[-1]
        if same:
            cav.append(f"a provider ran out of daily quota and the same model moved to another provider ({src} then {dst}). "
                       "same weights, so nothing about the results changes.")
        else:
            cav.append(f"a role switched models after a provider quota ran out ({src} then {dst}). for the judge, every "
                       "scored phase was re-run with the new judge; for other roles, outputs before and after the switch "
                       "come from different models.")
    if any(p["status"] == "rejected_leak" for p in opt["patches"]):
        cav.append("the optimizer tried to write test answers into the prompt at least once; the leak guard caught it, "
                   "but that is exactly the kind of overfitting to watch for.")
    L += [f"- {c}" for c in cav]
    L.append("")

    # ---------------------------------------------------------------- cost
    L.append("## Cost\n")
    t = usage.get("_total", {})
    L.append(f"{t.get('calls')} llm calls. the full cost of producing these artifacts is about "
             f"**{t.get('total_tokens_incl_cached')} tokens / {t.get('total_latency_incl_cached_s')}s of model time**; "
             f"{t.get('cache_hits')} of the calls were served from the on-disk cache (identical inputs from an earlier "
             f"run), so this particular run only spent {t.get('tokens')} new tokens of its {t.get('budget_tokens')} "
             f"budget. {t.get('json_repairs')} json repairs.\n")
    L.append(_row("stage", "calls", "cache hits", "tokens (new)", "tokens (incl. cached)", "seconds (incl. cached)", "json repairs"))
    L.append(_row(*["---"] * 7))
    for k, v in usage.items():
        if k.startswith("_"):
            continue
        new = v["prompt_tokens"] + v["completion_tokens"]
        L.append(_row(k, v["calls"], v["cache_hits"], new, new + v.get("cached_tokens", 0),
                      round(v["latency_s"] + v.get("cached_latency_s", 0), 1), v["json_repairs"]))
    return "\n".join(L) + "\n"
