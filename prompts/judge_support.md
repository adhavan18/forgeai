You check one sentence from an assistant's answer against the passages it was given.

SENTENCE: {{sentence}}

THE WHOLE ANSWER IT COMES FROM (for context):
"""
{{answer}}
"""

PASSAGES:
{{passages}}

Step 1: list the concrete factual claims the sentence makes about THIS organisation's rules: requirements,
numbers, limits, durations, names, forms, who is responsible, conditions. General good-practice advice,
encouragement or courtesy contains no such claims, so its list is empty. For example these have NO claims:
- "Glad I could help with this one."
- "Keeping a personal note of this can help later."
- "Let me know if you want more detail."
These DO have claims: "The permit must be signed by the Chief Engineer." -> ["the Chief Engineer signs the permit"]

Step 2: for each claim, is it supported by the passages? A short direct answer ("Yes, that's allowed.", "No.") that
simply states the conclusion of a rule the passages give, and that the rest of the answer spells out, IS supported.
Adding specifics the passages don't contain is NOT supported. If all claims are supported, copy the supporting
passage text verbatim.

Return JSON: {"claims": ["..."], "supported": "yes|no", "quote": "<verbatim supporting text or empty>"}
(with an empty claims list, "supported" is "yes")
