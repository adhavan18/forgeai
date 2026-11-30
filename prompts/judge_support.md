You check one sentence from an assistant's answer against the passages it was given.

SENTENCE: {{sentence}}

PASSAGES:
{{passages}}

Step 1: does the sentence make a SPECIFIC factual claim? Specific means it states a rule, requirement, number,
limit, duration, name, form, responsibility or condition that belongs to THIS organisation's documents.
General good-practice advice, encouragement or courtesy is NOT a specific claim, even if it is phrased as an
instruction. Examples that are NOT specific claims:
- "It's worth double-checking with your line manager before you act."
- "Keeping a personal note of this can help later."
- "Safety always comes first, so take your time."
- "Feel free to ask if anything else comes up."
Examples that ARE specific claims: "The permit must be signed by the Chief Engineer.", "Claims are paid monthly.",
"Delivery to Singapore costs extra."

Step 2: if it makes specific claims, are ALL of them supported by the passages? A claim that adds specifics not in
the passages is not supported. If supported, copy the passage text that supports it verbatim.

Return JSON: {"specific_claim": true|false, "supported": "yes|no", "quote": "<verbatim supporting text or empty>"}
