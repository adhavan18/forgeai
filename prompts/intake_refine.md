You drafted requirements for an AI assistant and asked the requester clarifying questions.
Update the draft using the answers. Answers marked "assumed" are your own defaults: apply them, and they will be
listed as assumptions.

DRAFT:
{{draft}}

QUESTIONS AND ANSWERS:
{{qa}}

Rules:
- Change only what the answers affect. Keep topic wording stable otherwise.
- If an answer adds a topic, add it. If an answer says something is out of scope, move it to must_refuse.
- Capability flags may only be true if the brief or an answer actually needs them.

- If an answer says a topic the documents do not cover should be refused or referred elsewhere, keep it in
  must_answer anyway (a later check moves it) but put the referral target into escalation_contact if given.

Return the full updated JSON in the same shape as the draft, plus
"assumptions": ["one line per assumed answer, phrased as a decision"].
