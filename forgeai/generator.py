"""stage 3: requirements + documents -> declarative agent definition.

split of responsibilities, on purpose:
- the llm writes what needs language: role, tone, scope, refusal wording, synonyms
- plain code decides what needs to be right every time: retrieval parameters (from corpus stats),
  tool attachment (capability flag AND hard precondition), grounding + citation mechanics
"""
from __future__ import annotations

import json
from collections import Counter
from typing import Callable

from .docs import Document, chunk_documents, inventory
from .llm import LLM, load_prompt
from .runtime import OUTPUT_CONTRACT
from .schemas import AgentDefinition, PromptSections, Requirements, RetrievalConfig, ToolBinding
from .textutil import content_tokens, norm
from .tools import REGISTRY, registry_for_prompt

STYLES = {
    "strict": "precise and conservative: short answers, the exact figure or step first, no extra commentary",
    "helpful": "warm and explanatory: answer, then the conditions and exceptions that apply, in plain language",
    "checklist": "structured: answer in short bullet points that mirror the procedure or rule in the documents",
}

GROUNDING_CORE = ("Answer ONLY from the passages provided with each question"
                  " (and tool results, when a tool was used). If the passages do not contain the answer, refuse with"
                  " the refusal message instead of guessing - a wrong answer is worse than no answer."
                  " Never use outside knowledge for facts, numbers, names or rules.")

CITATION_RULES = ("Cite the id of every passage you used (e.g. \"hr-leave-policy#004\") in the citations list."
                  " Every figure you state must come from a cited passage or a tool result.")

TOOL_RULES = ("Use a tool only when the passages cannot answer by themselves: csv_lookup for exact rows in a table,"
              " calculator for any arithmetic (never do multiplication in your head), current_date for anything relative"
              " to today, weather for live forecasts. After the tool result, answer and cite the passages you used.")


def retrieval_config(docs: list[Document]) -> RetrievalConfig:
    inv = inventory(docs)
    med = inv["median_section_words"] or 200
    size = int(min(320, max(140, round(med * 1.1 / 10) * 10)))
    n_docs = len(docs)
    n_chunks = len(chunk_documents(docs, size, size // 5))
    top_k = 4 if n_chunks < 40 else 5
    if n_docs >= 3:
        top_k += 1
    return RetrievalConfig(
        chunk_size=size, chunk_overlap=size // 5, top_k=top_k,
        rationale={
            "chunk_size": f"median section is {med} words; sized to keep most sections whole ({size} words)",
            "top_k": f"{n_chunks} chunks across {n_docs} documents -> top_k {top_k}"
                     + (" (+1 because answers may span documents)" if n_docs >= 3 else ""),
            "fusion": "bm25 catches exact ids / part numbers / clause numbers, dense catches paraphrase; fused by RRF",
            "abstain_threshold": "starts disabled; calibrated on the dev eval split after evals are generated",
        })


def select_tools(req: Requirements, docs: list[Document], llm: LLM, log: Callable[[str], None] = print
                 ) -> tuple[list[ToolBinding], dict[str, str]]:
    inv = inventory(docs)
    slim = {"purpose": req.purpose, "capabilities": req.capabilities.model_dump(),
            "must_answer": [{"id": t.id, "topic": t.topic, "description": t.description} for t in req.must_answer]}
    out = llm.json([{"role": "user", "content": load_prompt(
        "generator_tools", requirements=json.dumps(slim, indent=1), registry=json.dumps(registry_for_prompt(), indent=1))}],
        stage="generator")
    proposed = {a.get("name"): a for a in out.get("attach", []) if isinstance(a, dict)}
    attached, rejected = [], {}
    for name, spec in REGISTRY.items():
        ok, why = spec.precondition(req, inv)
        llm_wants = name in proposed
        if ok:
            p = proposed.get(name, {})
            ids = [i for i in p.get("requirement_ids", []) if any(t.id == i for t in req.must_answer)]
            reason = p.get("reason") or f"attached by rule: {why}"
            attached.append(ToolBinding(name=name, reason=reason, requirement_ids=ids))
            if not llm_wants:
                log(f"  tools: {name} attached by rule although the model skipped it ({why})")
        else:
            rejected[name] = why + (" (the model proposed it; vetoed)" if llm_wants else "")
            if llm_wants:
                log(f"  tools: vetoed {name}: {why}")
    return attached, rejected


def build_glossary(req: Requirements, docs: list[Document], llm: LLM) -> dict[str, list[str]]:
    corpus = " ".join(norm(d.text) for d in docs)
    freq = Counter(t for d in docs for t in content_tokens(d.text) if len(t) > 3 and not t.isdigit())
    doc_terms = [w for w, _ in freq.most_common(80)]
    out = llm.json([{"role": "user", "content": load_prompt(
        "generator_glossary", audience=req.audience, topics=", ".join(t.topic for t in req.must_answer),
        doc_terms=", ".join(doc_terms))}], stage="generator")
    gl = {}
    for term, syns in (out.get("glossary") or {}).items():
        if not isinstance(syns, list):
            syns = [syns]
        keep = [str(s) for s in syns if norm(str(s)) and norm(str(s)) in corpus and norm(str(s)) != norm(term)]
        if keep and len(term) >= 2:
            gl[str(term)] = keep[:3]
    return gl


def write_sections(req: Requirements, llm: LLM, style: str) -> PromptSections:
    slim = {
        "agent_name": req.agent_name, "purpose": req.purpose, "audience": req.audience, "tone": req.tone,
        "must_answer": [t.topic for t in req.must_answer], "must_refuse": [t.topic for t in req.must_refuse],
        "gaps_not_covered_by_documents": req.gaps, "escalation_contact": req.escalation_contact,
    }
    out = llm.json([{"role": "user", "content": load_prompt(
        "generator_prompt", requirements=json.dumps(slim, indent=1, ensure_ascii=False), style=STYLES[style])}],
        stage="generator", temperature=0.4)

    def s(k: str) -> str:
        v = out.get(k, "")
        return "\n".join(f"- {x}" for x in v) if isinstance(v, list) else str(v)

    return PromptSections(role=s("role"), audience_and_tone=s("audience_and_tone"), scope=s("scope"),
                          answer_rules=s("answer_rules") + "\n" + GROUNDING_CORE,
                          refusal_policy=s("refusal_policy"), citation_rules=CITATION_RULES)


def generate(req: Requirements, docs: list[Document], knowledge_dir: str, llm: LLM,
             styles: list[str] | None = None, log: Callable[[str], None] = print) -> list[AgentDefinition]:
    """returns one definition per prompt style (the tournament picks the winner later)."""
    styles = styles or ["strict"]
    rcfg = retrieval_config(docs)
    log(f"generator: retrieval chunk={rcfg.chunk_size} top_k={rcfg.top_k}")
    tools, rejected = select_tools(req, docs, llm, log)
    log(f"generator: tools attached={[t.name for t in tools]} rejected={list(rejected)}")
    rcfg.query_expansion = build_glossary(req, docs, llm)
    log(f"generator: glossary with {len(rcfg.query_expansion)} verified entries")
    esc = req.escalation_contact or "the responsible team"
    refusal = (f"Sorry, I can't answer that from the {req.agent_name} knowledge base. "
               + (f"For help, contact {esc}." if ";" in esc else f"Please contact {esc} for help with this."))
    defs = []
    for style in styles:
        sec = write_sections(req, llm, style)
        if tools:
            sec.tool_rules = TOOL_RULES
        defs.append(AgentDefinition(
            name=req.agent_name, description=req.purpose, prompt=sec, retrieval=rcfg.model_copy(deep=True),
            tools=tools, rejected_tools=rejected, refusal_message=refusal, knowledge_dir=knowledge_dir,
            output_contract=OUTPUT_CONTRACT,
            provenance={"prompt_style": style, "builder_model": llm.spec},
        ))
    return defs
