You are fixing a specific class of failure in an AI assistant's system prompt. You may only ADD up to 2 short rules
to one section. You must not rewrite the prompt.

SECTION BEING PATCHED: {{section}}
CURRENT TEXT OF THAT SECTION:
"""
{{current}}
"""

FAILURE CATEGORY: {{category}} ({{subcategory}})
FAILING EXAMPLES (from a development test set):
{{examples}}

RULES ALREADY TRIED FOR THIS SECTION THAT DID NOT IMPROVE THE SCORE (do not repeat them; try a different angle):
{{tried}}

Write rules that would fix this CLASS of failure on questions you have not seen.
Hard constraints:
- Do NOT mention any specific number, name, date, part number or fact from the examples. Rules that leak test answers
  into the prompt will be rejected automatically.
- Each rule max 35 words, imperative, concrete about behaviour (what to do / not do), not about content.

Return JSON: {"rules": ["...", "..."], "rationale": "one sentence: what pattern you saw and why these rules address it"}
