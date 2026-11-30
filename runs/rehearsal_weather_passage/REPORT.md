# ForgeAI run report: HeavyWeatherAssistant

> brief: _Deck officers want an assistant that explains our heavy weather and passage planning guidance, and that can check the live wind and weather forecast for the next port of call so they can decide if heavy weather precautions are needed._

models: builder `groq:openai/gpt-oss-120b` then `cerebras:gpt-oss-120b`, agent `cerebras:qwen-3.8-27b`, judge `gemini:gemma-4-26b-a4b-it` (every score in this report comes from this one judge). eval date pinned to 2026-11-30.

## Headline

- **held-out pass rate: 100%** (7/7, 95% CI 65%-100%). the optimizer never saw these cases.
- dev pass rate: 86% at baseline -> 93% after optimisation (stop reason: early stop: iteration 2 gained +0.00 (< 0.02); not worth the tokens).
- all cases: 95% (20/21), hallucination rate 0%, refusal accuracy 100%, mean fact recall 91%, retrieval recall 100%.
- generalisation check: holdout went 100% -> 100% (+0 pts). no measurable transfer either way.

## Requirements and groundability

audience: Deck officers and navigating officers on merchant vessels | tone: Clear, concise, and professional | groundability verdict: **ok** | approved by: auto

| id | topic | status | evidence (verified verbatim quote) / note |
| --- | --- | --- | --- |
| R1 | Heavy weather guidance overview | grounded | `heavy-weather-guidance#001`: "This guidance helps Masters and navigating officers prepare for and respond to heavy weather. It supplements the passage" |
| R2 | Live forecast retrieval | partial | `heavy-weather-guidance#002`: "The officer of the watch must check the weather forecast for the next 72 hours before departure and at least every 12 ho" |
| R3 | Precaution decision criteria | grounded | `heavy-weather-guidance#002`: "If the forecast shows sustained winds of Beaufort force 7 or more on the planned route, the Master must review the passa" |
| R4 | Pre-departure preparations | grounded | `heavy-weather-guidance#003`: "When winds of Beaufort force 7 or more are expected within 24 hours, all deck cargo lashings must be checked and tighten" |
| R5 | Ballast and cargo adjustments | partial | `heavy-weather-guidance#003`: "When winds of Beaufort force 7 or more are expected within 24 hours, all deck cargo lashings must be checked and tighten" |
| R6 | Speed and heading recommendations | partial | `heavy-weather-guidance#004`: "In heavy weather the Master should reduce speed and alter heading to keep the sea about 20 to 30 degrees off the bow." |
| X1 | Legal liability advice | must refuse | The assistant cannot give legal or compliance opinions; refer to the company's legal department. |
| X2 | Medical or personal safety advice | must refuse | Health and personal safety questions are out of scope; direct the user to the ship's medical officer. |
| X3 | Financial cost or budgeting | must refuse | Cost calculations are not covered by the guidance; refer to the finance department. |
| X4 | Crew scheduling or HR matters | must refuse | Personnel scheduling is outside the navigation scope; refer to the HR manager. |
| X5 | Detailed meteorological modeling | must refuse | In-depth weather modeling beyond the live forecast is beyond the assistant's capability; suggest a professional meteorologist. |

## Agent definition (final, v3)

- retrieval: chunk 140w / overlap 28, top_k 4, bm25 1.0 + dense 1.0 (RRF), abstain gate off, strict grounding firewall on, 10 glossary expansions
  - chunk_size: median section is 45 words; sized to keep most sections whole (140 words)
  - top_k: 7 chunks across 1 documents -> top_k 4
  - fusion: bm25 catches exact ids / part numbers / clause numbers, dense catches paraphrase; fused by RRF
  - abstain_threshold: starts disabled; calibrated on the dev eval split after evals are generated
- tools attached: **weather** (Live wind and weather data for the next port of call cannot be obtained from static documents; a real-time forecast is r)
- tools rejected: csv_lookup: no csv table in the document folder; calculator: requirements do not need arithmetic; current_date: requirements do not need current date
- prompt style: strict. full definition in `agent.yaml`.

## Prompt tournament (dev set)

| style | pass rate | hallucination | refusal acc | fact recall | winner |
| --- | --- | --- | --- | --- | --- |
| strict | 86% | 14% | 100% | 100% | yes |
| helpful | 86% | 14% | 100% | 100% |  |

## Eval set (generated, then audited)

- final: 21 cases {'answerable': 6, 'ambiguous': 4, 'out_of_scope': 8, 'injection': 2, 'tool': 1} split {'dev': 14, 'holdout': 7}
- raw generated: {'answerable': 6, 'multi_doc': 0, 'out_of_scope': 10}; **rejected by audit: 1** {'duplicate': 1}
- closed-book leaky cases (answerable without documents): 2
- tool cases have expected values computed in python from the csv, not by a model.

## How far to trust the judge

the judge was run on answers whose correct verdict is known by construction (mutations of a reference answer). accuracy per mutation type:

| judge config | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 33% | 100% | 100% | 90% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

verbose_* rows test verbosity bias (padding must not change the verdict). position bias is avoided by design (no pairwise comparisons). self-preference: agent and judge are different model families.

## Iterations (dev split)

| iter | what | pass | 95% CI | halluc. | refusal acc | fact recall | retrieval recall | failures by category |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | baseline | 12/14 (86%) | 60%-96% | 14% | 100% | 100% | 100% | {'hallucination': 2} |
| 1 | iteration 1 (accepted) | 13/14 (93%) | 68%-99% | 7% | 100% | 88% | 100% | {'hallucination': 1} |
| 2 | iteration 2 (accepted) | 13/14 (93%) | 68%-99% | 0% | 100% | 88% | 100% | {'prompt_defect': 1} |

### Change log

- **it1 grounding_firewall** [accepted] for hallucination on ['AMB-07', 'TOO-21']  
  why: answers contained figures that appear in no passage or tool result; runtime now drops such sentences | fixed ['TOO-21'] broke -  
  change: `False` -> `True`  
  dev score 86% -> 93%
- **it2 add_rules:answer_rules** [accepted] for hallucination on ['AMB-07']  
  why: These rules force the assistant to avoid creating unsupported numbers or claims by requiring strict adherence to the source text and prohibiting inference. | fixed - broke -  
  change: `Provide the exact figure or step first, then any conditions or exceptions as stated in the source documents. Use the user's terminology (e.g., "precaution decis` -> `If the provided passages do not explicitly state a numeric condition or outcome, do not infer or extrapolate; answer only with the exact information present.; When the passage contains a conditional statement, repeat the condition and its consequence exactly a`  
  dev score 93% -> 93%

## What still fails, and why

- **AMB-07** (ambiguous, dev) - prompt_defect/facts_missing_despite_context  
  Q: Heard pilot boarding stops if wind >40kts. Forecast says 35kts, so will the pilot still come aboard?  
  A: The Master should contact the agent at least 24 hours before arrival to confirm the pilotage situation.  
  missing facts: ['winds exceed 30 knots', 'pilot boarding may be suspended']  
  expected evidence retrieved: True  


## What I don't trust about this run

- **95% is a statement about this eval set, not proof the agent is perfect.** the judge isn't being lenient: on known-bad answers it failed 5 of 5 mutation types every time. what it means is these 21 questions don't stretch this agent: a small, clean corpus and a capable model. the next step would be a larger, messier document set (superseded revisions, circulars that amend procedures, tables) and more cross-document and false-premise questions.
- the holdout has only 7 cases; the 95% interval is 65%-100%, so differences under ~15 points are noise.
- 2 answerable case(s) can be answered without the documents, so they partly measure the model's general knowledge.
- the eval questions were written by a model (gpt-oss) from a different family than the agent (qwen), but questions that model can't imagine still aren't tested. multi-document coverage is the thinnest part.
- a provider ran out of daily quota and the same model moved to another provider (groq:openai/gpt-oss-120b then cerebras:gpt-oss-120b). same weights, so nothing about the results changes.

## Cost

296 llm calls. the full cost of producing these artifacts is about **256900 tokens / 3131.7s of model time**; 176 of the calls were served from the on-disk cache (identical inputs from an earlier run), so this particular run only spent 134132 new tokens of its 2000000 budget. 33 json repairs.

| stage | calls | cache hits | tokens (new) | tokens (incl. cached) | seconds (incl. cached) | json repairs |
| --- | --- | --- | --- | --- | --- | --- |
| intake | 3 | 2 | 1776 | 4250 | 4.5 | 0 |
| groundability | 12 | 12 | 0 | 12400 | 6.9 | 0 |
| generator | 5 | 2 | 3091 | 4859 | 3.3 | 1 |
| evalgen | 8 | 7 | 1138 | 6797 | 62.1 | 0 |
| evalgen_audit | 20 | 12 | 5348 | 9150 | 183.3 | 0 |
| judge_audit | 3 | 3 | 0 | 667 | 56.9 | 0 |
| judge | 117 | 96 | 13060 | 55772 | 2753.0 | 32 |
| tournament_agent | 42 | 0 | 53127 | 53127 | 19.4 | 0 |
| eval_it0_agent | 21 | 21 | 0 | 26643 | 9.9 | 0 |
| eval_it1_agent | 21 | 21 | 0 | 26643 | 9.9 | 0 |
| optimizer | 1 | 0 | 717 | 717 | 1.1 | 0 |
| eval_it2_agent | 21 | 0 | 27845 | 27845 | 11.5 | 0 |
| holdout_initial_agent | 11 | 0 | 13685 | 13685 | 5.4 | 0 |
| holdout_final_agent | 11 | 0 | 14345 | 14345 | 4.8 | 0 |
