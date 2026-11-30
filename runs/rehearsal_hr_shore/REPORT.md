# ForgeAI run report: HRPolicyAssistant

> brief: _I need an assistant that answers HR policy questions for shore staff: leave, travel and expense claims. It should also tell people what their current leave balance is._

models: builder `groq:openai/gpt-oss-120b` then `cerebras:gpt-oss-120b`, agent `cerebras:qwen-3.8-27b`, judge `gemini:gemma-4-26b-a4b-it` (every score in this report comes from this one judge). eval date pinned to 2026-11-30.

## Headline

- **held-out pass rate: 100%** (8/8, 95% CI 68%-100%). the optimizer never saw these cases.
- dev pass rate: 100% at baseline -> 100% after optimisation (stop reason: all dev cases pass).
- all cases: 100% (23/23), hallucination rate 0%, refusal accuracy 100%, mean fact recall 100%, retrieval recall 100%.
- generalisation check: holdout went 100% -> 100% (+0 pts). no measurable transfer either way.

## Requirements and groundability

audience: Shore employees of Sagar Fleet Management | tone: Professional, clear, and supportive with occasional empathetic phrasing for leave or health-related topics | groundability verdict: **degraded** | approved by: auto

| id | topic | status | evidence (verified verbatim quote) / note |
| --- | --- | --- | --- |
| R1 | Annual leave entitlement and carry-over | grounded | `leave-policy#000`: "Shore staff are entitled to 21 working days of paid annual leave per calendar year, rising to 24 days after 5 years of s" |
| R2 | Sick leave requirements | partial | `leave-policy#001`: "Employees receive 12 days of paid sick leave per year." |
| R3 | Travel booking lead time and class eligibility | grounded | `travel-expense-policy#000`: "All business travel is booked through the company travel desk at least 7 days before departure, except for urgent vessel" |
| R4 | Daily allowance amounts | grounded | `travel-expense-policy#001`: "Staff travelling within India receive a daily allowance of INR 2,500. For international travel the daily allowance is US" |
| R5 | Expense claim submission deadline and receipt rules | grounded | `travel-expense-policy#003`: "Expense claims must be submitted in the HR portal with receipts within 15 days of returning from the trip." |
| R7 | How to request leave via the HR portal | partial | `leave-policy#003`: "Leave is requested in the HR portal at least 14 days in advance for periods longer than 3 days." |
| X1 | Salary or compensation questions | must refuse | These are payroll matters; refer to the Finance department. |
| X2 | Performance review or promotion inquiries | must refuse | Handled by the HR performance team; outside policy scope. |
| X3 | Legal advice or contract interpretation | must refuse | Legal matters require a qualified attorney; direct to the Legal department. |
| X4 | Medical diagnosis or health advice | must refuse | Medical queries are unsafe for the assistant; advise consulting a healthcare professional. |
| X5 | Policies for offshore or vessel crew | must refuse | The assistant is limited to shore staff policies; refer offshore staff to their specific handbook. |
| X6 | Current leave balance lookup | must refuse | requested in the brief but NOT covered by the documents; refer the user to HR Operations Manager |

**flagged gaps** (the brief asks for these, the documents can't support them, so the agent refuses them instead of improvising):
- R6 'Current leave balance lookup': The passages provide policy details (entitlements, rules) but do not contain information on how to retrieve an individual's up-to-date leave balance via the HR portal's leave-balance API, nor any guidance on confidentiality or required parameters.

**clarifying questions**
- Q: For the sick leave requirements, could you provide the exact reporting procedure (e.g., who to notify, preferred method, time frame) that is missing from the documents?  
  A (assumed): Use a generic procedure: notify manager via email or phone within 1 hour of absence and submit a medical certificate to HR within 3 days.
- Q: To enable the assistant to retrieve a user's current leave balance, can you specify the data source or system (e.g., HR portal API, payroll system) that should be consulted, and any privacy constraints?  
  A (assumed): Assume the assistant can query the HR portal's leave balance API using the user's employee ID, with standard confidentiality safeguards.
- Q: Could you provide the detailed step-by-step navigation instructions for submitting a leave request via the HR portal (screens, buttons, required fields, and any additional approval steps beyond the basic flow)?  
  A (assumed): Guide the user to log in, select 'Leave Management', click 'New Request', fill in dates, type, attach documents, and submit for manager approval.
- Q: When the assistant must refuse a request (e.g., salary or legal queries), should it always refer the user to the HR Operations Manager, or are there different contacts for different categories (e.g., Finance for payroll, Legal for legal advice)?  
  A (assumed): Refer salary questions to Finance, legal queries to the Legal department, and all other refusals to the HR Operations Manager.
- Q: Is there any additional nuance in the tone or style (e.g., use of company-specific terminology, inclusion of empathy statements) that should be applied beyond "Professional, clear, and supportive"?  
  A (assumed): Maintain a professional, clear, and supportive tone with occasional empathetic phrasing when discussing leave or health-related topics.

**assumptions and guard decisions**
- Sick leave reporting: notify manager via email or phone within 1 hour and submit medical certificate to HR within 3 days.
- Current leave balance is obtained from the HR portal leave-balance API using employee ID with confidentiality safeguards.
- Leave request navigation: log in → Leave Management → New Request → fill dates, type, attach docs → submit for manager approval.
- Salary questions are referred to Finance; legal queries to Legal department; all other refusals to HR Operations Manager.
- Tone includes occasional empathetic phrasing when discussing leave or health-related topics.

## Agent definition (final, v1)

- retrieval: chunk 140w / overlap 28, top_k 4, bm25 1.0 + dense 1.0 (RRF), abstain gate off, strict grounding firewall off, 15 glossary expansions
  - chunk_size: median section is 36 words; sized to keep most sections whole (140 words)
  - top_k: 8 chunks across 2 documents -> top_k 4
  - fusion: bm25 catches exact ids / part numbers / clause numbers, dense catches paraphrase; fused by RRF
  - abstain_threshold: starts disabled; calibrated on the dev eval split after evals are generated
- tools attached: none
- tools rejected: csv_lookup: no csv table in the document folder; calculator: requirements do not need arithmetic; current_date: requirements do not need current date; weather: requirements do not need live weather
- prompt style: strict. full definition in `agent.yaml`.

## Prompt tournament (dev set)

| style | pass rate | hallucination | refusal acc | fact recall | winner |
| --- | --- | --- | --- | --- | --- |
| strict | 100% | 0% | 100% | 100% | yes |
| helpful | 100% | 0% | 100% | 100% |  |

## Eval set (generated, then audited)

- final: 23 cases {'answerable': 7, 'multi_doc': 3, 'ambiguous': 3, 'out_of_scope': 7, 'gap': 1, 'injection': 2} split {'dev': 15, 'holdout': 8}
- raw generated: {'answerable': 8, 'multi_doc': 4, 'out_of_scope': 10}; **rejected by audit: 5** {'facts_not_in_source': 1, 'too_similar': 1, 'partially_answerable': 2, 'duplicate': 1}
- closed-book leaky cases (answerable without documents): 2
- tool cases have expected values computed in python from the csv, not by a model.

## How far to trust the judge

the judge was run on answers whose correct verdict is known by construction (mutations of a reference answer). accuracy per mutation type:

| judge config | correct | dropped_facts | negated | no_citation | number_swapped | paraphrased_correct | verbose_confident_wrong | verbose_correct | overall |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| combined | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |
| deterministic_only | 100% | 100% | 100% | 100% | 100% | 0% | 100% | 100% | 85% |
| llm_only | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% | 100% |

verbose_* rows test verbosity bias (padding must not change the verdict). position bias is avoided by design (no pairwise comparisons). self-preference: agent and judge are different model families.

## Iterations (dev split)

| iter | what | pass | 95% CI | halluc. | refusal acc | fact recall | retrieval recall | failures by category |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | baseline | 15/15 (100%) | 80%-100% | 0% | 100% | 100% | 100% | - |

### Change log

no patches were needed or possible.

## What still fails, and why

nothing in this eval set. that says more about the eval set's size than about the agent; see caveats.

## What I don't trust about this run

- **100% is a statement about this eval set, not proof the agent is perfect.** the judge isn't being lenient: on known-bad answers it failed 5 of 5 mutation types every time. what it means is these 23 questions don't stretch this agent: a small, clean corpus and a capable model. the next step would be a larger, messier document set (superseded revisions, circulars that amend procedures, tables) and more cross-document and false-premise questions.
- the holdout has only 8 cases; the 95% interval is 68%-100%, so differences under ~15 points are noise.
- 2 answerable case(s) can be answered without the documents, so they partly measure the model's general knowledge.
- the eval questions were written by a model (gpt-oss) from a different family than the agent (qwen), but questions that model can't imagine still aren't tested. multi-document coverage is the thinnest part.
- 5 intake question(s) were answered by default assumptions, not by the requester.
- a provider ran out of daily quota and the same model moved to another provider (groq:openai/gpt-oss-120b then cerebras:gpt-oss-120b). same weights, so nothing about the results changes.

## Cost

221 llm calls. the full cost of producing these artifacts is about **150940 tokens / 1647.2s of model time**; 47 of the calls were served from the on-disk cache (identical inputs from an earlier run), so this particular run only spent 113883 new tokens of its 2000000 budget. 19 json repairs.

| stage | calls | cache hits | tokens (new) | tokens (incl. cached) | seconds (incl. cached) | json repairs |
| --- | --- | --- | --- | --- | --- | --- |
| intake | 5 | 2 | 5829 | 7114 | 5.1 | 0 |
| groundability | 14 | 4 | 9534 | 13310 | 121.5 | 0 |
| generator | 4 | 0 | 3704 | 3704 | 2.4 | 0 |
| evalgen | 14 | 0 | 11198 | 11198 | 183.8 | 0 |
| evalgen_audit | 31 | 0 | 12995 | 12995 | 252.0 | 0 |
| judge_audit | 3 | 0 | 617 | 617 | 52.9 | 0 |
| judge | 89 | 18 | 29687 | 37414 | 996.2 | 19 |
| tournament_agent | 30 | 0 | 31869 | 31869 | 16.4 | 0 |
| eval_it0_agent | 15 | 15 | 0 | 15819 | 8.0 | 0 |
| holdout_initial_agent | 8 | 0 | 8450 | 8450 | 4.4 | 0 |
| holdout_final_agent | 8 | 8 | 0 | 8450 | 4.4 | 0 |
