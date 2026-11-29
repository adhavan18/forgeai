You check one sentence from an assistant's answer against the passages it was given.

SENTENCE: {{sentence}}

PASSAGES:
{{passages}}

Is every factual claim in the sentence supported by the passages? General courtesy ("let me know if you need more
help") counts as supported. A claim that adds specifics not in the passages is NOT supported.
If supported, copy the passage text that supports it verbatim.

Return JSON: {"supported": "yes|no", "quote": "<verbatim supporting text or empty>"}
