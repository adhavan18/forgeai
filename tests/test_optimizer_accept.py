"""the accept/rollback rule, replaying a real sequence from a live run: baseline 19/20, then candidates
at 19/20, 17/20 and 19/20. none of them fixes anything, so all three must be rolled back. (a bug once
compared candidate 3 against candidate 2's rolled-back score and accepted it as '85% -> 95%')."""
from pathlib import Path

from forgeai import optimizer as opt
from forgeai.schemas import AgentDefinition, AgentTrace, CaseResult, EvalCase, Patch, PromptSections, RetrievalConfig


def _defn():
    return AgentDefinition(name="t", description="t", prompt=PromptSections(role="r", audience_and_tone="a", scope="s",
                           answer_rules="x", refusal_policy="y", citation_rules="z"), retrieval=RetrievalConfig(),
                           refusal_message="no", knowledge_dir=".", output_contract={})


def test_rollback_is_measured_against_the_kept_version(monkeypatch, tmp_path):
    cases = [EvalCase(id=f"C{i}", kind="answerable", question=f"q{i}", should_refuse=False, split="dev") for i in range(20)]
    # pass patterns per evaluate() call: baseline, it1, it2, it3 (dev only; no holdout cases here)
    fail_sets = iter([{"C0"}, {"C0"}, {"C0", "C1", "C2"}, {"C0"}])

    def fake_eval(defn, cs, *a, **k):
        if not cs:
            return []
        fails = next(fail_sets)
        return [(c, AgentTrace(question=c.question), CaseResult(case_id=c.id, kind=c.kind, split="dev", passed=c.id not in fails,
                 refusal_correct=True, category=None if c.id not in fails else "prompt_defect")) for c in cs]

    def fake_propose(defn, rows, it, *a, **k):
        d = defn.model_copy(deep=True)
        d.version += 1
        return d, [Patch(iteration=it, operator="add_rules:answer_rules", target="prompt.answer_rules",
                         category="prompt_defect", addressed_cases=["C0"], why="test")]

    monkeypatch.setattr(opt, "evaluate", fake_eval)
    monkeypatch.setattr(opt, "propose", fake_propose)
    out = opt.optimize(_defn(), cases, None, None, None, tmp_path, tmp_path / "it", max_iter=3, log=lambda m: None)
    statuses = [p["status"] for p in out["patches"]]
    assert statuses == ["rolled_back", "rolled_back", "rolled_back"], statuses
    assert out["definition"].version == 1                       # nothing got in
    assert all(p["score_before"] == 0.95 for p in out["patches"])  # always vs the kept 19/20
