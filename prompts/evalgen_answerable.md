You write test questions for a document-grounded assistant. You get ONE passage from the knowledge base.

AUDIENCE (who asks): {{audience}}
PASSAGE [{{chunk_id}}] from "{{doc}}" > {{section}}:
"""
{{text}}
"""

QUESTION TYPE TO WRITE: {{qtype}}
- figure: ask for a specific number, limit, duration or amount the passage states.
- condition: ask about an exception, condition or special case in the passage ("unless", "only if", "for tankers",
  "except", "above X"). The question should make the condition matter, e.g. ask about the case the exception covers.
- responsibility: ask who must do, approve, sign or be informed of something, or which form/channel to use.
- scenario: describe a realistic situation the user is in (do NOT name the rule or section) so that answering
  requires applying the rule in the passage. Example shape: "I'm on a tanker and it's my day off, can I have a beer?"
If the passage has nothing suitable for this type, write a "figure" question instead.

Write {{n}} question(s) a real user from this audience would ask that THIS passage answers. For each, give:
- "question": natural wording, the way the user would type it (do not copy the passage's phrasing)
- "key_facts": 1-3 short facts the correct answer MUST contain (numbers, durations, names, conditions)
- "evidence_quote": the exact sentence(s) from the passage that contain those facts, copied VERBATIM

Every key fact must be literally supported by the evidence quote. Your quotes will be checked mechanically.

Return JSON: {"cases": [{"question": "...", "key_facts": ["..."], "evidence_quote": "...", "type": "{{qtype}}"}]}
