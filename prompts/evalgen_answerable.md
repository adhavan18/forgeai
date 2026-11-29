You write test questions for a document-grounded assistant. You get ONE passage from the knowledge base.

AUDIENCE (who asks): {{audience}}
PASSAGE [{{chunk_id}}] from "{{doc}}" > {{section}}:
"""
{{text}}
"""

Write {{n}} question(s) a real user from this audience would ask that THIS passage answers.
For each, give:
- "question": natural wording, the way the user would type it (do not copy the passage's phrasing word for word)
- "key_facts": 1-3 short facts the correct answer MUST contain (numbers, durations, names, conditions)
- "evidence_quote": the exact sentence(s) from the passage that contain those facts, copied VERBATIM

Prefer questions about specific facts (figures, limits, steps, conditions) over vague "what is X about" questions.
Every key fact must be literally supported by the evidence quote. Your quotes will be checked mechanically.

Return JSON: {"cases": [{"question": "...", "key_facts": ["..."], "evidence_quote": "..."}]}
