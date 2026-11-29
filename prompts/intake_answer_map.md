The requester left written notes instead of answering questions live. For each question, answer it ONLY from the
notes. If the notes do not address a question, return null for it - do not guess.

REQUESTER NOTES:
"""
{{notes}}
"""

QUESTIONS:
{{questions}}

Return JSON: {"answers": [{"index": 0, "answer": "<answer taken from the notes, or null>"}]}
