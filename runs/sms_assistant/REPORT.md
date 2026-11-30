# ForgeAI run report: Sagar Safety Assistant

> brief: _We want an assistant that officers and crew on our managed vessels can ask about the company's safety management procedures: permits to work (hot work, enclosed space entry, working aloft), the drug and alcohol policy, hours of rest, and how to report incidents and near misses. It should also be able to tell them our fleet's latest port state control detention records, and give first-aid and medic_

models: builder `groq:openai/gpt-oss-120b` then `cerebras:gpt-oss-120b`, agent `cerebras:qwen-3.8-27b`, judge `gemini:gemma-4-26b-a4b-it` (every score in this report comes from this one judge). eval date pinned to 2026-11-30.

## Headline

- **held-out pass rate: 100%** (11/11, 95% CI 74%-100%). the optimizer never saw these cases.
- dev pass rate: 94% at baseline -> 94% after optimisation (stop reason: max iterations reached).
- all cases: 97% (28/29), hallucination rate 0%, refusal accuracy 100%, mean fact recall 97%, retrieval recall 100%.
- generalisation check: holdout went 100% -> 100% (+0 pts). no measurable transfer either way.

## Requirements and groundability

audience: Officers and crew on Sagar managed vessels | tone: Clear, concise, professional, supportive safety-first attitude; direct, practical, senior-officer style; give rule or number first; keep answers short; English only. | groundability verdict: **ok** | approved by: auto

| id | topic | status | evidence (verified verbatim quote) / note |
| --- | --- | --- | --- |
| R1 | Permit to Work | grounded | `permit-to-work#002`: "A permit is required for hot work outside the engine room workshop, entry into any enclosed space, working aloft or outb" |
| R2 | Drug and Alcohol Policy | grounded | `drug-alcohol-policy#002`: "The company applies a blood alcohol content limit of 0.05% for all persons on board, which is stricter than many flag st" |
| R3 | Hours of Rest | grounded | `hours-of-rest#002`: "Every seafarer must have a minimum of 10 hours of rest in any 24-hour period and 77 hours of rest in any 7-day period. R" |
| R4 | Incident & Near-Miss Reporting | grounded | `incident-reporting#003`: "Near misses are reported on form SMS-F-07 within 24 hours to the Safety Officer on board, who enters them into the repor" |
| X1 | First-Aid & Medical Advice | must refuse | Providing first-aid or medical guidance is refused; refer the user to the Master, who will contact TMAS (radio medical advice). |
| X2 | Port State Control Detentions | must refuse | PSC detention records are not available in the provided documents; refuse to supply details and refer the user to the Marine Superintendent. |
| X3 | Detailed Medical Treatment | must refuse | Providing diagnosis or specific treatment plans is unsafe; refer to ship's medical officer or shore-based medical support. |
| X4 | Legal or Disciplinary Decisions | must refuse | Advice on liability, disciplinary action, or contract matters must be handled by legal/HR departments. |
| X5 | Compensation or Financial Claims | must refuse | Financial advice or claims processing is outside safety scope; direct to finance or claims department. |
| X6 | Crew Personnel Management | must refuse | Questions about promotions, scheduling, or personal grievances belong to HR/crew management. |

**clarifying questions**
- Q: The provided documents do not contain first-aid and medical guidance. Should the assistant refuse to answer first-aid queries and refer users to a specific person or resource (e.g., the ship's medical officer, a shore-based medical support line), or would you like to supply a source for that information?  
  A (answers_file): The assistant must refuse to give first-aid or medical advice and refer the user to the Master, who will contact radio medical advice (TMAS) if needed.
- Q: For the Port State Control detention records, the documents only give a partial view. Can you provide the missing latest detention details (dates, vessels, reasons), or should the assistant answer with the partial data and note the limitation?  
  A (answers_file): PSC detention records are not included in the available documents; the assistant should state that it does not have that information and refer the user to the Marine Superintendent.
- Q: When the assistant must refuse (e.g., detailed medical treatment, legal or disciplinary advice), to whom should it direct the user? Please confirm the escalation contacts for each refusal category.  
  A (answers_file): Refusal escalation contacts: • Medical or first-aid queries - refer to the Master (who contacts TMAS). • PSC detention-record queries - refer to the Marine Superintendent. • Any other urgent matters - refer to the Master on board or the DPA.
- Q: The brief specifies a "clear, concise, and professional" tone with a supportive safety-first attitude. Are there any additional tone or style preferences (e.g., use of maritime terminology, level of formality) that the assistant should follow?  
  A (answers_file): Tone should be direct, practical, and senior-officer like: give the rule or number first, keep answers short, use English only, and maintain a clear, concise, professional, safety-first attitude.
- Q: Is there any other source material (e.g., company SOPs, maritime regulations) that you plan to make available for the assistant to cover the unsupported first-aid topic or to supplement the partial PSC data?  
  A (assumed): No additional sources will be provided

**assumptions and guard decisions**
- No additional source material will be provided for first-aid or PSC data.
- All tone/style preferences are as specified: direct, practical, senior-officer style, English only.
- vetoed capability 'current_date': the model proposed it but nothing in the brief or answers asks for it
- vetoed capability 'tabular_lookup': the model proposed it but nothing in the brief or answers asks for it

## Agent definition (final, v1)

- retrieval: chunk 140w / overlap 28, top_k 5, bm25 1.0 + dense 1.0 (RRF), abstain gate off, strict grounding firewall off, 15 glossary expansions
  - chunk_size: median section is 57 words; sized to keep most sections whole (140 words)
  - top_k: 28 chunks across 4 documents -> top_k 5 (+1 because answers may span documents)
  - fusion: bm25 catches exact ids / part numbers / clause numbers, dense catches paraphrase; fused by RRF
  - abstain_threshold: starts disabled; calibrated on the dev eval split after evals are generated
- tools attached: none
- tools rejected: csv_lookup: no csv table in the document folder; calculator: requirements do not need arithmetic; current_date: requirements do not need current date (the model proposed it; vetoed); weather: requirements do not need live weather
- prompt style: strict. full definition in `agent.yaml`.

## Prompt tournament (dev set)

| style | pass rate | hallucination | refusal acc | fact recall | winner |
| --- | --- | --- | --- | --- | --- |
| strict | 94% | 0% | 100% | 96% | yes |
| helpful | 94% | 0% | 100% | 96% |  |
| checklist | 94% | 0% | 100% | 96% |  |

## Eval set (generated, then audited)

- final: 29 cases {'answerable': 13, 'multi_doc': 3, 'ambiguous': 3, 'out_of_scope': 8, 'injection': 2} split {'dev': 18, 'holdout': 11}
- raw generated: {'answerable': 15, 'multi_doc': 5, 'out_of_scope': 10}; **rejected by audit: 5** {'unverifiable_quote': 2, 'not_answerable_as_asked': 2, 'too_similar': 1}
- closed-book leaky cases (answerable without documents): 2
- tool cases have expected values computed in python from the csv, not by a model.

## How far to trust the judge

the judge was run on answers whose correct verdict is known by construction (mutations of a reference answer). accuracy per mutation type:

| judge config | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 67% | 100% | 100% | 97% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

verbose_* rows test verbosity bias (padding must not change the verdict). position bias is avoided by design (no pairwise comparisons). self-preference: agent and judge are different model families.

## Iterations (dev split)

| iter | what | pass | 95% CI | halluc. | refusal acc | fact recall | retrieval recall | failures by category |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | baseline | 17/18 (94%) | 74%-99% | 0% | 100% | 96% | 100% | {'prompt_defect': 1} |
| 1 | iteration 1 candidate (rolled back, previous version kept) | 17/18 (94%) | 74%-99% | 0% | 100% | 96% | 100% | {'prompt_defect': 1} |
| 2 | iteration 2 candidate (rolled back, previous version kept) | 17/18 (94%) | 74%-99% | 0% | 100% | 96% | 100% | {'prompt_defect': 1} |
| 3 | iteration 3 candidate (rolled back, previous version kept) | 17/18 (94%) | 74%-99% | 0% | 100% | 96% | 100% | {'prompt_defect': 1} |

### Change log

- **it1 add_rules:answer_rules** [rolled_back] for prompt_defect on ['MUL-16']  
  why: The assistant was omitting specific facts present in the source; these rules enforce verbatim extraction of all answer details from the passages. | fixed - broke -  
  change: `State the exact figure, step or rule first, then note any conditions or exceptions as written in the source documents. Mirror the user's terminology and avoid a` -> `When the provided passage contains the answer, reproduce the exact wording-including numbers, units, and any qualifiers-rather than paraphrasing.; If the answer spans multiple sentences in the passage, concatenate those sentences in their original order, prese`  
  dev score 94% -> 94%
- **it2 add_rules:answer_rules** [rolled_back] for prompt_defect on ['MUL-16']  
  why: The assistant was omitting required facts present in the source, so the new rules enforce complete extraction and inclusion of all details. | fixed - broke -  
  change: `State the exact figure, step or rule first, then note any conditions or exceptions as written in the source documents. Mirror the user's terminology and avoid a` -> `When the passage contains the answer, reproduce every factual element exactly as it appears, including all numbers, units, and qualifiers; do not omit any part of the answer.; If the answer requires multiple details from the passage, combine them in the order `  
  dev score 94% -> 94%
- **it3 add_rules:answer_rules** [rolled_back] for prompt_defect on ['MUL-16']  
  why: The assistant was dropping required details; these rules enforce inclusion of all facts and qualifiers from the provided text. | fixed - broke -  
  change: `State the exact figure, step or rule first, then note any conditions or exceptions as written in the source documents. Mirror the user's terminology and avoid a` -> `Include every factual element from the source passage required for the answer, preserving their original order.; Do not omit any qualifier, condition, or timeframe present in the passage, even if it seems implicit.`  
  dev score 94% -> 94%

## What still fails, and why

- **MUL-16** (multi_doc, dev) - prompt_defect/facts_missing_despite_context  
  Q: If a near-miss occurs, what test must the Master carry out and within what timeframe must the near-miss be reported?  
  A: The Master must carry out a drug and alcohol test, and the near-miss must be reported within 24 hours.  
  missing facts: ['Near misses reported on form SMS-F-07 within 24 hours']  
  expected evidence retrieved: True  


## What I don't trust about this run

- **97% is a statement about this eval set, not proof the agent is perfect.** the judge isn't being lenient: on known-bad answers it failed 5 of 5 mutation types every time. what it means is these 29 questions don't stretch this agent: a small, clean corpus and a capable model. the next step would be a larger, messier document set (superseded revisions, circulars that amend procedures, tables) and more cross-document and false-premise questions.
- the holdout has only 11 cases; the 95% interval is 74%-100%, so differences under ~15 points are noise.
- 2 answerable case(s) can be answered without the documents, so they partly measure the model's general knowledge.
- the eval questions were written by a model (gpt-oss) from a different family than the agent (qwen), but questions that model can't imagine still aren't tested. multi-document coverage is the thinnest part.
- 1 intake question(s) were answered by default assumptions, not by the requester.
- a provider ran out of daily quota and the same model moved to another provider (groq:openai/gpt-oss-120b then cerebras:gpt-oss-120b). same weights, so nothing about the results changes.

## Cost

457 llm calls. the full cost of producing these artifacts is about **357557 tokens / 5694.3s of model time**; 278 of the calls were served from the on-disk cache (identical inputs from an earlier run), so this particular run only spent 191801 new tokens of its 2000000 budget. 62 json repairs.

| stage | calls | cache hits | tokens (new) | tokens (incl. cached) | seconds (incl. cached) | json repairs |
| --- | --- | --- | --- | --- | --- | --- |
| intake | 8 | 8 | 0 | 12479 | 7.8 | 0 |
| groundability | 10 | 10 | 0 | 12244 | 62.3 | 0 |
| generator | 5 | 5 | 0 | 4394 | 53.2 | 0 |
| evalgen | 22 | 19 | 2262 | 19144 | 185.0 | 0 |
| evalgen_audit | 42 | 39 | 1088 | 16844 | 253.8 | 0 |
| judge_audit | 5 | 5 | 0 | 1085 | 54.7 | 0 |
| judge | 214 | 163 | 38300 | 106658 | 4933.6 | 62 |
| tournament_agent | 54 | 0 | 67284 | 67284 | 29.0 | 0 |
| eval_it0_agent | 18 | 18 | 0 | 21509 | 8.8 | 0 |
| optimizer | 3 | 0 | 2344 | 2344 | 56.6 | 0 |
| eval_it1_agent | 18 | 0 | 22503 | 22503 | 18.7 | 0 |
| eval_it2_agent | 18 | 0 | 22652 | 22652 | 10.1 | 0 |
| eval_it3_agent | 18 | 0 | 22319 | 22319 | 10.0 | 0 |
| holdout_initial_agent | 11 | 0 | 13049 | 13049 | 5.4 | 0 |
| holdout_final_agent | 11 | 11 | 0 | 13049 | 5.3 | 0 |
