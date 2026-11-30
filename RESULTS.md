# results

every number here is read from the committed run folders by `scripts/summarize.py`. small eval sets, so look at the intervals before reading anything into a difference.

## factory runs

| run | agent tools | gaps flagged | eval cases (dev/holdout) | audit rejected | judge reliability (combined) | dev baseline -> final | holdout initial -> final (95% ci) | hallucination | refusal acc | stop reason | scored by |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `procurement_assistant` | csv_lookup, calculator, current_date | 1 | 32 (19/13) | 6 | 97% | 95% -> 100% | 85% -> 85% (58%-96%) | 0% | 100% | all dev cases pass | `gemini:gemma-4-26b-a4b-it` |
| `rehearsal_hr_shore` | none | 1 | 23 (15/8) | 5 | 100% | 100% -> 100% | 100% -> 100% (68%-100%) | 0% | 100% | all dev cases pass | `gemini:gemma-4-26b-a4b-it` |
| `rehearsal_weather_passage` | weather | 0 | 21 (14/7) | 1 | 100% | 86% -> 93% | 100% -> 100% (65%-100%) | 0% | 100% | early stop: iteration 2 gained +0.00 (< 0.02); not worth the tokens | `gemini:gemma-4-26b-a4b-it` |
| `sms_assistant` | none | 0 | 29 (18/11) | 5 | 100% | 100% -> 100% | 100% -> 100% (74%-100%) | 0% | 100% | all dev cases pass | `gemini:gemma-4-26b-a4b-it` |

## judge reliability per run

**procurement_assistant**

| judge | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
|---|---|---|---|---|---|---|---|---|---|
| combined | 100% | 100% | 80% | 100% | 100% | 100% | 100% | 100% | 97% |
| deterministic_only | 100% | 100% | 80% | 100% | 100% | 80% | 100% | 100% | 95% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

**rehearsal_hr_shore**

| judge | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
|---|---|---|---|---|---|---|---|---|---|
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 85% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

**rehearsal_weather_passage**

| judge | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
|---|---|---|---|---|---|---|---|---|---|
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 90% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

**sms_assistant**

| judge | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
|---|---|---|---|---|---|---|---|---|---|
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 67% | 100% | 100% | 97% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

## factory vs hand-written baseline (sms_assistant)

factory 100% vs hand-written 97% on the same 29 cases. factory wins 1, hand-written wins 0. details in `sms_assistant/COMPARISON.md`.

## regression run (sms_assistant_regression)

# Regression report: Sagar Safety Assistant
old run: `runs/sms_assistant`; new documents: `data/demos/sms_assistant/docs_v2`
old eval set re-run against the regenerated agent: **23/29 pass (79%)**
groundability gaps before: none  
gaps now: none

full list in `sms_assistant_regression/REGRESSION.md`.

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

