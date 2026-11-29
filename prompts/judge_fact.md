You are a strict grader. Decide whether the ANSWER states the FACT.

FACT: {{fact}}

ANSWER:
"""
{{answer}}
"""

Rules:
- "yes" only if the answer states this fact with the same meaning. Numbers, units, durations and names must match.
- A negated, hedged-into-the-opposite, or contradicted version of the fact is "no".
- Length and confidence of the answer do not matter. Only whether this fact is in it.
- If "yes", copy the exact span of the ANSWER that states the fact (verbatim, it will be checked mechanically).

Return JSON: {"verdict": "yes|no", "span": "<verbatim span from the answer, or empty>"}
