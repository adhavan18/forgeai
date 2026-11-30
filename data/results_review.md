## my read of every remaining failure

the factory's judge decides pass or fail. i went through every case it failed in the four committed runs by hand, because a score is only worth what its failures are worth. there are four, plus the one case where the factory and my hand-written agent disagree.

| run | case | judge said | my read |
|---|---|---|---|
| procurement | MUL-13: "who must approve a $12,000 purchase order to qualify for the 5% discount?" | missing "5% discount applies" | **borderline, i'd pass it.** the agent answered the question that was asked (the technical superintendent). the question already assumes the 5% discount, so asking the answer to restate it is strict |
| procurement | AMB-19: "can i file a spare parts request without the part #?" | missing "every requisition must state the part number" | **borderline, i'd pass it.** "no, requisitions without a part number are returned to the vessel within 1 working day" implies the rule without stating it. a stricter grader isn't wrong, though |
| weather rehearsal | AMB-07: "heard pilot boarding stops above 40 kts. forecast says 35 kts, so will the pilot still come aboard?" | missing both facts | **a real failure.** this is a false-premise question. the documents say boarding may be suspended above 30 knots, so a 35-knot forecast is exactly the case to warn about. the agent only said to contact the agent 24 hours ahead |
| sms comparison | MUL-16: hand-written agent marked down | missing "reported on form SMS-F-07 within 24 hours" | **a grading artifact.** the hand-written agent said "a drug and alcohol test" and "within 24 hours", which is right. the expected fact also bundled the form number, which the question didn't ask for. so the factory and my hand-written agent are effectively tied on this eval set |

what i take from it:

- of 4 judged failures, 1 is a real agent miss and 2 are borderline grading calls where i'd side with the agent. the judge leans strict, not lenient, which is the safer direction, and the mutation test agrees (it fails every known-bad answer type)
- the remaining weakness is in the eval set, not the agent: expected facts that bundle more than the question asks. the answerability audit removes most of these (it threw out 4 to 5 per run), but not all
- the real miss is a false-premise question. those are the hardest kind and the most realistic, which is why i added them
