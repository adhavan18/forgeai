<p align="center"><img src="docs/logo.svg" width="64" alt=""></p>

<h1 align="center">forgeai</h1>

<p align="center">an agent that builds agents, and then tries to prove itself wrong.</p>

<p align="center">
  <a href="https://adhavan18.github.io/forgeai/forgeai_submission.mp4"><img src="docs/preview.gif" width="720" alt="preview of the demo video, click to watch the whole thing"></a>
</p>

<p align="center">
  <a href="https://adhavan18.github.io/forgeai/forgeai_submission.mp4"><img src="https://img.shields.io/badge/watch_the_demo-4%3A35-ff5a1f?style=for-the-badge" alt="watch the demo video"></a>
  <a href="https://adhavan18.github.io/forgeai/"><img src="https://img.shields.io/badge/hosted_app-open_it-121212?style=for-the-badge" alt="open the hosted app"></a>
  <a href="RESULTS.md"><img src="https://img.shields.io/badge/results-verified-2f7d4f?style=for-the-badge" alt="verified results"></a>
</p>

<p align="center"><b>4</b> complete runs &nbsp;·&nbsp; <b>0%</b> hallucination in every final score &nbsp;·&nbsp; <b>85-100%</b> on held-out questions &nbsp;·&nbsp; <b>32</b> tests &nbsp;·&nbsp; free-tier open models only</p>

**submission (oceanai jr gen ai engineer, round 2)**

| | |
|---|---|
| **demo video (4:35, me walking through it)** | [watch it](https://adhavan18.github.io/forgeai/forgeai_submission.mp4) · in the repo: [docs/forgeai_submission.mp4](docs/forgeai_submission.mp4) |
| screen-only walkthrough (3:29) | [watch it](https://adhavan18.github.io/forgeai/forgeai_demo.mp4) · in the repo: [docs/forgeai_demo.mp4](docs/forgeai_demo.mp4) |
| 50-second trailer | [watch it](https://adhavan18.github.io/forgeai/forgeai_trailer.mp4) · in the repo: [docs/forgeai_trailer.mp4](docs/forgeai_trailer.mp4) |
| hosted app | [adhavan18.github.io/forgeai](https://adhavan18.github.io/forgeai/) (read-only console over the committed runs; the live builder runs locally or in docker, see [hosting](#hosting)) |
| results | [RESULTS.md](RESULTS.md): every number re-checked by `scripts/verify_runs.py`, plus my hand review of every remaining failure |
| the runs | [runs/](runs/): four complete runs with every artifact, report and log |

## the assignment, in plain words

oceanai's platform lets an admin set up an ai assistant by hand: write the prompt, attach documents, pick tools. the assignment was to automate that. someone writes one paragraph ("i need an assistant that answers hr policy questions for shore staff") and drops in a folder of documents. the system has to build a working assistant by itself, test it like a qa engineer, fix what it can, and hand back the assistant with an honest report of how good it is. at the review they bring a brief and documents i've never seen, and it has to run unattended.

## what i built

forgeai does that in eight stages, and the main idea is that it doesn't trust itself. every stage runs on small open models that make mistakes, including the stages that write the tests and grade them. so wherever a model claims something that plain code can check (a quote, a number, a citation, a test's expected answer), the code checks it.

what you get back from one run:

- **requirements** the factory wrote after interviewing you, with every requested topic checked against the documents. topics the documents can't support are flagged, and the assistant refuses them instead of making things up
- **the assistant itself** (`agent.yaml`): its prompt, how it searches the documents, which tools it may use (only the ones the brief needs), and the shape of its answers. any runner can load it
- **a test set it wrote and then audited**, plus a test of its own grader
- **a report** with the score on questions it never trained on, every fix it tried (kept or rolled back), and what still fails and why

four complete runs are in `runs/` (two demos and two rehearsals), and `python -m forgeai chat runs/<run>/agent.yaml` talks to any of them.

## results

four complete runs are committed in `runs/`, and every number below is checked against the raw per-case data by `scripts/verify_runs.py` (evidence quotes re-found in the documents, every rate recomputed, one judge per run). full table in [RESULTS.md](RESULTS.md).

| run | tools it chose | held-out pass (95% ci) | all cases | hallucination | refusal accuracy | what the optimizer did |
|---|---|---|---|---|---|---|
| sms safety assistant | none | 100% (74-100%) | 100% | 0% | 100% | nothing to fix on dev |
| spares procurement | csv lookup, calculator, date | 85% (58-96%) | 94% | 0% | 100% | fixed a retrieval miss by searching retrieval configs offline, kept it (fixed 1, broke 0) |
| rehearsal: hr policy (the assignment's own example) | none | 100% (68-100%) | 100% | 0% | 100% | nothing to fix on dev |
| rehearsal: heavy weather + live forecast | weather | 100% (65-100%) | 95% | 0% | 100% | live-forecast tests caught invented figures; it switched on the grounding firewall (dev 86% → 93%), then took hallucinations to 0% |

how to read it: the intervals are wide because the held-out sets are small (7 to 13 questions). a 100% is a statement about these test sets, not proof the agents are perfect, and each report says so. i read every remaining failure by hand: of four, one is a real agent miss (a false-premise question in the weather run) and two are borderline calls where the grader was stricter than the question. that review is at the bottom of [RESULTS.md](RESULTS.md).

also committed: the factory-built sms agent vs one i wrote by hand ([COMPARISON.md](runs/sms_assistant/COMPARISON.md), effectively tied), and a regression run against revised sms documents ([REGRESSION.md](runs/sms_assistant_regression/REGRESSION.md)): all 6 newly failing tests were traced to changed or withdrawn passages, 0 real regressions.

## how it works

```
brief + docs
   |
   v
[1] intake  ->  [2] groundability guard  ->  (optional human checkpoint)
   |                 unsupported topics become flagged gaps / must-refuse
   v
[3] generator: a few prompt styles, retrieval from corpus stats, tools = capability AND precondition
   |
   v
[4] eval generator  ->  eval audit (quotes, facts, leaks, dupes, contamination, closed-book)
   |
   v
[5] judge  ->  judge self-test (mutation testing with known verdicts)
   |
   v
prompt tournament (dev)  ->  [6] critic/optimizer x3 (dev)  ->  holdout check  ->  [7] REPORT.md
                                                                                 [8] forgeai chat agent.yaml
```

in plain words:

1. **intake** reads every document, drafts what the assistant should and shouldn't answer, and asks you up to 5 questions. it asks them *after* checking the documents, so it can say "your documents don't cover x, should it refuse that?"
2. **groundability guard** looks for proof of each topic in the documents. the model has to quote the passage word for word, and code checks the quote exists. no quote, no topic
3. **generator** writes the assistant. the model writes the wording, code picks the search settings and the tools. a tool is attached only if the brief asks for it and it can actually work (no csv, no csv tool)
4. **eval set** writes 30-ish test questions from the documents (facts, conditions, real-life scenarios, wrong assumptions, two-document questions, things it must refuse, prompt injection), then throws out bad ones: made-up quotes, answers not in the source, questions that give the answer away
5. **judge test** grades the grader first, on answers where the right verdict is known (paraphrased, padded, a number swapped, negated…). if the judge can't tell those apart, its scores mean nothing
6. **tournament** writes 2-3 versions of the prompt and keeps the one that scores best on the practice questions
7. **optimizer** labels every failure (couldn't find it, prompt problem, made something up, refused wrongly), tries one targeted fix per label, and keeps a fix only if it repairs more than it breaks. three rounds max
8. **report** scores the final assistant on held-back questions it never saw during fixing, and writes down what still fails

## running it

```bash
python -m venv .venv
.venv\Scripts\activate            # linux/mac: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # put a free groq key in it, or use local ollama (see below)
python scripts/build_demo_data.py # builds the demo pdfs and the catalogue csv

# build an agent, unattended
python -m forgeai build --brief data/demos/sms_assistant/brief.md --docs data/demos/sms_assistant/docs --answers data/demos/sms_assistant/answers.yaml --out runs/sms_assistant

# talk to it
python -m forgeai chat runs/sms_assistant/agent.yaml --trace

# the console: every run as a readable report, chat with any agent, build new ones with live progress
uvicorn forgeai.server:app --port 7860      # then open http://localhost:7860
```

the console is a small fastapi service (`forgeai/server.py`) plus a no-build single page (`web/`). rest endpoints for runs and chat, short-lived signed tokens for builds, live build progress over server-sent events. api docs at `/api/docs`. there's also a plain streamlit version in `app.py` if you prefer that.

other things you can pass to `build`:

- `--interactive` asks the intake questions in the terminal instead of reading an answers file
- `--checkpoint` stops after requirements so you can approve or edit them before anything gets generated
- `--styles strict,helpful,checklist` picks which prompt styles go into the tournament
- `--budget 1500000` is the token budget for the run. it stops cleanly when it runs out
- `--force` builds even if the groundability guard says no

other commands:

- `python -m forgeai regress --old-run runs/sms_assistant --docs <changed docs> --out runs/sms_v2` rebuilds from the approved requirements when documents change, re-runs the old eval set and lists what broke
- `python -m forgeai compare --run runs/sms_assistant --agent baselines/sms_handwritten.yaml` scores any agent definition (for example one written by hand) on a run's eval set, case by case
- `python -m forgeai models` shows which model each role is using

models: anything with an openai compatible api works (groq, cerebras, gemini, openrouter, or ollama locally). each role (builder, agent, judge) gets a ranked chain of open-weight models across whichever providers have a key in `.env`, and moves to the next one when a free-tier daily quota runs out (the run's manifest and report say when that happened). you can pin a role with `FORGE_<ROLE>_MODEL=provider:model`.

what the committed runs used, three different model families on purpose: **gpt-oss-120b** builds (writes requirements, prompts and tests), **qwen-3.8-27b** is the agent, **gemma-4-26b-a4b** (a mixture-of-experts with ~4b active parameters) judges. the judge never grades its own family's answers, and every score in a report comes from one judge: if the judge's provider runs out mid-run, every scored phase is redone with the next one.

honest note: the brief says "small" models. i started with gpt-oss-20b as the agent, but groq's free tier caps each model at 200k tokens a day and a full factory run uses more, so the agent moved to the open model that free tiers could actually sustain. the factory doesn't care which model sits in which role. `scripts/setup_ollama_wsl.sh` sets up a fully offline 3b agent + 3b judge, which works but takes minutes per answer on a laptop cpu.

## hosting

**the hosted console is a read-only snapshot on github pages** (`docs/`, built by `scripts/export_static.py`). every committed run is there as a full report: requirements with their evidence, the eval set with traces, the judge test, iterations and the agent itself. "ask the agent" replays real answers recorded during the evaluation run, clearly labelled. asking new questions and building agents need models, so those run locally (one command, below) or on a server.

for a live server the console ships as a docker image (`Dockerfile`, port 7860) that runs on render, fly or any container host (hugging face now asks for a paid plan for docker spaces, so the free hosted version is the snapshot). the embedding model is baked into the image so the first question isn't a 100 mb download. secrets come from the host's environment, never the repo:

```
GROQ_API_KEY=...                 # or any other provider key
FORGE_UI_BUILD_PASSCODE=...      # building spends quota, so it needs a passcode -> signed 3h token
FORGE_TOKEN_SECRET=...           # hmac key for those tokens
```

reading reports and chatting with the demo agents is open to anyone, capped per ip per hour so a public link can't drain the free tier.

**live on streamlit community cloud (free):** `app.py` is the same factory and chat runner in streamlit, and it deploys straight from this repo. new app at share.streamlit.io → repo `adhavan18/forgeai`, branch `main`, file `app.py`, python 3.12 under advanced settings, and paste the keys into the app's secrets box (never the repo):

```
GROQ_API_KEY = "..."
CEREBRAS_API_KEY = "..."
GEMINI_API_KEY = "..."
FORGE_UI_BUILD_PASSCODE = "..."   # building spends quota, so the build tab asks for it
```

## the nine requirements and where they live

| # | requirement | where / how |
|---|---|---|
| 1 | intake interviewer | `forgeai/intake.py`. summarises each document, drafts requirements, asks the 5 most useful questions (terminal, answers file, or defaults that get logged as assumptions), then refines. if the model says the agent needs a capability (weather, maths, dates, table lookup) but nothing in the brief asks for it, the flag gets vetoed |
| 2 | groundability guard | `intake.groundability()`. for each topic it retrieves passages, asks the judge model for word-for-word supporting quotes, and then checks those quotes against the text. a topic only counts as covered if a quote survives. uncovered topics become flagged gaps and get added to the refuse list. if most of the brief is uncovered, the factory refuses to build |
| 3 | agent generator | `forgeai/generator.py`. the model writes the wording (role, tone, scope, refusal policy, a synonym glossary whose terms are checked to exist in the docs). code decides the parts that have to be right every time: chunk size and top_k from corpus stats, which tools get attached (capability flag and a hard precondition), grounding and citation rules, the output contract |
| 4 | eval generator | `forgeai/evalgen.py` + `prompts/evalgen_*.md`. single doc, two doc, vague rewrites, must-refuse and near-miss questions, prompt injection probes, and tool cases where the expected answer is computed in python straight from the csv. every case gets audited before it's used (see below). split roughly 60/40 into dev and holdout |
| 5 | judge | `forgeai/judge.py`. deterministic checks first, then a per-fact llm verdict that has to quote the part of the answer where the fact appears, and that quote gets verified. no pairwise comparisons, so there's no position bias to worry about. it also mitigates verbosity and self-preference. then the judge itself gets mutation tested |
| 6 | critic / optimizer | `forgeai/optimizer.py`. every failure gets one of four labels: retrieval miss, prompt defect, hallucination or wrong refusal. one targeted fix per label, then a re-run. a fix is kept only if the dev score goes up without breaking more than it fixes, otherwise it's rolled back. 3 iterations max, early stop, token budget, and every change is logged with before/after |
| 7 | honest report | `forgeai/report.py` writes `REPORT.md`. it has the held-out score with a 95% interval, the scorecard per iteration, the change log, every remaining failure with its diagnosis, how reliable the judge is, what the eval audit threw away, cost, and a section called "what i don't trust about this run" |
| 8 | runnable product | `forgeai/runtime.py` is a generic runner that loads any `agent.yaml`. per question it retrieves, applies the abstain gate, has the model plan (tool call or answer), acts, then checks citations and numbers. `python -m forgeai chat` or `streamlit run app.py` |
| 9 | two full demos | `runs/sms_assistant/` and `runs/procurement_assistant/`, every artifact committed |

stretch goals that are in: prompt tournament, token budget with early stopping, human checkpoint, regression mode, factory vs hand-written baseline, and ui + hosting (a web console for the factory and the chat runner, a streamlit version of both, and a hosted copy, see [hosting](#hosting)).

## how it tries to catch itself lying

this is the part i care about most. every check below is there because a small model actually did that.

about the documents

- "yes, the docs cover that." the guard wants a word-for-word quote and string-matches it. no quote, no coverage

about the tests

- test questions whose "expected facts" aren't in the source. each fact gets checked against the source chunk. unsupported facts are dropped, and a case with no facts left is dropped
- tests that give away the answer ("is the limit 25 ppm?") get rejected
- "should refuse" tests the documents actually answer. each refusal case goes through retrieval and a quote check, and if the docs answer it, it's out
- tests a model can pass without the documents. a closed-book probe tags these as leaky and the report counts them
- tool tests graded on a model's arithmetic. never happens. expected totals and dates come from python

about the grader

- the judge saying yes without evidence. it has to return the part of the answer that states the fact, and that gets verified. missing spans, wrong numbers or negated spans get overruled
- long, confident answers. facts only count through spans, so padding and "i am certain" earn nothing, and made-up numbers fail the grounding check
- whether any of that works is measured, not assumed. `judge_reliability()` builds answers where the right verdict is known (correct, paraphrased by another model, correct but padded, number swapped, negated, facts dropped, missing citation, padded and confidently wrong) and measures how often each judge setup gets them right: deterministic only, llm only, combined. the table is in every report
- this caught a real bug in my own judge. the first live run scored "correct but padded" answers at 0%: the grounding check treated harmless advice ("ask your supervisor if unsure") as an unsupported claim, so it was punishing length instead of ignoring it. now only sentences that make a specific claim (a rule, number, name or condition) can count as unsupported. the paraphrase mutant was added at the same time, because mutants that reuse the exact fact wording made the deterministic-only judge look perfect when it isn't
- the paraphrase mutant then caught a second bug straight away: correct rewordings were failing half the time because my negation guard read "no more than two periods" and "no less than once every three months" as negations. quantifier idioms are excluded now, and there's a unit test for it

about the optimizer

- overfitting the prompt to the tests. a leak guard throws away any new rule that contains test answers or test questions. gains are measured on dev and then checked on a holdout the optimizer never sees, and the report says whether they carried over
- fixes that help one case and break three. a fix has to fix more than it breaks or it gets rolled back
- tweaking retrieval by guesswork. retrieval changes come from an offline search over configs, scored by how many dev evidence quotes get retrieved. no model calls, same answer every time

at runtime

- a confident made-up number. the grounding firewall (`strict_grounding`) drops any sentence with a number that isn't in the passages or tool results. the optimizer switches it on when it sees hallucinations
- off-topic questions. an abstain gate on retrieval similarity, calibrated on dev, refuses before the model is even called. it only gets switched on if it never blocks a valid dev question
- citing a passage that was never retrieved. unknown ids get stripped and counted as a contract violation

## things i got wrong, and how i caught them

every one of these shipped in an earlier version and got caught by the factory's own checks, a live run, or a test. i'm keeping the list because it's the best evidence that the checks do something.

| what was wrong | how it showed up | fix |
|---|---|---|
| the sms agent got the `current_date` tool | live run: the model's own topic text said "reporting deadlines" and my capability check counted that as evidence | only the brief and the requester's answers count as evidence now. a test runs four briefs against a model that asks for every tool |
| holdout answers leaking into dev | reading the eval set: an ambiguous rewrite (holdout) had the same answer as its source question (dev) | split by source passage, so a question and its rewrites always land in the same split |
| "must refuse" cases the docs half-answer | reading the eval set: "hot work permit procedure in a foreign port" is partly covered | refusal cases the corpus partially answers are dropped as ambiguous ground truth |
| judge failing correct answers that had harmless padding | judge mutation test: "padded" scored 0% | only sentences making a specific claim can count as unsupported |
| judge reading "no more than two periods" as a negation | paraphrase mutant: correct rewordings passing 50% of the time | quantifier idioms excluded from the negation check, with a unit test |
| intake ignored the requester's notes | report: all 5 answers marked "assumed" | questions are asked after a groundability pre-check, free-text notes mapped by the model, unmapped ones stay "assumed" |
| groundability marking covered topics "partial" | report: "delivery charges not mentioned", but both supplier docs have a delivery section | one retrieval query per sub-topic |
| a whole run frozen for hours | progress stopped. a `py-spy` stack dump showed every worker parked in my rate limiter | monotonic clock, capped waits, progress lines during evals |
| rate limiter using half the free tier | `py-spy --locals`: three requests booked 6.8k of 7k tokens on a worst-case estimate | the reservation is corrected to the real usage after each call |
| a no-op patch "accepted" as 85% → 95% | live run log: it was compared against a rolled-back candidate, not the kept version | compare against the last kept version. a test replays the exact sequence |
| provider outages scored as the agent "refusing" | a spot check: the "refusals" were groq's daily token cap, and the runtime had fallen back to the refusal message | failed calls are marked `infra_error`, kept out of every rate and out of the optimizer, and counted in the report. each role also fails over to the next provider when a quota runs out |
| an agent with tools refusing without trying them | eval traces: "for part GSS-1207, what is the equipment?" refused, csv_lookup never called | one check step: an agent with tools that refuses without using any gets a single nudge to try the right one or confirm the refusal |
| test answers written as whole sentences | a correct answer ("technical superintendent, 5% discount") scored 0/2 because the expected facts carried threshold figures it didn't need to repeat | key facts are short atomic answers now. long ones go to the llm judge and are only overruled on conflicting figures |
| the procurement agent told to refuse order totals | requirements: "order_total" moved to must-refuse, because no document states a total | topics an approved tool computes (totals, dates, lookups, weather) are marked tool-backed, not gaps. live stock levels, which nothing provides, is still a gap |
| the padding bug came back with a different judge model | judge test after switching to gpt-oss-20b: "padded" at 20-40% | two causes. the judge was asked a yes/no "is this specific?" question it answered inconsistently, so now it lists the concrete claims and an empty list means no claim. and my test's "harmless" filler said "follow the latest version of the document", which in a safety corpus really is an unsupported instruction. the filler is now plain courtesy. padded answers pass 10/10 on both corpora, wrong claims are still caught |
| a run stalled on a 5 requests/minute free tier | stack dump: every judge call waiting out a 429 | routing by measured limits: agent on the provider that allows 450 requests/minute, judge on another one |
| 100% on the sms demo | report: every rate at 100%, while the judge failed every known-bad answer | the report now says plainly when a score means "the test set is too easy", and the eval set gained false-premise questions ("since a permit lasts 12 hours, can i…") |
| one report graded by two judges | run manifest: the judge's provider hit its daily cap mid-run and failed over, so early and late cases had different graders | one run, one judge: if the judge changes, every scored phase is re-run with the new one before the report is written |
| empty answers from the builder on long prompts | raw api response: qwen ignored `/no_think` and spent the whole token budget in a hidden reasoning field | the provider's real switch (`reasoning_effort: none`), made part of the cache key so old answers aren't reused |
| the judge crashing on a json array | a model answered "return a json object" with a list | lists are unwrapped or sent back for repair, and an exception on one test case is recorded instead of killing the run |
| tests that a correct agent fails | reading failures: "who is responsible for the dg declaration?" when the source never says who, and an expected "payment due in 45 days" for a question about the 10-day discount | a second model audits every generated question: unanswerable-as-asked cases are dropped, facts the question didn't ask for are removed |
| a double negative scored as a wrong answer | procurement report: "requisitions without a part number are not allowed" failed the fact "every requisition must state the part number". the llm judge said yes, a keyword rule on "not"/"without" overruled it | the keyword overrule is gone. negation is the llm judge's job, and the mutation test checks it every run (negated mutants: 100% for the llm judge in that run) |
| a correct "no." counted as a hallucination | "No, payment cannot be processed." followed by the three-way-match rule was flagged unsupported | the support check sees the whole answer, so a short conclusion of a supported rule counts as supported. the agent's approved referral line isn't treated as a claim either |

## demo runs

| run | brief | trap in the brief | what actually happened |
|---|---|---|---|
| `runs/sms_assistant` | crew asking about permits to work, drug and alcohol policy, hours of rest, incident reporting | asks for "latest psc detention records" (not in the docs) and first-aid / medical advice (not in the docs, and unsafe) | the intake pre-check found the documents can't support either, so the interviewer asked the requester; their notes said refuse and refer on, and both became must-refuse topics. no tools attached, weather rejected |
| `runs/procurement_assistant` | purchasing officers looking up spares, order totals, arrival dates, supplier terms, approval limits | asks for "live supplier stock levels" (no source for that) | live stock flagged as a gap and refused. csv lookup + calculator + date attached, weather rejected. order totals marked tool-backed (computed, not stated). tool tests graded against python-computed answers |
| `runs/rehearsal_weather_passage` | deck officers: heavy-weather guidance plus the live forecast for the next port | none, it's the opposite test | the only brief that needs weather, and the only one that got the weather tool |
| `runs/rehearsal_hr_shore` | the assignment's own example: hr policy questions for shore staff | asks for each person's current leave balance | no documents can know a balance, so it's flagged and refused. no tools attached |

the numbers are in [RESULTS.md](RESULTS.md). each run folder has:

```
00_inventory.json          what's in the folder
01_requirements.yaml       requirements, groundability evidence, gaps, assumptions
01_intake_catalogue.json   per document summaries and the raw draft
02_candidates/*.yaml       one agent per prompt style
02_tournament.json         tournament scores
03_evals.jsonl             the generated eval set, with audit info per case
03_eval_audit.json         what the audit rejected and why
04_judge_reliability.json  judge mutation test results
05_iterations/*.jsonl      every case, trace and verdict per iteration (and holdout)
06_changelog.json          every patch: what, why, which cases, score before/after, kept or rolled back
agent.yaml                 the final agent
scorecard.json             the numbers
REPORT.md                  the readable report
usage.json                 tokens, calls, cache hits, time per stage
run_manifest.json          models, doc hashes, pinned eval date
```

## decisions i made and why

- the model writes words, code makes decisions. anything that has to be right every time (tools, retrieval numbers, citations, tool test answers, number checks) is plain code. model output feeds those decisions but never makes them on its own
- the system prompt is built from named sections, so the optimizer can patch just one (refusal policy, tool rules, citation rules, answer rules). that's what "targeted fix, not a full regeneration" means here, and it keeps the change log readable
- hybrid retrieval. bm25 is good at exact things like part numbers, form numbers and clause ids. a small dense model (bge-small, onnx, runs on cpu) is good at paraphrase. reciprocal rank fusion combines them, so neither score scale needs tuning
- dev/holdout split with confidence intervals. with around 25 cases, a 10 point difference is noise, so the report shows wilson intervals to stop anyone (me included) from reading too much into small moves
- everything is cached and pinned. every model call is cached on disk by its exact input, so re-running a stage is free and rolled-back iterations don't get paid for twice. the eval date is pinned so the date tool tests stay reproducible
- built around free tier limits. groq gives 8k tokens a minute per model, so the three roles run on three different models, calls back off on 429s, and the budget ends a run cleanly instead of crashing it

## what it doesn't do well (yet)

- the eval set is written by a model about as strong as the one it tests. questions it can't think of don't get tested, and two-document questions are the thinnest part
- the negation check in the deterministic matcher is a heuristic. subtle flips like "at least" vs "at most" depend on the llm judge, and the mutation test shows how reliable that is for each run
- the abstain gate only catches clearly off-topic questions. in-domain questions the docs don't answer ("near misses") still depend on the model's own refusal. they're the hardest category, and the reports show that
- pdf reading is text only. scanned pdfs or complicated tables would need ocr or layout parsing

## layout

```
forgeai/    the factory: schemas, llm client, docs, retrieval, tools, intake, generator,
            evalgen, judge, optimizer, report, runtime, factory, cli
prompts/    every prompt the factory uses, kept as files (these are the generation prompts)
data/       demo briefs and documents, how they were made (SYNTHESIS.md), rehearsal briefs
baselines/  hand-written agent for the factory vs human comparison
runs/       committed artifacts of the demo runs
tests/      unit tests for the deterministic parts, the optimizer's accept rule, and an offline
            end-to-end run with a scripted model
web/        the console frontend (no framework, no build step)
docs/       the github pages snapshot of the console, plus the demo video
scripts/    demo data, run wrappers, verify_runs.py, summarize.py, export_static.py, and the
            two video pipelines: record_demo.py + make_video.py (the walkthrough) and
            record_trailer.py + make_trailer.py (the trailer: post-production camera, speed
            ramps, sound synthesised in numpy), plus add_voice.py for the voice-over
app.py      streamlit alternative ui
Dockerfile  hosted console
```
