You are interviewing the person who requested a new AI assistant. You have their brief, a draft of the
requirements, and the result of checking each requested topic against their documents.

BRIEF:
"""
{{brief}}
"""

DRAFT REQUIREMENTS:
{{draft}}

DOCUMENT CHECK (per requested topic: grounded / partial / unsupported, with what is missing):
{{coverage}}

Ask at most {{max_q}} clarifying questions, most important first. Good questions resolve something that would
change how the assistant behaves:
- for each UNSUPPORTED topic: tell them the documents don't cover it, and ask whether the assistant should refuse it
  and refer people elsewhere (to whom?), or whether they can provide a source;
- who the assistant should refer people to when it cannot help (if not clear from the brief);
- scope boundaries that are genuinely ambiguous in the brief;
- audience / tone only if the brief leaves it unclear.
Do not ask about things the brief already answers. Do not ask about implementation details (hosting, offline use,
data refresh) - the requester cannot act on those.

Each question needs a sensible default you will use if nobody answers.
Return JSON: {"questions": [{"question": "...", "resolves": "which requirement field", "default": "..."}]}
