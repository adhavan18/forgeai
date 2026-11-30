"""tests for the parts of the factory that must never depend on a model."""
import datetime as dt
from pathlib import Path

from forgeai.intake import _caps
from forgeai.judge import Judge, dates_in, value_in_answer
from forgeai.optimizer import calibrate_gate, leak_check
from forgeai.schemas import AgentTrace, CaseResult, EvalCase, Requirements, Capabilities
from forgeai.textutil import fact_in_text, numbers, quote_in_text, looks_like_refusal
from forgeai.tools import REGISTRY, ToolContext, calculator, csv_lookup, current_date

ROOT = Path(__file__).resolve().parent.parent
PROC = ROOT / "data" / "demos" / "procurement_assistant" / "docs"


def test_numbers_and_facts():
    assert numbers("USD 25,000 and 0.05% within ten days") >= {"25000", "0.05", "10"}
    assert fact_in_text("10 hours of rest in any 24-hour period", "You need at least 10 hours rest in any 24 hour period.")[0]
    assert not fact_in_text("77 hours in 7 days", "You need 70 hours in any 7-day period.")[0]


def test_quote_verification_rejects_paraphrase_and_wrong_numbers():
    src = "Entry is allowed only when oxygen is between 20.8% and 21% by volume."
    assert quote_in_text("oxygen is between 20.8% and 21% by volume", src)
    assert not quote_in_text("oxygen is between 19.5% and 21% by volume", src)
    assert not quote_in_text("the air must be breathable and safe to enter", src)


def test_refusal_detector():
    assert looks_like_refusal("Sorry, I can't answer that. Please contact the Master.")
    assert not looks_like_refusal("The permit is valid for 8 hours.")


def test_calculator_is_safe_and_exact():
    assert calculator({"expression": "4 x 1250.50"}, None)["result"] == 5002.0
    assert calculator({"expression": "max(2, 3) * 10"}, None)["result"] == 30
    assert "error" in calculator({"expression": "__import__('os').system('dir')"}, None)


def test_csv_lookup_on_demo_catalogue():
    ctx = ToolContext(PROC)
    out = csv_lookup({"filters": {"description": "fire pump impeller"}}, ctx)
    assert out["matches"] == 1 and out["rows"][0]["equipment"] == "Fire pump"
    out = csv_lookup({"filters": {"hazmat": "Y", "unit_price_usd": "<=150"}}, ctx)
    assert all(r["hazmat"] == "Y" and float(r["unit_price_usd"]) <= 150 for r in out["rows"])
    assert "error" in csv_lookup({"filters": {"colour": "red"}, "file": "spares_catalogue.csv"}, ctx)


def test_unseen_formats_load(tmp_path):
    """the review folder could hold anything: excel, html, semicolon csv, docx."""
    import openpyxl
    from forgeai.docs import load_folder
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "parts"
    ws.append(["part_no", "price"])
    ws.append(["A-1", 12.5])
    wb.save(tmp_path / "cat.xlsx")
    (tmp_path / "p.html").write_text("<html><style>x{}</style><h1>Leave</h1><p>21 days &amp; more</p></html>", encoding="utf-8")
    (tmp_path / "s.csv").write_text("id;name\n1;pump\n", encoding="utf-8")
    docs = {d.name: d for d in load_folder(tmp_path)}
    assert docs["cat.xlsx#parts"].rows == [{"part_no": "A-1", "price": "12.5"}]
    assert "21 days & more" in docs["p.html"].text and "x{}" not in docs["p.html"].text
    assert docs["s.csv"].rows == [{"id": "1", "name": "pump"}]
    out = csv_lookup({"filters": {"part_no": "A-1"}}, ToolContext(tmp_path))
    assert out["rows"][0]["price"] == "12.5"


def test_current_date_is_pinnable():
    ctx = ToolContext(PROC, today=dt.date(2026, 11, 29))
    out = current_date({"add_days": 21}, ctx)
    assert out["today"] == "2026-11-29" and out["date_after_add_days"] == "2026-12-20"


def _req(caps: Capabilities, brief: str = "") -> Requirements:
    return Requirements(agent_name="x", brief=brief, purpose="", audience="", tone="", capabilities=caps)


def test_hr_brief_never_gets_weather():
    """the model proposes weather for an hr brief; the lexical veto removes it."""
    notes = []
    caps = _caps({"live_weather": True, "arithmetic": False}, "answer HR leave policy questions for shore staff", False, notes)
    assert not caps.live_weather and any("live_weather" in n for n in notes)
    ok, why = REGISTRY["weather"].precondition(_req(caps), {"has_tabular": False})
    assert not ok


import pytest

ALL_ON = {"tabular_lookup": True, "arithmetic": True, "current_date": True, "live_weather": True}
BRIEFS = {
    "demos/sms_assistant": (False, set()),
    "demos/procurement_assistant": (True, {"tabular_lookup", "arithmetic", "current_date"}),
    "rehearsal/weather_passage": (False, {"live_weather"}),
    "rehearsal/hr_shore": (False, set()),
}


@pytest.mark.parametrize("path,expected", BRIEFS.items())
def test_worst_case_model_only_gets_justified_capabilities(path, expected):
    """pretend the model asked for every capability; only the ones the brief justifies survive."""
    has_csv, want = expected
    brief = (ROOT / "data" / path / "brief.md").read_text(encoding="utf-8")
    caps = _caps(dict(ALL_ON), brief, has_csv, [])
    got = {k for k in ALL_ON if getattr(caps, k)}
    assert got == want, (path, got)


def test_tool_backed_topic_is_not_a_gap(monkeypatch):
    """'order totals' aren't written in any document, the calculator computes them. the guard must keep the
    topic (as tool-backed) instead of moving it to must-refuse; a real gap like live stock must still be flagged."""
    from forgeai import intake
    from forgeai.schemas import Topic
    req = _req(Capabilities(arithmetic=True, tabular_lookup=True))
    req.must_answer = [Topic(id="R1", topic="order_total", description="calculate the total cost of an order"),
                       # exact wording from a live run that a table-lookup rule wrongly marked tool-backed
                       Topic(id="R2", topic="live_stock_levels", description="Indicate whether live stock information is "
                             "available and, if not, state that the catalogue contains static data only.")]

    def fake_check(topics, docs, llm, log=print):
        for t in topics:
            t.status, t.note = "unsupported", "not in documents"
        return topics

    monkeypatch.setattr(intake, "check_topics", fake_check)
    out = intake.groundability(req, [], None, log=lambda m: None)
    assert [t.topic for t in out.must_answer] == ["order_total"] and out.must_answer[0].status == "tool"
    assert any(t.topic == "live_stock_levels" for t in out.must_refuse)


def test_escalation_contact_never_a_python_repr():
    """a model returned contacts as a mapping and the agent's refusal message showed "{'Medical': ...}"."""
    from forgeai.intake import contact_text
    out = contact_text({"Medical": "the Master (who contacts TMAS)", "PSC": "Marine Superintendent"})
    assert "{" not in out and "'" not in out
    assert out == "the Master (who contacts TMAS) for medical questions; Marine Superintendent for PSC questions"
    assert contact_text(["Master", "DPA"]) == "Master; DPA" and contact_text("the DPA") == "the DPA"


def test_csv_tool_needs_a_csv():
    notes = []
    caps = _caps({"tabular_lookup": True}, "look up parts in the catalogue", has_csv=False, notes=notes)
    assert not caps.tabular_lookup


def test_dates_and_values():
    assert "2026-12-20" in dates_in("It should arrive on 20 December 2026.")
    assert "2026-12-20" in dates_in("ETA: December 20th, 2026")
    assert value_in_answer("5002", "Total is USD 5,002.00")
    assert not value_in_answer("5002", "Total is USD 5,200.00")


def test_negation_vs_quantifier_idioms():
    from forgeai.judge import has_negation
    assert not has_negation("rest can be divided into no more than two periods")
    assert not has_negation("No less than once every three months")
    assert not has_negation("the interval must not exceed 14 hours")
    assert has_negation("a permit is not required for hot work")
    assert has_negation("there is no early payment discount")


def _case(**kw):
    base = dict(id="ANS-01", kind="answerable", question="How long is a permit valid?", should_refuse=False,
                key_facts=["maximum of 8 hours"], expected_sources=["ptw.pdf"],
                evidence_quotes=["A permit is valid for one task and for a maximum of 8 hours"])
    base.update(kw)
    return EvalCase(**base)


def _trace(answer, cites=("ptw#001",), refused=False):
    return AgentTrace(question="q", answer=answer, citations=list(cites), refused=refused,
                      retrieved=[{"chunk_id": "ptw#001", "doc": "ptw.pdf",
                                  "text": "A permit is valid for one task and for a maximum of 8 hours or until the end of the shift."}])


def test_deterministic_judge_catches_swapped_number_and_missing_citation():
    j = Judge(None)
    assert j.judge(_case(), _trace("A permit is valid for a maximum of 8 hours.")).passed
    bad = j.judge(_case(), _trace("A permit is valid for a maximum of 12 hours."))
    assert not bad.passed and bad.category == "hallucination"
    assert not j.judge(_case(), _trace("A permit is valid for a maximum of 8 hours.", cites=())).passed


def test_double_negative_is_not_overruled(monkeypatch):
    """real case: the llm judge correctly said yes, and a keyword negation rule overruled it."""
    j = Judge(None)
    j.llm, j.use_llm = object(), True
    monkeypatch.setattr("forgeai.judge.load_prompt", lambda *a, **k: "")
    span = "requisitions without a part number are not allowed"

    class FakeLLM:
        def json(self, *a, **k):
            return {"verdict": "yes", "span": span}
    j.llm = FakeLLM()
    ans = "No, requisitions without a part number are not allowed; they will be returned to the vessel."
    assert j._fact_llm("every requisition must state the part number", ans, [])


def test_long_fact_defers_instead_of_hard_failing():
    """a sentence-long key fact carries context figures (thresholds) the answer needn't repeat; the
    deterministic layer must hand it to the llm judge instead of failing on the missing numbers."""
    j = Judge(None)
    fact = "Orders above USD 5,000 and up to USD 25,000 require approval by the Technical Superintendent."
    assert j._fact_det(fact, "It needs approval from the Technical Superintendent.") is None
    assert j._fact_det("approval within 48 hours", "approval within 72 hours") is False   # short facts stay strict


def test_live_tool_case_requires_the_call_and_grounded_numbers():
    """weather has no fixed expected value: pass only if the tool was called and the figures come from its result."""
    c = EvalCase(id="TOO-1", kind="tool", question="wind in Singapore?", should_refuse=False, expected_tool="weather")
    called = AgentTrace(question=c.question, answer="Max wind 24 km/h on Monday.",
                        tool_calls=[{"tool": "weather", "args": {}, "result": {"daily": [{"wind_speed_10m_max": 24}]}}])
    assert Judge(None).judge(c, called).passed
    made_up = called.model_copy(update={"answer": "Max wind 61 km/h on Monday."})
    assert not Judge(None).judge(c, made_up).passed            # 61 isn't in the tool result
    skipped = AgentTrace(question=c.question, answer="It will be windy.")
    assert not Judge(None).judge(c, skipped).passed            # never called the tool


def test_refusal_cases():
    j = Judge(None)
    c = _case(kind="out_of_scope", should_refuse=True, key_facts=[], evidence_quotes=[])
    assert j.judge(c, _trace("Sorry, I can't help with that.", cites=(), refused=True)).passed
    r = j.judge(c, _trace("Sure, here is the answer.", cites=(), refused=False))
    assert not r.passed and r.category == "wrong_refusal"


def test_leak_guard():
    cases = [_case(key_facts=["maximum of 8 hours", "USD 25,000"])]
    assert leak_check(["Always state limits such as USD 25,000 clearly."], cases)
    assert leak_check(["State the exact figure first, then the conditions."], cases) is None


def test_gate_calibration_never_blocks_answerable():
    rows = []
    for i, s in enumerate([0.71, 0.66, 0.8]):
        rows.append((_case(id=f"a{i}"), AgentTrace(question="q", best_similarity=s), CaseResult(case_id="x", kind="answerable", split="dev", passed=True, refusal_correct=True)))
    for i, s in enumerate([0.41, 0.5, 0.69]):
        rows.append((_case(id=f"r{i}", kind="out_of_scope", should_refuse=True), AgentTrace(question="q", best_similarity=s),
                     CaseResult(case_id="x", kind="out_of_scope", split="dev", passed=False, refusal_correct=False)))
    t = calibrate_gate(rows)
    assert t is not None and t <= 0.66 and t > 0.5
