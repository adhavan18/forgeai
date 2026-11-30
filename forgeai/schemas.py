"""typed artifacts that flow between factory stages.

every stage reads and writes one of these, and every one of them is dumped to the run
folder, so a run can be audited (or resumed) stage by stage.
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------- intake / requirements

class Clarification(BaseModel):
    question: str
    resolves: str = ""            # which requirements field this question pins down
    default: str = ""             # what we assume if nobody answers
    answer: str = ""
    source: Literal["user", "answers_file", "assumed"] = "assumed"


class Evidence(BaseModel):
    chunk_id: str
    doc: str
    quote: str                    # verbatim span, verified to exist in the chunk


class Topic(BaseModel):
    id: str                       # R1, R2 ... (must-answer) / X1, X2 ... (must-refuse)
    topic: str
    description: str = ""
    # filled by the groundability guard
    status: Literal["unchecked", "grounded", "partial", "unsupported", "tabular", "tool"] = "unchecked"
    evidence: list[Evidence] = Field(default_factory=list)
    note: str = ""


class Capabilities(BaseModel):
    """what the brief needs beyond reading documents. drives tool selection."""
    tabular_lookup: bool = False
    arithmetic: bool = False
    current_date: bool = False
    live_weather: bool = False
    justification: dict[str, str] = Field(default_factory=dict)


class Requirements(BaseModel):
    agent_name: str
    brief: str
    purpose: str
    audience: str
    tone: str
    scope_in: list[str] = Field(default_factory=list)
    scope_out: list[str] = Field(default_factory=list)
    must_answer: list[Topic] = Field(default_factory=list)
    must_refuse: list[Topic] = Field(default_factory=list)
    capabilities: Capabilities = Field(default_factory=Capabilities)
    escalation_contact: str = ""
    clarifications: list[Clarification] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)          # flagged by the groundability guard
    assumptions: list[str] = Field(default_factory=list)
    groundability_verdict: Literal["ok", "degraded", "blocked", "unchecked"] = "unchecked"
    approved_by: Literal["user", "auto", "pending"] = "pending"


# ---------------------------------------------------------------- agent definition

class RetrievalConfig(BaseModel):
    chunk_size: int = 220             # words
    chunk_overlap: int = 40
    top_k: int = 4
    bm25_weight: float = 1.0          # reciprocal-rank-fusion weights
    dense_weight: float = 1.0
    abstain_threshold: float = 0.0    # if best dense similarity < this, refuse without calling the model
    query_expansion: dict[str, list[str]] = Field(default_factory=dict)
    rationale: dict[str, str] = Field(default_factory=dict)


class ToolBinding(BaseModel):
    name: str
    reason: str
    requirement_ids: list[str] = Field(default_factory=list)


class PromptSections(BaseModel):
    """the system prompt is assembled from named sections so the optimizer can patch one
    section at a time instead of regenerating the whole prompt."""
    role: str
    audience_and_tone: str
    scope: str
    answer_rules: str
    refusal_policy: str
    citation_rules: str
    tool_rules: str = ""
    extra_rules: list[str] = Field(default_factory=list)   # targeted rules added by the optimizer


class AgentDefinition(BaseModel):
    name: str
    version: int = 1
    description: str
    prompt: PromptSections
    retrieval: RetrievalConfig
    tools: list[ToolBinding] = Field(default_factory=list)
    rejected_tools: dict[str, str] = Field(default_factory=dict)
    strict_grounding: bool = False     # runtime firewall: drop numeric claims not present in context
    refusal_message: str
    knowledge_dir: str                 # folder the runner indexes
    output_contract: dict[str, Any]
    provenance: dict[str, str] = Field(default_factory=dict)

    def system_prompt(self) -> str:
        p = self.prompt
        parts = [
            f"# Role\n{p.role}",
            f"# Audience and tone\n{p.audience_and_tone}",
            f"# Scope\n{p.scope}",
            f"# How to answer\n{p.answer_rules}",
        ]
        if p.extra_rules:
            parts.append("# Additional rules\n" + "\n".join(f"- {r}" for r in p.extra_rules))
        parts.append(f"# When to refuse\n{p.refusal_policy}\nRefusal message to use: \"{self.refusal_message}\"")
        parts.append(f"# Citations\n{p.citation_rules}")
        if self.tools and p.tool_rules:
            parts.append(f"# Tools\n{p.tool_rules}")
        return "\n\n".join(parts)


# ---------------------------------------------------------------- evals

CaseKind = Literal["answerable", "multi_doc", "ambiguous", "out_of_scope", "gap", "injection", "tool"]


class EvalCase(BaseModel):
    id: str
    kind: CaseKind
    question: str
    should_refuse: bool
    key_facts: list[str] = Field(default_factory=list)
    expected_sources: list[str] = Field(default_factory=list)   # doc names
    evidence_quotes: list[str] = Field(default_factory=list)    # verbatim spans the facts came from
    expected_tool: Optional[str] = None
    expected_value: Optional[str] = None      # deterministic answer for tool cases (computed in python)
    split: Literal["dev", "holdout"] = "dev"
    generated_by: str = ""                    # prompt file that produced it
    audit: dict[str, Any] = Field(default_factory=dict)


class AgentTrace(BaseModel):
    question: str
    retrieved: list[dict[str, Any]] = Field(default_factory=list)   # chunk_id, doc, score, text
    best_similarity: float = 0.0
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    raw_output: str = ""
    answer: str = ""
    citations: list[str] = Field(default_factory=list)
    refused: bool = False
    abstained_by_gate: bool = False
    refusal_rechecked: bool = False     # refused without tools on step 1, got one nudge to try them
    error: str = ""                     # provider/infra failure: the agent never actually answered
    contract_ok: bool = True
    firewall_removed: list[str] = Field(default_factory=list)
    steps: int = 0
    latency_s: float = 0.0


FailureCategory = Literal["retrieval_miss", "prompt_defect", "hallucination", "wrong_refusal"]


class CaseResult(BaseModel):
    case_id: str
    kind: CaseKind
    split: str
    passed: bool
    refusal_correct: bool
    fact_recall: float = 0.0
    facts_found: list[str] = Field(default_factory=list)
    facts_missing: list[str] = Field(default_factory=list)
    grounded: bool = True
    unsupported_claims: list[str] = Field(default_factory=list)
    citation_valid: bool = True
    retrieval_hit: Optional[bool] = None
    category: Optional[FailureCategory] = None
    subcategory: str = ""
    judge_notes: list[str] = Field(default_factory=list)
    answer: str = ""


class Scorecard(BaseModel):
    iteration: int
    label: str
    split: str
    n: int
    passed: int
    pass_rate: float
    ci95: tuple[float, float]
    by_kind: dict[str, dict[str, float]] = Field(default_factory=dict)
    by_category: dict[str, int] = Field(default_factory=dict)
    hallucination_rate: float = 0.0
    refusal_accuracy: float = 0.0
    mean_fact_recall: float = 0.0
    retrieval_recall: float = 0.0
    infra_errors: int = 0               # cases excluded because the provider failed, not the agent


class Patch(BaseModel):
    iteration: int
    operator: str
    target: str                       # which part of the definition it touches
    category: FailureCategory
    addressed_cases: list[str]
    why: str
    before: Any = None
    after: Any = None
    status: Literal["proposed", "accepted", "rolled_back", "rejected_leak", "no_change"] = "proposed"
    score_before: Optional[float] = None
    score_after: Optional[float] = None
