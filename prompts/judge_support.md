You check one sentence from an assistant's answer against the passages it was given.

SENTENCE: {{sentence}}

PASSAGES:
{{passages}}

Step 1: does the sentence make a SPECIFIC factual claim? Specific means it states a rule, requirement, number,
limit, duration, name, form, responsibility or condition. Generic advice or courtesy ("read the procedure
carefully", "ask your supervisor if unsure", "let me know if you need more help") is NOT a specific claim.

Step 2: if it makes specific claims, are ALL of them supported by the passages? A claim that adds specifics not in
the passages is not supported. If supported, copy the passage text that supports it verbatim.

Return JSON: {"specific_claim": true|false, "supported": "yes|no", "quote": "<verbatim supporting text or empty>"}
