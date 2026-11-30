You write ONE test question for a document-grounded assistant whose full answer needs BOTH passages below
(they come from two different documents in the same organisation's knowledge base).

AUDIENCE: {{audience}}

PASSAGE A [{{id_a}}] from "{{doc_a}}":
"""
{{text_a}}
"""

PASSAGE B [{{id_b}}] from "{{doc_b}}":
"""
{{text_b}}
"""

Best: a question where the passages connect logically (the same process, a rule plus its exception, a policy plus a
form, something that triggers something else). If there is no logical link, write a PRACTICAL question a real user
could ask that needs one specific fact from each passage (e.g. "what are the two deadlines when X and Y happen?",
"who approves X, and who approves Y?"). Only return {"related": false} if the passages share nothing a user of this
organisation would ever ask about together.

Key facts must be ATOMIC: at most 10 words each, only the part that answers the question (e.g. "Technical
Superintendent approves", "within 24 hours"), not the whole rule with its thresholds.

Return JSON:
{"related": true, "question": "...",
 "key_facts": ["fact from A", "fact from B"],
 "evidence_quote_a": "verbatim sentence from A", "evidence_quote_b": "verbatim sentence from B"}
