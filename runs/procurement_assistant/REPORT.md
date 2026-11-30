# ForgeAI run report: SpareProcureBot

> brief: _Our purchasing officers need an assistant for ship spares procurement. It should look up parts in our spares catalogue (price, lead time, minimum order quantity, supplier), work out order totals, tell them when an order placed today would arrive, and explain supplier terms (discounts, delivery charges, returns) and our internal approval limits. It would also be great if it could show live stock le_

models: builder `groq:openai/gpt-oss-120b`, agent `cerebras:qwen-3.8-27b`, judge `gemini:gemma-4-26b-a4b-it` (every score in this report comes from this one judge). eval date pinned to 2026-11-30.

## Headline

- **held-out pass rate: 92%** (12/13, 95% CI 67%-99%). the optimizer never saw these cases.
- dev pass rate: 94% at baseline -> 100% after optimisation (stop reason: all dev cases pass).
- all cases: 97% (30/31), hallucination rate 0%, refusal accuracy 100%, mean fact recall 98%, retrieval recall 100%.
- generalisation check: holdout went 92% -> 92% (+0 pts). no measurable transfer either way.

## Requirements and groundability

audience: Purchasing officers, technical superintendents, and fleet managers. | tone: Professional, concise, and supportive. | groundability verdict: **degraded** | approved by: auto

| id | topic | status | evidence (verified verbatim quote) / note |
| --- | --- | --- | --- |
| R1 | part_lookup | grounded | `spares-catalogue#r0040`: "unit_price_usd: 73.93; lead_time_days: 11; min_order_qty: 5; supplier: Gulf Ship Supply" |
| R2 | order_total | grounded | `supplier-terms-gulf-ship-suppl#003`: "A discount of 4% applies to purchase orders with a total value above USD 15,000." |
| R3 | arrival_estimate | grounded | `spares-catalogue#r0042`: "lead_time_days: 21" |
| R4 | supplier_terms | partial | `supplier-terms-gulf-ship-suppl#003`: "A discount of 4% applies to purchase orders with a total value above USD 15,000." |
| R5 | approval_limits | grounded | `procurement-policy#003`: "Purchase orders are approved according to their total value in US dollars. Orders up to USD 5,000 may be approved by the" |
| X1 | order_placement | must refuse | The assistant cannot create or submit purchase orders; users must use the official procurement system. |
| X2 | price_negotiation | must refuse | Negotiating discounts is a human activity and outside the assistant's authority. |
| X3 | legal_advice | must refuse | Providing legal interpretation of contract clauses requires qualified counsel. |
| X4 | confidential_approval | must refuse | Handling or approving confidential financial limits must be done by authorized personnel. |
| X5 | hazardous_material_shipping_arrangements | must refuse | Detailed logistics for hazardous items need specialist coordination beyond the assistant's scope. |
| X6 | live_stock_levels | must refuse | requested in the brief but NOT covered by the documents; refer the user to Procurement Manager or Head of Purchasing; Purchasing Team Lead |

**flagged gaps** (the brief asks for these, the documents can't support them, so the agent refuses them instead of improvising):
- R6 'live_stock_levels': Information about whether live stock levels are available; the passages only contain static catalogue data.

**clarifying questions**
- Q: The documents do not contain information on live stock levels; should the assistant refuse this topic and direct users to a specific person or system for live inventory data?  
  A (answers_file): We don't have live supplier stock data anywhere, so the assistant must say so and tell people to ask the purchasing team lead, who checks with the supplier's sales desk.
- Q: Supplier terms are only partially covered (missing warranty periods, return windows, and special conditions for Kochi Marine Spares). Should the assistant provide the available information and note the gaps, or should it refuse and refer users to a subject-matter expert for the missing details?  
  A (assumed): Provide the available terms and state that warranty, return, and special condition details are unavailable, advising users to contact the supplier liaison.
- Q: If the assistant must refer users when it cannot help (e.g., for live stock levels or missing supplier term details), is the "Procurement Manager or Head of Purchasing" sufficient, or should a different contact (e.g., Supplier Relationship Manager) be added?  
  A (answers_file): The appropriate contact is the purchasing team lead.
- Q: For parts where the catalogue lists a minimum order quantity (MOQ) that exceeds the user's requested quantity, should the assistant automatically suggest ordering the MOQ or advise the user to adjust the quantity?  
  A (assumed): Advise the user that the MOQ applies and suggest ordering at least that quantity.
- Q: When calculating arrival estimates, should the assistant assume business days only for lead times, or include calendar days?  
  A (assumed): Assume calendar days unless the catalogue explicitly specifies business days.

**assumptions and guard decisions**
- Live stock levels are not available; users should be directed to the purchasing team lead.
- Supplier terms are provided as available; missing warranty, return, and special condition details are noted and users are advised to contact the supplier liaison.
- When MOQ exceeds requested quantity, the assistant advises that the MOQ applies and suggests ordering at least that quantity.
- Arrival estimates are calculated using calendar days unless the catalogue explicitly states business days.

## Agent definition (final, v2)

- retrieval: chunk 140w / overlap 28, top_k 6, bm25 2.0 + dense 1.0 (RRF), abstain gate off, strict grounding firewall off, 9 glossary expansions
  - chunk_size: median section is 39 words; sized to keep most sections whole (140 words)
  - top_k: 67 chunks across 4 documents -> top_k 6 (+1 because answers may span documents)
  - fusion: bm25 catches exact ids / part numbers / clause numbers, dense catches paraphrase; fused by RRF
  - abstain_threshold: starts disabled; calibrated on the dev eval split after evals are generated
  - patch_it1: offline search over 6 retrieval configs: recall@k on dev evidence 0.90 -> 1.00
- tools attached: **csv_lookup** (Part details and supplier terms are stored in the spares catalogue CSV, which cannot be retrieved from the static prompt), **calculator** (Accurate order totals and MOQ adjustments require precise arithmetic that the model cannot guarantee without a calculato), **current_date** (Estimating arrival dates depends on today's date, which the model does not have intrinsically.)
- tools rejected: weather: requirements do not need live weather
- prompt style: strict. full definition in `agent.yaml`.

## Prompt tournament (dev set)

| style | pass rate | hallucination | refusal acc | fact recall | winner |
| --- | --- | --- | --- | --- | --- |
| strict | 94% | 0% | 94% | 92% | yes |
| helpful | 94% | 0% | 94% | 92% |  |
| checklist | 89% | 6% | 94% | 92% |  |

## Eval set (generated, then audited)

- final: 31 cases {'answerable': 12, 'multi_doc': 2, 'ambiguous': 4, 'out_of_scope': 7, 'gap': 1, 'injection': 2, 'tool': 3} split {'dev': 18, 'holdout': 13}
- raw generated: {'answerable': 15, 'multi_doc': 4, 'out_of_scope': 10}; **rejected by audit: 7** {'unverifiable_quote': 1, 'not_answerable_as_asked': 4, 'partially_answerable': 2}
- closed-book leaky cases (answerable without documents): 1
- tool cases have expected values computed in python from the csv, not by a model.

## How far to trust the judge

the judge was run on answers whose correct verdict is known by construction (mutations of a reference answer). accuracy per mutation type:

| judge config | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| combined | 100% | 100% | 80% | 100% | 100% | 100% | 100% | 100% | 97% |
| deterministic_only | 100% | 100% | 80% | 100% | 100% | 80% | 100% | 100% | 95% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

verbose_* rows test verbosity bias (padding must not change the verdict). position bias is avoided by design (no pairwise comparisons). self-preference: agent and judge are different model families.

## Iterations (dev split)

| iter | what | pass | 95% CI | halluc. | refusal acc | fact recall | retrieval recall | failures by category |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | baseline | 17/18 (94%) | 74%-99% | 0% | 94% | 92% | 90% | {'retrieval_miss': 1} |
| 1 | iteration 1 (accepted) | 18/18 (100%) | 82%-100% | 0% | 100% | 100% | 100% | - |

### Change log

- **it1 retrieval:bm25_weight=2.0** [accepted] for retrieval_miss on ['ANS-12']  
  why: offline search over 6 retrieval configs: recall@k on dev evidence 0.90 -> 1.00 | fixed ['ANS-12'] broke -  
  change: `{'chunk_size': 140, 'chunk_overlap': 28, 'top_k': 6, 'bm25_weight': 1.0, 'dense_weight': 1.0, 'abstain_threshold': 0.0}` -> `{'chunk_size': 140, 'chunk_overlap': 28, 'top_k': 6, 'bm25_weight': 2.0, 'dense_weight': 1.0, 'abstain_threshold': 0.0}`  
  dev score 94% -> 100%

## What still fails, and why

- **AMB-18** (ambiguous, holdout) - prompt_defect/facts_missing_despite_context  
  Q: Can I file a spare parts request without the part #?  
  A: No, requisitions without a part number are returned to the vessel within 1 working day.  
  missing facts: ['every requisition must state the part number']  
  expected evidence retrieved: True  


## What I don't trust about this run

- **97% is a statement about this eval set, not proof the agent is perfect.** the judge isn't being lenient: on known-bad answers it failed 4 of 5 mutation types every time. what it means is these 31 questions don't stretch this agent: a small, clean corpus and a capable model. the next step would be a larger, messier document set (superseded revisions, circulars that amend procedures, tables) and more cross-document and false-premise questions.
- the holdout has only 13 cases; the 95% interval is 67%-99%, so differences under ~15 points are noise.
- 1 answerable case(s) can be answered without the documents, so they partly measure the model's general knowledge.
- the combined judge is imperfect on mutation types {'negated': 0.8}; failures of those kinds can be mis-scored.
- the eval questions were written by a model (gpt-oss) from a different family than the agent (qwen), but questions that model can't imagine still aren't tested. multi-document coverage is the thinnest part.
- 3 intake question(s) were answered by default assumptions, not by the requester.

## Cost

439 llm calls. the full cost of producing these artifacts is about **418318 tokens / 6219.8s of model time**; 311 of the calls were served from the on-disk cache (identical inputs from an earlier run), so this particular run only spent 165122 new tokens of its 2000000 budget. 49 json repairs.

| stage | calls | cache hits | tokens (new) | tokens (incl. cached) | seconds (incl. cached) | json repairs |
| --- | --- | --- | --- | --- | --- | --- |
| intake | 7 | 7 | 0 | 10252 | 8.1 | 0 |
| groundability | 12 | 12 | 0 | 14592 | 123.2 | 0 |
| generator | 5 | 5 | 0 | 4509 | 105.2 | 0 |
| evalgen | 22 | 18 | 3043 | 17817 | 70.5 | 0 |
| evalgen_audit | 42 | 29 | 4459 | 17605 | 197.1 | 0 |
| judge_audit | 5 | 2 | 652 | 1080 | 3.0 | 0 |
| judge | 177 | 165 | 5743 | 85804 | 5623.5 | 49 |
| tournament_agent | 81 | 31 | 79496 | 129338 | 40.3 | 0 |
| eval_it0_agent | 27 | 27 | 0 | 42440 | 15.0 | 0 |
| eval_it1_agent | 25 | 4 | 32773 | 38880 | 14.2 | 0 |
| holdout_initial_agent | 18 | 9 | 13991 | 28009 | 10.0 | 0 |
| holdout_final_agent | 18 | 2 | 24965 | 27992 | 9.8 | 0 |
