# Failure analysis (Week 4 debugging)

The working log for five failed dev questions: one at a time, slowly, with the user. It is also the failure table for the Week 4 acceptance check.

**Where we are (2026-12-31):** question 1 is done: the reference was wrong and is corrected (D64). Next: question 2, CVS capital-intensive.

## How we look at each one
1. What did the agent answer, and what does the reference say?
2. Follow the run: search → pages read → reasoning → Verifier → judge. Where did it first go wrong?
3. Root cause or only a symptom?
4. Label it with the book's §11.3 list, or "not an agent failure" (reference, judge or infrastructure).
5. Would a fix help? Anything that changes prompts or tools gets a dev run and a cost estimate first.

Book §11.3 labels: 1 instructions, 2 small models, 3 instructions don't match the model, 4 tools, 5 when to stop, 6 wrong pattern, 7 memory, 8 metacognition, 9 evals, 10 when to ask a human.

## The table

Six full dev runs from 2026-12-30 (`cache-plain-r1..r3`, `cache-key-r1..r3`). Rows are in `evals/results/20261230-2*_cache-*.json` (gitignored, on this computer only).

| # | Question | Right | Where it went wrong | Root cause | §11.3 label |
|---|---|---|---|---|---|
| 1 | `financebench_id_00585` Boeing: 2022 effective tax rate compared with 2021 | 0/6 (6/6 after the fix) | The grading: our answer matched the filing | The reference has both signs reversed | Not an agent failure (reference) |
| 2 | `financebench_id_00790` CVS: capital-intensive in 2022? | 0/6 | | | |
| 3 | `financebench_id_00494` Boeing: production rate changes for 2023 | 3/6 | | | |
| 4 | `financebench_id_01107` CVS: ongoing legal battles | 4/6 | | | |
| 5 | `financebench_id_00799` Amcor: quick ratio 2023 compared with 2022 | 5/6 | | | |

Also 5/6, not picked: `01028` American Express geographies, `00678` Boeing gross margin, `00216` Verizon quick ratio, `00215` Verizon capital-intensive.

## 1. Boeing tax rate (`00585`): evidence so far

- **Reference answer:** 0.62% in 2022, **-14.76%** in 2021 (reference page 55, the income statement).
- **Our answer (all 6 runs):** (0.6)% in 2022, 14.7% in 2021, from page 77. The Verifier approved it each time, with high confidence.
- **Filing, page 77 (tax table):** (0.6)% in 2022, 14.7% in 2021. Page 24 (summary table): (0.6)% and 14.8%.
- **Filing, page 55 (USD millions):** loss before tax 5,022 and tax expense 31 in 2022; loss before tax 5,033 and tax benefit 743 in 2021.
- **Calculated from page 55:** 31 / -5,022 = -0.62%; -743 / -5,033 = +14.76%.
- **So:** the sizes match; both signs are the opposite of the reference's. The filing agrees with our answer.
- **Judge:** failed all 6 for the signs not matching the reference. That follows its prompt (`judge_answer.md`: "Judge only against the gold answer"). The separate citation judge, which reads the cited page, said page 77 supports our answer in all 6.
- **Side note to look at:** some answers describe the signs wrongly. Plain-r1 called 2021 a benefit (right), but key-r1 called 2022 "a slight tax benefit", while the filing shows an expense of 31.
- **Fix (D64):** reference corrected in `evals/gold_fixes.json`. The same six saved answers, judged again: 6/6 correct, for 0.9¢. The agent was not run again.
- **Still open:** key-r1 passes although it wrongly calls 2022 "a slight tax benefit". The judge even repeated that mistake in its reason. It compares with the reference, which gives only the rates, so it can't catch this. Worth remembering for the Week 5 judge calibration.

## Hints for the others

- **2 (`00790`):** we say no, because yearly spending on equipment is small next to revenue. The reference says yes, because return on assets is low (1.82%). A question of judgement.
- **3 (`00494`):** failed in `cache-key-r1` (sent to a human), `cache-plain-r2` and `cache-key-r3`. The last was an Azure connection error, not the agent. The reference expects the 737, 777X and 787 (page 9).
- **4 (`01107`):** failed in `cache-plain-r3` and `cache-key-r3`.
- **5 (`00799`):** failed in `cache-key-r1`: 0.57 and 0.53, while the reference has 0.69 and 0.67. Cited the right page (52).
