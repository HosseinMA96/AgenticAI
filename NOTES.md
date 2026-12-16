# FinSight — Reflection notes

Answers in your own words. Claude reviews them, gives a verdict and points out gaps; it doesn't write them.

## Week 1

### 1. Tool vs MCP tool vs agent-as-tool

When would you use each one? What does each cost you, and what does it buy you?

_Your answer:_
Tool: Simple local function. MCP: More advanced reusable function to be shared. AaaT: When task is complex and we don't want to clutter main agent context

> **Verdict: the "when" is right; the costs are missing, and "more advanced" is off.**
>
> **Claude's review (gaps):**
>
> - MCP isn't "more advanced"; it runs as a separate program. That's what makes it shareable (with other apps, even other languages). Cost: an extra process, a bit more latency, and trust (the fetch server's tool description told our agent what to do, D13).
> - The model can't tell a local tool from an MCP tool: it sees only a name and a description. MCP only changes where the code runs.
> - Agent-as-tool costs a whole extra LLM call (tokens, money, time). You pay that to get reasoning back instead of just data.

### 2. Why build the eval before tuning the prompt?

_Your answer:_
Eval: We need a benchmark foundation to evaluate against based on the improvements that we make so that stuff are measurable and have real gains (or we can measure tradeoff in different dimensions)

> **Verdict: right.** It's stated in general terms; the gaps add the concrete evidence.
>
> **Claude's review (gaps):**
>
> - Noise: two runs of the same prompt failed on different questions (only 2 of 6 overlapped). A +1 change means nothing without the baseline.
> - Gut feeling would have fooled us: the cross-check sounded like an improvement; only the eval showed +46% cost for no real gain (D16).

## Week 2

### When does memory hurt?

When either it is cluttered and not well-maintined and organized (grows without limit) or is false and wrong daa (like poisioning)

> **Verdict: right, but incomplete.** Both causes are real; the answer misses the worst failure we saw and where bad memory comes from.
>
> **Claude's review (gaps):**
>
> - Memory that stops the checking: the poisoned episode made the agent skip the search entirely (D30). Memory hurts most when it replaces the source instead of pointing to it.
> - How bad data gets in: not only attackers. Our own wrong grader (the bad gold label) led the agent to write a false note (D28 result). Who may write memory, and with what evidence, matters.
> - Correct memory can hurt too: tokens on every turn even when useless (episodes are injected each run), leakage between eval questions (why the store starts empty, D29), and staleness (true last year, false after a restatement).

## Week 3

Evidence: `evals/patterns.md` (all patterns on the full dev split).

### 1. Which pattern won, and why?

search-hybrid-rerank won since it has highest accuracy and other metrics, with lowest time and money cost. Although the workflow sailsafe also has similar accuracy but is more expensive. But we should remember that improvements even compared to other workflows (in terms of accuracy) is still within noise band so it is not very descriptive and we need better testing (e.g. unseen data and/or more data)

> **Verdict: right conclusion, wrong row.** The single agent wins: same accuracy within noise, about half the cost and time. The noise point is the most important thing here, and you got it.
>
> **Claude's review (gaps):**
>
> - `search-hybrid-rerank` is a search setting for the single agent, not an orchestration pattern, and it proves your noise point: 95% on run 1, 88% on run 2. The single-agent row in `patterns.md` is the vector setting we chose in D25 (93%, 93%).
> - The *why* is missing: the extra agents couldn't fix the misses because the misses weren't unsupported claims. They were disagreements with gold about definitions or judgement. The Verifier approved all 3 wrong answers, and 3 voters share the same model's reading (D37). A checker only helps if it brings something new: another source, tool, model or rule (D44).
> - The workflow still bought something that isn't in the accuracy column: guarantees. Out-of-scope questions get blocked, a failed check goes to a human, and every step leaves a typed record (D43). For the BCDR work, those guarantees may matter more than accuracy.

> **Reference answer — written by Claude, not the user's own words (added at the user's request, 2026-12-15):**
>
> The single agent won. Every pattern landed between 88% and 95% on 42 questions, where one question is about 2.4%, so no pattern is truly more accurate than another. With accuracy tied, cost and speed decide: the single agent costs about 2.2¢ a question and answers in about 6 s, while the workflows cost 4.6–8.6¢ and take 13–19 s. The extra agents couldn't buy accuracy because our misses weren't unsupported claims. They were disagreements with gold about a definition or a judgement call, and a Verifier, a critic or three voters running the same model on the same evidence share that same reading. The workflow did buy guarantees: out-of-scope blocking, human review of failed checks, a typed record of every step, and now a per-question budget. Those are reasons to use it, but they don't show up in the accuracy column.
>
> — Claude

### 2. When is one agent enough?

When the task is not very complex and lenghthy and we don't need extra steps like citation-checks or verification by another reviewer, and when we think context does not explode or suffer compaction (as task is huge). So simply when task is easier.

> **Verdict: right, but generic.** "Easier" is true, but it doesn't say how you'd *decide*. Your context point is a good one (agents as context isolation, book 4.12).
>
> **Claude's review (gaps):**
>
> - Make it testable (D43): one agent is enough when the steps are known and fit in one tool loop, a mistake is cheap to catch afterwards, and nothing requires an independent check or an audit trail.
> - "We don't need verification" isn't quite it: we *wanted* verification, and it still added nothing to accuracy, because our errors weren't the kind it catches. The question is whether a second agent sees something the first can't.
> - The rule our data supports: start with one agent and an eval; add an agent only when the eval shows a gap it can close. Each extra agent cost us 2–4× in $ and time (`patterns.md`).

> **Reference answer — written by Claude, not the user's own words (added at the user's request, 2026-12-15):**
>
> One agent is enough when four things hold. The steps are known and fit in one tool loop. The context fits without heavy compaction. A mistake is cheap to catch afterwards, for example by an eval or a downstream review. And nothing outside requires an independent check, a human approval or an audit trail. Add a second agent only when it sees something the first can't: a different source, tool, model or rule, or a clean context for a big sub-task. Our data shows why: the Verifier and the voters added 2–4× cost and time but no accuracy, because they had nothing new to check against. Start with one agent and an eval, and let the eval show the gap before adding agents.
>
> — Claude
