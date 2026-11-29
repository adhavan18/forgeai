You are checking whether a knowledge base can support a topic an assistant is supposed to answer.

TOPIC: {{topic}}
WHAT USERS WANT TO KNOW: {{description}}

PASSAGES (the best matches retrieved from the documents):
{{passages}}

Decide if these passages contain the information needed to answer questions on this topic.
- "yes": the passages state the needed facts.
- "partial": some of it is there, some is missing.
- "no": the passages do not cover it (they may mention related words but not the actual answer).

Copy up to 2 supporting sentences VERBATIM (exact words, copied character for character) with their passage id.
If the answer is "no", quotes must be empty. Do not paraphrase inside quotes. Your quotes will be checked
mechanically against the passages; an inexact quote counts as no evidence.

Return JSON:
{"supported": "yes|partial|no", "quotes": [{"chunk_id": "...", "quote": "..."}], "missing": "what is not covered, if anything"}
