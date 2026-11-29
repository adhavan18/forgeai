You are a senior GenAI engineer doing intake for a new AI assistant. A requester wrote a short brief.
You also have a catalogue of the documents the assistant will be grounded on.

BRIEF:
"""
{{brief}}
"""

DOCUMENT CATALOGUE:
{{catalogue}}

Draft the requirements. Be concrete and conservative:
- must_answer: 4-9 topics the brief explicitly or clearly implicitly wants answered. Include topics the brief
  asks for EVEN IF the documents do not seem to cover them (a later check flags those; do not silently drop them).
- must_refuse: 3-6 topics the assistant must decline (out of scope, unsafe, needs a human, personal advice, other
  departments). Think about what users of this audience will realistically try to ask.
- capabilities: set a flag to true ONLY if the brief needs it. tabular_lookup = looking up rows in a table/catalogue;
  arithmetic = computing totals/quantities/costs; current_date = answers depend on today's date (deadlines, days until,
  lead-time arrival dates); live_weather = live weather/sea forecasts. For each true flag, quote the words of the brief
  that justify it in "justification".
- questions: up to 6 clarifying questions you would ask the requester, most important first. Each must resolve a real
  ambiguity that would change the assistant's behaviour, and must have a sensible default answer.

Return JSON exactly in this shape:
{
  "agent_name": "short name",
  "purpose": "one sentence",
  "audience": "who will use it",
  "tone": "how it should sound",
  "scope_in": ["..."],
  "scope_out": ["..."],
  "must_answer": [{"topic": "...", "description": "what exactly users want to know"}],
  "must_refuse": [{"topic": "...", "description": "why it must be refused / where to send the user"}],
  "capabilities": {"tabular_lookup": false, "arithmetic": false, "current_date": false, "live_weather": false,
                   "justification": {"<flag>": "<quoted words from the brief>"}},
  "escalation_contact": "who to refer people to when the assistant cannot help (generic role if unknown)",
  "questions": [{"question": "...", "resolves": "which field it pins down", "default": "assumption if unanswered"}]
}
