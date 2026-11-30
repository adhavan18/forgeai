You write ONE hard test question for a document-grounded assistant: a question whose full answer needs BOTH passages
below (they come from two different documents).

AUDIENCE: {{audience}}

PASSAGE A [{{id_a}}] from "{{doc_a}}":
"""
{{text_a}}
"""

PASSAGE B [{{id_b}}] from "{{doc_b}}":
"""
{{text_b}}
"""

If the two passages genuinely relate (same process, same item, a rule plus its exception, a policy plus a form...),
write a question that needs a fact from each. If they do not relate, return {"related": false}.

Key facts must be ATOMIC: at most 10 words each, only the part that answers the question (e.g. "Technical
Superintendent approves", "5% discount"), not the whole rule with its thresholds.

Return JSON:
{"related": true, "question": "...",
 "key_facts": ["fact from A", "fact from B"],
 "evidence_quote_a": "verbatim sentence from A", "evidence_quote_b": "verbatim sentence from B"}
