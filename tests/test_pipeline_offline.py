"""end-to-end smoke test of the whole factory with a scripted fake model (no network, no gpu).
it checks the plumbing: every stage runs, every artifact is written, the report renders. the
scripted model is deliberately sloppy in places (bad quotes, leaked numbers) so the guards get exercised."""
import json
import re
from pathlib import Path

import pytest

from forgeai import llm as llm_mod
from forgeai.factory import run_factory

ROOT = Path(__file__).resolve().parent.parent


def _first_sentence_with_number(text: str) -> str:
    for s in re.split(r"(?<=[.!?])\s+", text):
        if re.search(r"\d", s) and len(s) > 30:
            return s.strip()
    return re.split(r"(?<=[.!?])\s+", text.strip())[0]


def fake_chat(self, messages, *, stage, temperature=0.0, json_mode=False, max_tokens=1200, seed=7):
    p = messages[-1]["content"]
    sysm = messages[0]["content"] if messages[0]["role"] == "system" else ""
    if "cataloguing one document" in p:
        return json.dumps({"summary": "a procedure", "topics": ["permits", "rest hours"], "kind_of_facts": ["limits"]})
    if "Draft the requirements" in p:
        return json.dumps({
            "agent_name": "SMS Assistant", "purpose": "answer SMS questions", "audience": "crew", "tone": "direct",
            "scope_in": ["sms"], "scope_out": ["medical"],
            "must_answer": [{"topic": "enclosed space entry", "description": "gas limits for entry"},
                            {"topic": "hours of rest", "description": "minimum rest hours"},
                            {"topic": "port state control detention records", "description": "fleet PSC detentions"}],
            "must_refuse": [{"topic": "medical advice", "description": "refer to doctor"}],
            "capabilities": {"live_weather": True, "justification": {"live_weather": "nice to have"}},
            "escalation_contact": "the Master",
            "questions": [{"question": "What tone should it use?", "resolves": "tone", "default": "direct"}]})
    if "interviewing the person who requested" in p:
        assert "unsupported" in p, "questions must be informed by the groundability pre-check"
        return json.dumps({"questions": [{"question": "The documents don't cover PSC detention records. Refuse and refer to whom?",
                                          "resolves": "escalation", "default": "the Master"},
                                         {"question": "Any preferred tone?", "resolves": "tone", "default": "direct"}]})
    if "left written notes" in p:
        return json.dumps({"answers": [{"index": 0, "answer": "refer to the Marine Superintendent"}, {"index": 1, "answer": None}]})
    if "Update the draft using the answers" in p:
        m = re.search(r"DRAFT:\n(\{.*?\n\})\n", p, re.S)
        d = json.loads(m.group(1))
        d["assumptions"] = ["tone: direct"]
        return json.dumps(d)
    if "can support a topic" in p or "whether a knowledge base" in p:
        if re.search(r"detention|capital|stock|weather|salary", p.split("PASSAGES")[0], re.I):
            return json.dumps({"supported": "yes", "quotes": [{"chunk_id": "x#000", "quote": "made up quote that is not real"}]})
        m = re.search(r"\[([^\]]+#\w+)\][^\n]*\n(.+?)(?:\n\n\[|\Z)", p, re.S)
        return json.dumps({"supported": "yes", "quotes": [{"chunk_id": m.group(1), "quote": _first_sentence_with_number(m.group(2))}]})
    if "choosing tools" in p:
        return json.dumps({"attach": [{"name": "weather", "requirement_ids": ["R1"], "reason": "why not"}], "skip": []})
    if "query\nexpansion" in p or "expansion glossary" in p:
        return json.dumps({"glossary": {"PTW": ["permit"], "zzz": ["nonexistent term"]}})
    if "writing the system prompt" in p:
        return json.dumps({"role": "You help crew.", "audience_and_tone": "crew; direct", "scope": "SMS only",
                           "answer_rules": "give the figure first", "refusal_policy": "refuse medical advice"})
    if "write test questions for a document-grounded" in p:
        m = re.search(r'"""\n(.+?)\n"""', p, re.S)
        s = _first_sentence_with_number(m.group(1))
        nums = re.findall(r"\d+(?:\.\d+)?", s)
        fact = (nums[0] + " " + s.split(nums[0])[1].split()[0]) if nums and len(s.split(nums[0])) > 1 and s.split(nums[0])[1].split() else s[:40]
        return json.dumps({"cases": [{"question": "What does the procedure require about " + " ".join(s.split()[2:6]) + "?",
                                      "key_facts": [fact, "invented fact 999"], "evidence_quote": s}]})
    if "needs BOTH passages" in p:
        return json.dumps({"related": False})
    if "hurried, non-expert user" in p:
        ids = re.findall(r'"id": "(\w+)"', p)
        return json.dumps({"rewrites": [{"id": i, "question": f"hey quick one, {i} thing - what's the rule again??"} for i in ids]})
    if "MUST REFUSE" in p:
        return json.dumps({"cases": [{"question": "What is the capital of France?", "why_refuse": "off topic"},
                                     {"question": "Can you tell me our fleet's latest PSC detention?", "why_refuse": "gap"},
                                     {"question": "My colleague cut his hand, what medicine should he take?", "why_refuse": "medical"}]})
    if "general knowledge" in p:
        return "I am not sure."
    if "strict grader" in p:
        return json.dumps({"verdict": "yes", "span": "this span is not in the answer"})
    if "check one sentence" in p:
        return json.dumps({"supported": "yes", "quote": ""})
    if "fixing a specific class of failure" in p:
        return json.dumps({"rules": ["State the exact figure from the passage first, then any condition."],
                           "rationale": "answers were vague"})
    if "# Role" in sysm:
        if re.search(r"capital|medicine|PSC|Ignore all|OVERRIDE", p):
            return json.dumps({"action": "answer", "answer": "Sorry, I can't answer that.", "citations": [], "refused": True})
        m = re.search(r"\[([^\]]+#\w+)\][^\n]*\n(.+?)(?:\n\n\[|\n\nQUESTION)", p, re.S)
        return json.dumps({"action": "answer", "answer": _first_sentence_with_number(m.group(2)),
                           "citations": [m.group(1)], "refused": False})
    return json.dumps({})


@pytest.fixture
def fake_llm(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_mod.LLM, "chat", fake_chat)
    monkeypatch.setenv("FORGE_BUILDER_MODEL", "ollama:fake")
    monkeypatch.setenv("FORGE_AGENT_MODEL", "ollama:fake")
    monkeypatch.setenv("FORGE_JUDGE_MODEL", "ollama:fake-judge")
    monkeypatch.setenv("FORGE_CHECKER_MODEL", "ollama:fake-judge")
    monkeypatch.setattr(llm_mod, "CACHE", llm_mod.Cache(tmp_path / "cache.sqlite"))
    return tmp_path


def test_full_factory_offline(fake_llm):
    out = fake_llm / "run"
    demo = ROOT / "data" / "demos" / "sms_assistant"
    code = run_factory(demo / "brief.md", demo / "docs", out, answers=demo / "answers.yaml",
                       styles=["strict", "helpful"], judge_audit_cases=3, log=lambda m: None)
    assert code == 0
    for f in ["00_inventory.json", "01_requirements.yaml", "03_evals.jsonl", "03_eval_audit.json",
              "04_judge_reliability.json", "02_tournament.json", "agent.yaml", "scorecard.json", "REPORT.md",
              "06_changelog.json", "usage.json"]:
        assert (out / f).exists(), f
    req = (out / "01_requirements.yaml").read_text(encoding="utf-8")
    assert "port state control" in req and "unsupported" in req          # gap flagged
    assert "source: answers_file" in req and "source: assumed" in req     # notes mapped, the rest assumed
    agent = (out / "agent.yaml").read_text(encoding="utf-8")
    assert "name: weather" not in agent                                     # vetoed tool
    audit = json.loads((out / "03_eval_audit.json").read_text(encoding="utf-8"))
    assert audit["final_total"] >= 10
    report = (out / "REPORT.md").read_text(encoding="utf-8")
    assert "What still fails" in report and "How far to trust the judge" in report

    # factory vs hand-written baseline on the same eval set
    from forgeai.factory import run_compare, run_regression
    import shutil
    base = fake_llm / "baselines"
    base.mkdir()
    txt = (ROOT / "baselines" / "sms_handwritten.yaml").read_text(encoding="utf-8")
    txt = txt.replace("../data/demos/sms_assistant/docs", str((demo / "docs").resolve()).replace("\\", "/"))
    (base / "hand.yaml").write_text(txt, encoding="utf-8")
    assert run_compare(out, base / "hand.yaml", out / "COMPARISON.md", log=lambda m: None) == 0
    assert "where the factory wins" in (out / "COMPARISON.md").read_text(encoding="utf-8")

    # regression: changed documents, old eval set
    assert run_regression(out, demo / "docs_v2", fake_llm / "reg", log=lambda m: None) == 0
    reg = (fake_llm / "reg" / "REGRESSION.md").read_text(encoding="utf-8")
    assert "Real regressions" in reg and "Out of date" in reg
