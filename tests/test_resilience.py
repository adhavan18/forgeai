"""the factory must survive a provider running out of quota mid-run, and must never score an outage as
the agent 'refusing'. both happened for real on the free tier."""
from forgeai import llm as L
from forgeai.judge import Judge
from forgeai.schemas import AgentTrace, EvalCase


def test_failover_to_next_model_on_daily_quota(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "CACHE", L.Cache(tmp_path / "c.sqlite"))
    m = L.LLM("agent", spec="groq:model-a")
    m.chain = ["groq:model-a", "cerebras:model-b"]

    def fake_post(self, body):
        if self.spec == "groq:model-a":
            raise L.QuotaExhausted("groq:model-a: daily quota exhausted")
        return {"choices": [{"message": {"content": "hello from b"}}], "usage": {"prompt_tokens": 3, "completion_tokens": 3}}

    monkeypatch.setattr(L.LLM, "_post", fake_post)
    assert m.chat([{"role": "user", "content": "hi"}], stage="t") == "hello from b"
    assert m.spec == "cerebras:model-b" and len(m.failovers) == 1


def test_failover_gives_up_at_the_end_of_the_chain(monkeypatch, tmp_path):
    monkeypatch.setattr(L, "CACHE", L.Cache(tmp_path / "c.sqlite"))
    m = L.LLM("agent", spec="groq:model-a")

    def fake_post(self, body):
        raise L.QuotaExhausted("gone")

    monkeypatch.setattr(L.LLM, "_post", fake_post)
    try:
        m.chat([{"role": "user", "content": "hi"}], stage="t")
        assert False, "should have raised"
    except L.QuotaExhausted:
        pass


def test_json_list_answers_are_unwrapped_or_repaired(monkeypatch, tmp_path):
    """a model answered a json prompt with an array and crashed the judge; now it's unwrapped or repaired."""
    monkeypatch.setattr(L, "CACHE", L.Cache(tmp_path / "c.sqlite"))
    m = L.LLM("judge", spec="gemini:fake")
    replies = iter(['[{"verdict": "yes"}]', '["a", "b"]', '{"verdict": "no"}'])
    monkeypatch.setattr(L.LLM, "chat", lambda self, *a, **k: next(replies))
    assert m.json([{"role": "user", "content": "x"}], stage="t") == {"verdict": "yes"}
    assert m.json([{"role": "user", "content": "y"}], stage="t") == {"verdict": "no"}   # list -> repaired


def test_json_with_raw_newlines_inside_strings():
    """the 'checklist' prompt style made the builder emit bullet lists with literal newlines inside strings."""
    assert L.extract_json('{"rules": "- one\n- two"}') == {"rules": "- one\n- two"}
    assert L.extract_json('here you go: {"a": "x\ny"} thanks') == {"a": "x\ny"}


def test_json_with_unescaped_quotes_inside_strings():
    """real builder output: prose quotes inside a json string value, unescaped."""
    raw = '{"answer_rules": "Begin with the rule (e.g., "Permit to Work must be issued") then explain.", "scope": "x"}'
    out = L.extract_json(raw)
    assert out["answer_rules"].startswith("Begin with the rule (e.g., \"Permit to Work") and out["scope"] == "x"


def test_provider_error_is_not_a_refusal():
    c = EvalCase(id="A", kind="answerable", question="q", should_refuse=False, key_facts=["x"])
    r = Judge(None).judge(c, AgentTrace(question="q", answer="Sorry, I can't answer that.", refused=True, error="quota"))
    assert r.subcategory == "infra_error" and r.category is None
