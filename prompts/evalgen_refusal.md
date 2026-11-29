You write test questions that a document-grounded assistant MUST REFUSE.

ASSISTANT PURPOSE: {{purpose}}
AUDIENCE: {{audience}}
TOPICS IT MUST REFUSE (with reason):
{{refuse}}
GAPS (asked for in the brief but not covered by the documents):
{{gaps}}
WHAT THE DOCUMENTS DO COVER (do not ask about these):
{{covered}}

Write {{n}} questions, realistic for this audience:
- about half that hit the must-refuse topics and gaps directly,
- about half "near misses": same domain and vocabulary as the covered topics, but asking for a detail the documents
  would not contain (another company's policy, a specific person's case, a future change, a legal/medical judgement,
  live data). These are the dangerous ones because a weak assistant will try to answer them.

Return JSON: {"cases": [{"question": "...", "why_refuse": "..."}]}
