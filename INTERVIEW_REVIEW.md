# FinSight: interview review

A personal learning project (weeks 1–3 of 5). Every number here comes from `evals/leaderboard.md`, `evals/retrieval.md` or `DECISIONS.md` (D-numbers). If a number isn't in those files, it's marked **not found**.

**Facts that frame every number:**
- **Dev set:** 42 FinanceBench questions from 8 companies: 12 numeric and 30 written.
- **Test set:** 24 questions from 4 other companies. **It has never been run.**
- **One question ≈ 2.4 accuracy points.** The same config can move ±3 questions between runs (hybrid: 95% then 88%).
- **Numeric accuracy is 100% in almost every run.** So every accuracy difference is on the written answers, which an LLM judge scores.
- **$ figures are estimates.** gpt-5.4 uses OpenAI's list price, and the cached price (10% of input) is an assumption (`pricing.py`).

---

## 1. FinSight in 60 seconds

> "FinSight answers questions about real company 10-K filings, using the FinanceBench benchmark. Every answer comes back as a typed object: value, unit, page citations and confidence, so code can check it. A separate verifier agent re-reads the cited pages and redoes the math. I built the eval harness first. It scores numbers in code and written answers with an LLM judge, and it tracks citations, tokens, dollars and latency for every run. The data drove the design. Retrieval took accuracy from 86% to 93% and cut cost by a third. Page-aware chunking beat fixed-size chunks. Extracted text beat page images. Then I built five multi-agent patterns and compared them on the same eval. None of them beat a single agent, and they cost 2–4× more. So my default is one agent, plus a workflow only where a step has to be guaranteed."

## 2. The 5-sentence walkthrough

1. **Input:** a question plus a filing ID. A cheap nano router labels it `lookup`, `analysis` or `oos` (wrong company).
2. **Tools:** the analyst calls `search_filings` (vector search over page chunks in Azure AI Search), a safe `calculator`, `render_page` (page image) and an EDGAR MCP server.
3. **Model:** gpt-5.4 returns a Pydantic `Answer`. Its validator rejects a found answer with no citation, a value with no unit, or a cited page that was never shown to the model.
4. **Checks:** the verifier gets only the question, the answer and the cited pages' text. It recomputes and returns `Verdict{supported, problem}`. On failure there is one retry, and after that the answer goes to a human review that survives a restart.
5. **Output:** a cited answer, or a paused human-review request.

**One thing I'd change:** have the verifier check **each claim** separately, not give one yes/no per answer. Also add an outside signal for "send to a human", because self-reported confidence never fired (§6).

## 3. Architecture

```mermaid
flowchart LR
  Q[question + filing] --> R[Router<br/>gpt-5.4-nano<br/>agents/router.py]
  R -- oos --> X[refuse]
  R -- lookup / analysis --> A[Analyst<br/>gpt-5.4<br/>agents/analyst.py]
  A <--> T1[search_filings<br/>tools/search_filings.py<br/>rag/search.py → Azure AI Search]
  A <--> T2[calculator<br/>tools/calculator.py]
  A <--> T3[render_page / filing text<br/>tools/filings.py]
  A <--> T4[EDGAR MCP<br/>mcp_edgar/server.py]
  A --> V[Verifier<br/>agents/verifier.py]
  V -- fail, once --> A
  V -- fail twice / low conf --> H[human review<br/>request_info + checkpoint<br/>orchestration/decisions.py]
  V -- pass --> OUT[Report]
  H --> OUT
```

- **Graph:** `orchestration/workflow.py`. Typed messages live in `orchestration/messages.py`.
- **Variants:** `orchestration/handoff.py`, `orchestration/concurrent.py`, `orchestration/maker_checker.py`.
- **Ingestion:** `rag/ingest.py`, `rag/chunkers.py`, `rag/embed.py`. Embeddings are 1024-d.
- **Schemas:** `models.py` (`Answer`, `Verdict`, `Route`). Prompts are `prompts/*.md`.
- **Eval loop:** `evals/run.py` → `scorers.py` (1% numeric tolerance, unit scaling) + `judge.py` (`judge_answer.md`, `judge_citation.md`) → `evals/results/*.json` → `leaderboard.md`.
  - Retrieval eval: `evals/retrieval.py`.
  - Router eval: `evals/router.py`.
- **Budget:** `middleware/budget.py`. Not yet wired into the workflow (open TODO).

## 4. Claim-by-claim evidence

| # | Resume claim | Proof | How it was measured | Strength | Honest caveat |
|---|---|---|---|---|---|
| 1 | Typed Pydantic answers, checked **claim by claim** by a verifier | `models.py`, `agents/verifier.py`, D32, 5 tests | Live spot checks on 1 Adobe question; workflow dev runs | **Weak wording** | The verifier gives **one verdict per answer**, not one per claim. Say "checked against the cited pages by a separate verifier". |
| 2 | Text beat images **on table questions**, 93% vs 88% | D26, row `search-vector-image` | **All 42 dev questions**, 1 image run vs 2 text runs | **Weak wording** | It wasn't a table-only subset. The gap is 2 questions. The cause was 3 misread numbers at 100 DPI. Higher DPI was never tested. |
| 3 | RAG: 86% → 93%, $1.44 → $0.94 | D24, D25, leaderboard | Dev; baseline 1 run, vector 2 runs (93%, 93%) | **OK** | 7 points = 3 questions. The change also swapped the keyword tool for search. Every RAG run (88–95%) beat 86%, and the cost cut showed in all of them. |
| 4 | Page chunking: recall@5 43% → 63% | `evals/retrieval.md`, D23 | 42 dev questions, vector, main-page scoring, deterministic (reproduced) | **Solid** | If fixed-size gets credit for any page it touches, it reaches 54%, so the gap is about 10 points. Page chunks won on 14 questions and lost on 4. |
| 5 | Router caught 42/42 out-of-scope for ~$0.01 | D33, `evals/router.py`, router rows | 42 real questions × wrong filing (+42 right filing), 2 runs | **OK** | The first prompt caught 40/42. The fix was tuned **on the same 42 pairs**. 0/42 good questions were blocked. $0.01 covers all 84 calls. |
| 6 | Harness: judge, cost, p50/p95, 20+ configs, regression gate | `evals/`, leaderboard | — | **Partly not found** | There are 20 leaderboard rows (incl. a smoke run and the accept check); "20+ eval runs" holds if you count router and retrieval runs. **No regression gate found.** The judge has **not** been checked against human labels. |
| 7 | Single agent matched multi-agent (93%) at 2–4× lower cost, ~3× lower p50 | Leaderboard, D38, D43 | Dev, 1–2 runs per pattern | **OK** | Cost: $0.94–0.97 vs $1.94–3.62 = 2.0–3.8×. p50: 6 s vs 13–19 s = **2–3×**. Multi-agent ranged 88–95%, so "no better", not "worse". |
| 8 | Memory poisoning: 3/3 → 0/7 | D30, `lessons/w2_step6_poison.py` | One planted fact, one Boeing question | **OK, tiny n** | The code check alone still lost 3/4. The "untrusted memory" prompt label did the real work. |

**Suggested rewording:** (1) "…checked against the cited pages by a separate verifier agent"; (2) "On the dev set, extracted text beat page images (93% vs 88%)"; (6) drop "regression gate", and say "20 logged eval runs".

## 5. Design decisions and trade-offs

| Choice | Picked | Alternatives | Why | What data showed |
|---|---|---|---|---|
| Output schema (D7, D8) | `Answer{reasoning, found, answer, value, unit, citations, confidence}` + validator | Free text; float confidence | Parsing broke: a regex took "2022" (the year) as revenue (w1_step6). `found=false` gives an honest way out. `reasoning` comes first, so the model works it out before committing | The validator catches invented page numbers. It can't catch a real page that doesn't support the claim; that's the verifier's job |
| Verifier (D32) | Sees only the question, answer and cited pages, plus a calculator | + analyst's reasoning; its own search | A clean context can't be talked into the answer, and a poisoned excuse can't get in through `reasoning` | It approved all 3 wrong answers (definition disagreements with gold). After a fix it accepts rounding (3/3) and still rejects bad math (3/3) |
| Chunking (D19, D23) | One chunk per page | Fixed 1024 tokens / 128 overlap | Fixed chunks cut tables in half | recall@5 63% vs 43% |
| Search mode (D25) | Vector | Hybrid + reranker | Both tested on the agent, 2 runs each | Vector 93/93% vs hybrid 95/88%. Vector is steadier and uses none of the reranker quota |
| Text vs images (D26) | Text default; images on demand | Always attach images to table pages | Measure before building | 88% images vs 93% text; misread figures |
| Router (D31, D33) | nano, 3 labels | 2 labels | A label must change the path: `analysis` turns reasoning on | 42/42 oos, 0 false blocks. Found gpt-5.4's default reasoning effort is **none** |
| Single vs multi-agent (D43, D44) | Single by default; workflow for guarantees | Handoff, concurrent, maker-checker, Magentic | Match the pattern to the task's shape | See table below |
| Judge (D14) | Numbers matched in code; gpt-5.4 judge for written answers; citations scored strictly first, nano judge only on a miss | Score numeric only; judge everything | 12 numeric questions are too few for a baseline. Strict-only undercounts (Boeing states the number on p85 too) | Reports both `citation_hit` and `citation_supported`. **Not validated against humans** |
| HITL trigger (D41) | Verifier fails twice OR confidence = low | Verifier only | Measure whether confidence predicts errors | Low = 0/42. High 92% vs medium 94%: no signal |
| Termination (D39, D46) | 4 layers: done / no progress / budget / hard timeout | Per-turn caps only | The MAF tool cap is per turn; group-chat defaults are `None` | Runaway loop in w3_step10. Wiring is still open |

**Pattern comparison (dev, 42 questions):**

| Pattern | Accuracy (runs) | $ / 42 q | p50 / p95 s | Tool calls avg |
|---|---|---|---|---|
| Single agent (vector) | 93%, 93% | 0.94, 0.97 | 6 / 12–14 | 2.7–2.9 |
| Router workflow (v2, edgar) | 90%, 90% | 2.45, 1.94 | 14 / 48–50 | 4.2–4.3 |
| Router workflow (no edgar) | 93%, 95% | 2.23, 2.36 | 14–16 / 34–39 | 3.8–4.0 |
| Handoff quick→deep | 93%, 90% | 2.03, 2.07 | 16–17 / 54–59 | 3.8–4.0 |
| Maker-checker | 88% (1 run) | 3.14 | 19 / 45 | 6.4 |
| Concurrent ×3 vote | 90% (1 run, 2 rows rerun after 429s) | 3.62 | 18 / 82 | 8.9 |

## 6. What failed or surprised me

- **The verifier approved every wrong answer.** All 3 misses disagreed with gold on a definition or a judgement call; none was an unsupported claim. A grounding check can't catch "right evidence, wrong interpretation".
- **Self-reported confidence was useless.** It never said `low` (0/42), and high and medium were equally accurate (D41).
- **Run-to-run noise.** Hybrid scored 95% and then 88% with the same config. Only 2 of 6 failures repeated across two identical runs in week 1.
- **Default reasoning was off.** gpt-5.4 ran with 0 reasoning tokens unless asked. Every early eval, including the 93%, used no reasoning (D31).
- **Vector search missed an exact number.** `598,194` ranked the wrong page first (w2_step1).
- **A bad gold label poisoned memory.** Told it was wrong by a wrong label (FinanceBench flipped Boeing's sign), the agent invented an excuse and saved it as a note (D28).
- **Poisoned memory skipped the search.** It answered 41.0% with **zero** searches and cited p77 without reading it (D30).
- **Silent failures.**
  - Hitting the tool cap still gives a confident answer (D5).
  - Handoff in mesh mode ended with no answer and no error (w3_step2).
  - After a refused approval, the agent claimed "I can't access the filesystem" (w3_step11).
- **Crashes found by evals.** A retry that broke `Answer`'s rules crashed a question (`00591`). The fix keeps the first answer.
- **The maker-checker loop never converged.** The checker added no new information, so the maker redrafted the same answer until `max_rounds` stopped it (`01290`).
- **Runaway loop.** With no `max_rounds` or termination condition, MAF warns about nothing. Only the outside timeout stopped it (w3_step10).
- **Double approval.** An older checkpoint accepted a second, opposite decision. Fixed with an `O_EXCL` decision log (D42).
- **Infrastructure.** Concurrent ×3 triggered Azure 429 rate limits (D38).
- **Unused tool.** The EDGAR MCP was called on only 1–2 of 42 questions and made no measurable difference.

## 7. Mapping to MaintainX (Generation, Document Intelligence)

| JD item | FinSight evidence | Carries over to video → SOP | Missing |
|---|---|---|---|
| Recipe prompts (system, few-shot, context) | Versioned `prompts/*.md` tied to eval runs. The cross-check prompt was rejected on data (+46% cost, +1 question, D16). The router prompt was fixed from its misses | One prompt file per entity recipe, every change measured | No few-shot experiments; no context-assembly ablation |
| Per-entity schemas + domain validators | `Answer` / `Verdict` / `Route`, a cross-field validator, an evidence-page check | An SOP schema (steps, tools, warnings, timestamps) where a validator checks every step cites a keyframe or transcript span | Only one entity type |
| Generation eval datasets + rubrics | Code match for numbers, LLM judge for text, two-step citation rubric, dev/test split by company | A by-asset or by-site split; a rubric per field | Judge not validated vs humans; no online eval |
| Multimodal context assembly | Page text vs page image, measured (D26) | Keyframes vs OCR vs transcript, the same A/B method | Only one image config (100 DPI); no video |
| Model choice + token budget per recipe | nano for routing ($0.01/84 calls); reasoning only on `analysis`; $/latency per pattern; `RunBudget` | A budget per recipe: cheap model for extraction, strong model for synthesis, each picked by eval | Budget not yet wired per question |
| Structured output, tool use, RAG | All core to the project | Same | — |
| Shipped to production | Not this project | — | **Say plainly that FinSight isn't deployed** (week 6) |
| LLM observability / cost | Tokens (fresh, cached, output), $, p50/p95 per run | Same | OTel tracing is week 4 |
| Retrieval | recall@k harness; chunker and search-mode tests | Retrieve relevant clips and frames | — |
| OCR, fine-tuning | **Not found** | — | Gap |

## 8. Likely interview questions

1. **Where does 93% come from?** Two dev runs of the single agent with vector search, 42 questions. Numbers are matched in code within 1%, written answers by a gpt-5.4 judge against gold.
2. **Is 42 questions enough?** For big effects, yes. For small ones, no. One question is 2.4 points, and identical runs move ±3 questions. So I run twice, read the failures, and call any gap under ~3 questions noise. Next steps: more runs, or a paired test per question.
3. **How do you know your judge is right?** Today I don't, beyond reading its calls. It's scoped narrowly (compare to gold only, no outside knowledge). The plan is to hand-label the dev written answers and report agreement. That's week 5 and not done.
4. **Why did multi-agent lose?** The errors were interpretation disagreements with gold, not missing evidence. Extra agents with the same model, tools and pages repeat the same view: concurrent votes were unanimous, and the checker added nothing new. So you pay 2–4× for no new information.
5. **Then why keep the workflow?** For guarantees, not accuracy. Verification always runs, and human review survives a restart. A prompt can only ask for that.
6. **Why did text beat images?** At 100 DPI the model misread 3 figures (CVS 17.47 vs 17.98). Text keeps the "—" placeholders, so columns stay countable. For scanned docs or video there's no text layer, so I'd test higher resolution and OCR+image together.
7. **How would you set a token budget per recipe?** Start from the eval: find the cheapest model and reasoning level that holds accuracy per recipe (like nano for routing, reasoning only on `analysis`). Then cap $, tool calls and wall time per run, plus a hard timeout. Record why each run ended.
8. **Why did page chunks beat fixed chunks?** Fixed chunks split financial tables and mixed them with the next page, so they stopped looking like the statement. 63% vs 43% recall@5.
9. **Vector vs hybrid?** On the agent, tied across 2 runs each. Vector was steadier and used no reranker quota. Hybrid matters for exact strings (the `598,194` case), but our failures didn't show that.
10. **What does your verifier miss?** "Right page, wrong interpretation". It approved all 3 wrong answers. It also gives one verdict per answer, not per claim.
11. **Why not route on confidence?** Measured: it never said low, and confidence didn't predict errors. Use an outside check instead.
12. **How did you stop memory poisoning?** Label injected memory as untrusted, and check in code that every cited page was actually read. The label did most of the work; the code check alone still lost 3/4.
13. **Hardest bug?** Silent ones. A capped tool loop still answers confidently, and a handoff ended with no answer and no error. I made each one visible as a field or a typed exit.
14. **How do you prevent runaway loops?** Four layers: task done → no progress → budget → hard outside timeout. MAF's group-chat defaults are `None`, so the timeout is what saved the run.
15. **How did you avoid overfitting?** Split by company. All tuning on dev; test never run. One honest leak: the router prompt was fixed on the same 42 pairs it's scored on.
16. **How does this carry over to SOPs from video?** Same loop: a per-entity schema with validators that need evidence (a timestamp or keyframe per step), a verifier that sees only the cited evidence, A/B tests on modality (OCR vs frames vs transcript), and $ and latency per recipe.
17. **What would you do differently for production?**
   - Validate the judge against humans, and add a regression gate in CI.
   - Run the held-out test.
   - Add OTel tracing.
   - Verify claim by claim.
   - Put a per-request budget on every run.
   - Run online evals on sampled traffic.
18. **What did cost depend on most?** The number of model turns. Every extra agent turn re-sends the growing context. Maker-checker and concurrent were the most expensive (6–9 tool calls).
19. **Why is the reasoning field first?** Fields are generated in order. Putting reasoning first means the model works it out before it commits to a value.

## 9. Gaps to be honest about

| Gap | One-sentence answer |
|---|---|
| No held-out test run | "Tuning was dev-only by design; the test run is the last step, so I haven't spent it yet." |
| Judge not validated vs humans | "I scoped the judge narrowly and read its calls, but I haven't measured agreement with human labels yet." |
| No regression gate | "Every change gets a dev run and a leaderboard row, but there's no automated pass/fail gate in CI yet." |
| No tracing / observability | "I track tokens, $ and latency per run; OTel spans are the next step." |
| Not deployed | "It's a local project; deployment is planned but not done." |
| Small samples | "42 dev questions and 1–2 runs per config, so I only claim differences bigger than the noise." |
| Prompt-injection test, context compaction | "Planned for weeks 4–5; the memory-poisoning test is the closest thing I've done." |
| Per-question budget not wired | "The budget middleware exists and is tested; wiring it into every run is the open item." |
| Pricing is approximate | "gpt-5.4 rates are list prices with an assumed cache discount." |

## 10. Re-run or check before the interview

- [ ] Run **one** live workflow question so you can narrate it from real output (~$0.05).
- [ ] Fix resume claims 1, 2 and 6 (wording in §4).
- [ ] Change "~3× lower p50" to "2–3×".
- [ ] Optional: re-run `evals.retrieval` to see recall@5 for yourself (cheap, deterministic).

---

## 11. What I learnt in weeks 1–3 (reminder)

**Week 1: one agent, tools, eval**
- An agent is a loop. The model asks for a tool, your code runs it, and the **whole** conversation is re-sent on every call. That's why long loops cost more.
- Structured output beats parsing. A validator is a guard the model can't talk its way past; a prompt is one it can ignore.
- At the tool cap, MAF forces a final answer and only logs it. A truncated answer looks like a good one, so the cap gets a flag (D5).
- MCP changes where the code runs, not how the model sees a tool. The model only sees a name and a description. Third-party descriptions are untrusted prompts (D13).
- Build the eval first. Without a baseline, "+2%" can't be told apart from noise (D16).

**Week 2: RAG, multimodal, memory**
- Pure vector search misses exact numbers; hybrid search exists for that.
- Chunking matters more than expected: about 20 points of recall@5.
- Measure retrieval separately (recall@k), then on the agent. The two can disagree (D25).
- Images aren't automatically better. Measure before building the full pipeline.
- Memory hurts when it replaces the source instead of pointing to it, when a wrong grader writes it, or when it leaks between eval questions.
- Defence in depth: mark memory untrusted in the prompt, and check that cited pages were read in code.

**Week 3: orchestration, termination, approvals**
- A label or agent earns its place only if it changes the path, and the eval can see the difference.
- Code picking the path (router) vs the model picking it (handoff): same accuracy, and both about 2× the single agent's cost.
- Extra agents help only when they add **new information**: a different source, model or human, or a concrete fix.
- Terminations live in layers, and the outermost (a hard timeout) must not depend on the model.
- Approve **actions** by impact × reversibility. Send **answers** to outside checks.
- The framework guards only the latest checkpoint, so idempotency is your job.
- Typed messages by default. Shared state only for single-truth facts, behind an atomic guard.
- **Single agent until the data says otherwise.**
