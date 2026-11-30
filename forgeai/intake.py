"""stage 1+2: intake interviewer and groundability guard."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

import yaml
from rich.console import Console
from rich.table import Table

from .docs import Document, chunk_documents
from .llm import LLM, load_prompt
from .retrieval import Index
from .schemas import Capabilities, Clarification, Evidence, Requirements, RetrievalConfig, Topic
from .textutil import quote_in_text

console = Console()
MAX_QUESTIONS = 5

# lexical evidence a capability needs before we believe the model's flag. the model can be
# talked into "it might be nice to have weather"; the brief has to actually say it.
# note: only the brief and the requester's answers count as evidence, never the model's own topic
# descriptions (the model would happily write "reporting deadlines" and then argue it needs a date tool).
# patterns are about what the USER wants computed, not words that merely appear in policies.
CAP_WORDS = {
    "live_weather": r"weather|forecast|wind speed|winds?\b|waves?\b|sea state|storm|typhoon|cyclone|swell",
    "current_date": r"\btoday\b|current date|days? (?:until|left|remaining|from now)|how (?:long|many days) until|"
                    r"when (?:would|will) .{0,40}arriv|arrival date|delivery date|overdue|expires? (?:on|in)|this (?:week|month)",
    "arithmetic": r"totals?\b|work out|calculat|how much would|quantit(?:y|ies) .{0,20}(?:cost|price)|budget|percentage|compute|order value",
    "tabular_lookup": r"catalog|catalogue|table|csv|spreadsheet|part (?:no|number)|sku|price list|look(?:s|ing)? ?up",
}


def _excerpt(d: Document, limit_words: int = 900) -> str:
    words = d.text.split()
    if len(words) <= limit_words:
        return d.text
    mid = len(words) // 2
    return " ".join(words[:600]) + "\n...\n" + " ".join(words[mid:mid + 300])


def catalogue_docs(docs: list[Document], llm: LLM) -> list[dict[str, Any]]:
    cat = []
    for d in docs:
        if d.kind == "csv":
            cat.append({"name": d.name, "kind": "table", "rows": len(d.rows), "columns": d.columns,
                        "sample_rows": d.rows[:3]})
            continue
        out = llm.json([{"role": "user", "content": load_prompt(
            "intake_doc_summary", name=d.name, headings="\n".join(t for t, _ in d.sections[:40]), excerpt=_excerpt(d))}],
            stage="intake")
        cat.append({"name": d.name, "kind": d.kind, "words": d.words,
                    "summary": out.get("summary", ""), "topics": out.get("topics", [])[:15],
                    "kind_of_facts": out.get("kind_of_facts", [])})
    return cat


AnswerFn = Callable[[int, Clarification], Optional[str]]


def interactive_answer(i: int, c: Clarification) -> Optional[str]:
    console.print(f"\n[bold cyan]Q{i + 1}.[/] {c.question}\n   [dim](enter = default: {c.default})[/]")
    try:
        a = input("   > ").strip()
    except EOFError:
        return None
    return a or None


def _caps(raw: dict, text_for_evidence: str, has_csv: bool, notes: list[str]) -> Capabilities:
    caps = Capabilities(**{k: bool(raw.get(k)) for k in ("tabular_lookup", "arithmetic", "current_date", "live_weather")},
                        justification={k: str(v) for k, v in (raw.get("justification") or {}).items()})
    low = text_for_evidence.lower()
    for flag, pat in CAP_WORDS.items():
        if getattr(caps, flag) and not re.search(pat, low):
            setattr(caps, flag, False)
            notes.append(f"vetoed capability '{flag}': the model proposed it but nothing in the brief or answers asks for it")
    if caps.tabular_lookup and not has_csv:
        caps.tabular_lookup = False
        notes.append("vetoed capability 'tabular_lookup': no table in the document folder")
    if has_csv and not caps.tabular_lookup and re.search(CAP_WORDS["tabular_lookup"], low):
        caps.tabular_lookup = True
        caps.justification["tabular_lookup"] = "document folder contains a table and the brief refers to it"
        notes.append("enabled 'tabular_lookup': a csv is present and the brief refers to catalogue/table data")
    return caps


def contact_text(v) -> str:
    """models sometimes return escalation contacts as a mapping ({"medical": "the Master", ...}). turn it into text
    a user can read; a python repr once ended up inside an agent's refusal message."""
    if isinstance(v, dict):
        def topic(k):
            k = str(k).strip()
            return k if k.isupper() else k.lower()     # keep acronyms like PSC, lowercase ordinary words
        return "; ".join(f"{str(w).strip()} for {topic(k)} questions" for k, w in v.items() if str(w).strip())
    if isinstance(v, list):
        return "; ".join(str(x).strip() for x in v if str(x).strip())
    return str(v or "").strip()


def _topics_from(items, prefix: str) -> list[Topic]:
    out = []
    for i, t in enumerate((items or [])[:10]):
        if isinstance(t, str):
            t = {"topic": t}
        if isinstance(t, dict) and t.get("topic"):
            out.append(Topic(id=f"{prefix}{i + 1}", topic=str(t.get("topic", "")), description=str(t.get("description", ""))))
    return out


def map_notes_to_answers(notes: str, qs: list[Clarification], llm: LLM) -> dict[int, str]:
    """requester left free-text notes instead of answering live: let the model pick out answers, but only
    ones the notes actually contain (null otherwise, so the default + 'assumed' label applies)."""
    if not notes.strip() or not qs:
        return {}
    out = llm.json([{"role": "user", "content": load_prompt(
        "intake_answer_map", notes=notes, questions="\n".join(f"{i}. {c.question}" for i, c in enumerate(qs)))}],
        stage="intake")
    res = {}
    for a in out.get("answers") or []:
        if isinstance(a, dict) and a.get("answer") not in (None, "", "null") and str(a.get("index", "")).isdigit():
            res[int(a["index"])] = str(a["answer"])
    return res


def run_intake(brief: str, docs: list[Document], llm: LLM, answer_fn: AnswerFn,
               log: Callable[[str], None] = print, checker: Optional[LLM] = None,
               notes: str = "") -> tuple[Requirements, dict]:
    """catalogue -> draft -> groundability PRE-check -> questions informed by what the docs can't support ->
    answers (live, from notes, or defaults) -> refined requirements. asking after the pre-check means the
    interviewer can say "your documents don't cover X - refuse it, or do you have a source?" instead of
    asking generic questions."""
    log("intake: cataloguing documents")
    catalogue = catalogue_docs(docs, llm)
    log("intake: drafting requirements")
    draft = llm.json([{"role": "user", "content": load_prompt(
        "intake_draft", brief=brief, catalogue=json.dumps(catalogue, indent=1, ensure_ascii=False))}],
        stage="intake", max_tokens=2000)

    pre = check_topics(_topics_from(draft.get("must_answer"), "R"), docs, checker or llm, log=lambda m: None)
    coverage = "\n".join(f"- {t.topic}: {t.status}" + (f" ({t.note[:160]})" if t.note else "") for t in pre)
    log("intake: pre-check " + ", ".join(f"{t.topic[:28]}={t.status}" for t in pre))
    qout = llm.json([{"role": "user", "content": load_prompt(
        "intake_questions", brief=brief, draft=json.dumps(draft, indent=1, ensure_ascii=False),
        coverage=coverage or "(no topics)", max_q=str(MAX_QUESTIONS))}], stage="intake", max_tokens=1500)
    qs = [Clarification(question=str(q.get("question", "")), resolves=str(q.get("resolves", "")), default=str(q.get("default", "")))
          for q in (qout.get("questions") or []) if isinstance(q, dict) and q.get("question")][:MAX_QUESTIONS]

    mapped = map_notes_to_answers(notes, qs, llm) if notes else {}
    for i, c in enumerate(qs):
        a = mapped.get(i) if notes else answer_fn(i, c)
        if a:
            c.answer, c.source = a, ("answers_file" if notes else "user")
        else:
            c.answer, c.source = c.default, "assumed"
    log(f"intake: {len(qs)} clarifying questions ({sum(c.source != 'assumed' for c in qs)} answered, "
        f"{sum(c.source == 'assumed' for c in qs)} assumed)")

    qa = "\n".join(f"Q: {c.question}\nA ({c.source}): {c.answer}" for c in qs) or "(no questions asked)"
    final = llm.json([{"role": "user", "content": load_prompt(
        "intake_refine", draft=json.dumps(draft, indent=1, ensure_ascii=False), qa=qa)}],
        stage="intake", max_tokens=2000) if qs else dict(draft)

    notes: list[str] = []
    evidence_text = brief + " " + " ".join(c.answer for c in qs if c.source != "assumed")
    caps = _caps(final.get("capabilities") or {}, evidence_text, any(d.kind == "csv" for d in docs), notes)

    topics = _topics_from
    req = Requirements(
        agent_name=str(final.get("agent_name") or draft.get("agent_name") or "assistant"),
        brief=brief,
        purpose=str(final.get("purpose", "")), audience=str(final.get("audience", "")), tone=str(final.get("tone", "")),
        scope_in=[str(x) for x in final.get("scope_in", [])], scope_out=[str(x) for x in final.get("scope_out", [])],
        must_answer=topics(final.get("must_answer"), "R"), must_refuse=topics(final.get("must_refuse"), "X"),
        capabilities=caps, escalation_contact=contact_text(final.get("escalation_contact", "")),
        clarifications=qs,
        assumptions=[str(a) for a in final.get("assumptions", [])] + notes,
    )
    return req, {"catalogue": catalogue, "draft": draft, "pre_check": [t.model_dump() for t in pre],
                 "questions_raw": qout, "notes_mapping": mapped}


# ---------------------------------------------------------------- groundability guard

def check_topics(topics: list[Topic], docs: list[Document], llm: LLM, log: Callable[[str], None] = print) -> list[Topic]:
    """for each topic: retrieve, ask the model for VERBATIM supporting quotes, then verify those quotes
    mechanically. a topic is only 'grounded' if a quote survives verification - so a model that says
    'yes it's covered' without being able to point at it doesn't get to pass the topic."""
    chunks = chunk_documents(docs, 220, 40)
    index = Index(chunks, RetrievalConfig(top_k=6))
    by_id = {c.id: c for c in chunks}
    for t in topics:
        # broad topics ("discounts, delivery charges, returns") need one query per part, or the parts that
        # don't win the single query look "unsupported" even though the documents cover them
        queries = [f"{t.topic}. {t.description}"]
        parts = [p.strip() for p in re.split(r",|;|\band\b|\bor\b", t.description) if len(p.strip()) >= 4]
        queries += [f"{t.topic} {p}" for p in parts[:5]]
        seen, hits = set(), []
        for rnd in range(6):
            for q in queries:
                res = index.search(q, k=6)[0]
                if rnd < len(res) and res[rnd][0].id not in seen:
                    seen.add(res[rnd][0].id)
                    hits.append(res[rnd])
            if len(hits) >= 9:
                break
        hits = hits[:9]
        passages = "\n\n".join(f"[{c.id}] ({c.doc} > {c.section})\n{c.text}" for c, _ in hits)
        out = llm.json([{"role": "user", "content": load_prompt(
            "ground_check", topic=t.topic, description=t.description or t.topic, passages=passages)}], stage="groundability")
        verdict = str(out.get("supported", "no")).lower()
        verified, rejected = [], 0
        for q in out.get("quotes") or []:
            if not isinstance(q, dict):
                continue
            c = by_id.get(str(q.get("chunk_id", "")).strip("[] "))
            quote = str(q.get("quote", ""))
            if c and quote_in_text(quote, c.text):
                verified.append(Evidence(chunk_id=c.id, doc=c.doc, quote=quote))
            else:
                # second chance: the quote may be real but attributed to the wrong passage id
                c2 = next((c2 for c2, _ in hits if quote_in_text(quote, c2.text)), None)
                if c2:
                    verified.append(Evidence(chunk_id=c2.id, doc=c2.doc, quote=quote))
                else:
                    rejected += 1
        t.evidence = verified[:2]
        if verdict.startswith("yes") and verified:
            t.status = "grounded"
        elif verdict.startswith(("yes", "partial")) and verified:
            t.status = "partial"
            t.note = str(out.get("missing", ""))[:300]
        else:
            t.status = "unsupported"
            t.note = (f"model claimed '{verdict}' but {rejected} quote(s) failed verification" if verdict != "no" and rejected
                      else str(out.get("missing", "") or "documents do not cover this"))[:300]
        log(f"  groundability {t.id} [{t.status}] {t.topic}")
    return topics


def groundability(req: Requirements, docs: list[Document], llm: LLM, log: Callable[[str], None] = print) -> Requirements:
    """verify every must-answer topic; unsupported ones become flagged gaps and must-refuse topics."""
    check_topics(req.must_answer, docs, llm, log)
    # a topic the documents can't state but an approved capability computes (order totals, arrival dates,
    # live weather) is tool-backed, not a gap. without this the guard told the procurement agent to refuse
    # the very totals its calculator exists for.
    # only COMPUTED capabilities count: table rows are already indexed as passages, so a topic the guard can't
    # find in them can't come out of a table lookup either ("live stock levels" isn't a catalogue column).
    tool_of = {"arithmetic": "calculator", "current_date": "current_date", "live_weather": "weather"}
    for t in req.must_answer:
        if t.status != "unsupported":
            continue
        text = f"{t.topic} {t.description}".replace("_", " ").lower()
        hits = [flag for flag, pat in CAP_WORDS.items()
                if flag in tool_of and getattr(req.capabilities, flag) and re.search(pat, text)]
        if hits:
            t.status = "tool"
            t.note = f"not stated in the documents; answered with the {', '.join(tool_of[h] for h in hits)} tool"
            log(f"  groundability {t.id} [tool] {t.topic}: {t.note}")
    unsupported = [t for t in req.must_answer if t.status == "unsupported"]
    for t in unsupported:
        req.gaps.append(f"{t.id} '{t.topic}': {t.note}")
        req.must_refuse.append(Topic(id=f"X{len(req.must_refuse) + 1}", topic=t.topic,
                                     description=f"requested in the brief but NOT covered by the documents; "
                                                 f"refer the user to {req.escalation_contact or 'the responsible team'}",
                                     status="unsupported", note="moved from must-answer by groundability guard"))
    # keep the scope lists consistent with the verdicts: an unsupported topic can't stay "in scope"
    if unsupported:
        from rapidfuzz import fuzz as _fz
        from .textutil import norm as _n
        keep_in = []
        for s in req.scope_in:
            hit = next((t for t in unsupported if _fz.token_set_ratio(_n(s), _n(t.topic)) >= 70), None)
            if hit:
                req.scope_out.append(f"{s} (requested, but not covered by the documents)")
            else:
                keep_in.append(s)
        req.scope_in = keep_in
    grounded = [t for t in req.must_answer if t.status in ("grounded", "partial", "tool")]
    if not grounded or len(unsupported) / max(1, len(req.must_answer)) >= 0.6:
        req.groundability_verdict = "blocked"
    elif unsupported:
        req.groundability_verdict = "degraded"
    else:
        req.groundability_verdict = "ok"
    req.must_answer = grounded
    return req


def show_requirements(req: Requirements) -> None:
    tb = Table(title=f"requirements: {req.agent_name}  (groundability: {req.groundability_verdict})")
    tb.add_column("id")
    tb.add_column("topic")
    tb.add_column("status")
    tb.add_column("evidence / note", overflow="fold")
    for t in req.must_answer + req.must_refuse:
        ev = t.evidence[0].quote[:90] if t.evidence else t.note[:90] or t.description[:90]
        tb.add_row(t.id, t.topic, t.status if t.id.startswith("R") else "refuse", ev)
    console.print(tb)
    if req.gaps:
        console.print("[bold yellow]flagged gaps (brief asks for it, documents can't support it):[/]")
        for g in req.gaps:
            console.print(f"  - {g}")


def human_checkpoint(req: Requirements, path: Path) -> Requirements:
    """approve / edit / abort. edit opens the yaml in an editor and re-validates it."""
    import os
    import subprocess
    show_requirements(req)
    while True:
        try:
            a = input("\napprove requirements? [a]pprove / [e]dit / [q]uit > ").strip().lower() or "a"
        except EOFError:
            a = "a"
        if a.startswith("a"):
            req.approved_by = "user"
            return req
        if a.startswith("q"):
            raise SystemExit("aborted at requirements checkpoint")
        if a.startswith("e"):
            path.write_text(yaml.safe_dump(req.model_dump(mode="json"), sort_keys=False, allow_unicode=True), encoding="utf-8")
            editor = os.getenv("EDITOR") or ("notepad" if os.name == "nt" else "nano")
            subprocess.call([editor, str(path)])
            req = Requirements.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
            show_requirements(req)
