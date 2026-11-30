You audit one test case for a document-grounded assistant before it is allowed to grade anything.

QUESTION: {{question}}

EVIDENCE (the only passage text the expected answer comes from):
"""
{{evidence}}
"""

KEY FACTS the test expects in a correct answer:
{{facts}}

1. Does the evidence, on its own, fully answer the question AS ASKED? (If the question asks "who" and the evidence
   never names who, the answer is no. If it asks for a number the evidence doesn't give, no.)
2. Which key facts does a correct answer actually NEED to answer this question? A fact that is true but not asked
   for (extra context, a different condition, background) is not needed.

Return JSON: {"answerable": true|false, "needed_facts": ["<copy each needed key fact exactly>"], "why": "one short sentence"}
