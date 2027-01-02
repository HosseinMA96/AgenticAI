# Failure analysis (Week 4 debugging)

The working log for five failed dev questions: one at a time, slowly, with the user. It is also the failure table for the Week 4 acceptance check.

**Where we are (2026-12-31):** question 1 is done: the reference was wrong and is corrected (D64). Question 2 is done: an ambiguous question; the analyst now names its measure and checks another (D65). Question 3 is done: two pages seem to disagree, and the reference uses only one (D66). Question 4 is done: two fixes tried, neither kept (D67). Question 5 is done: two valid formulas (D68). All five are labelled and the follow-ups are done. The Week 4 decisions are done too (D70). Week 4 is finished; next is Week 5 in `TODO.md`.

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
| 2 | `financebench_id_00790` CVS: capital-intensive in 2022? | 0/6 (still wrong after the rule) | Choosing how to measure it | No agreed definition, and no instruction for that | Ambiguous question, not a clear agent failure; the missing rule was 1 (instructions) |
| 3 | `financebench_id_00494` Boeing: production rate changes for 2023 | 3/6 | Two runs: what to say about the 777X. One run: Azure connection error | Pages 9 and 34 seem to disagree; the reference uses only page 9 | Mostly not an agent failure (reference, infrastructure); plain-r2 left the conflict out |
| 4 | `financebench_id_01107` CVS: ongoing legal battles | 4/6 | Writing the answer: only opioids named, the rest summed up as "other matters" | The agent counts only opioids as material; the judge grades the same kind of answer both ways | Partly reference and judge; the answer could be more complete |
| 5 | `financebench_id_00799` Amcor: quick ratio 2023 compared with 2022 | 5/6 | The grading: our figures are right for our formula | Two common formulas; the answer didn't say which one it used | Not an agent failure (reference, judge); the answer now states its formula |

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

## 2. CVS capital-intensive (`00790`): evidence so far

- **Our answer:** no or "probably not" in 5 runs; key-r2 wouldn't commit. Mostly from equipment spending / revenue (0.85%).
- **Reference:** yes, from return on assets (1.82%).
- **Where the criterion comes from:** nowhere. Not in our prompts, the filing or the question, so the model picks its own.
- **The reference isn't consistent:** for Verizon (`00215`) it uses assets / revenue (2.77). The same measure for CVS gives about 0.71, which points to "no".
- **Root cause (agreed with the user):** an ambiguous question, and no instruction for what to do about that.
- **Fix (user's call):** a rule in `analyst.md`: for a term with no agreed definition, name the measure and check another. CVS and Verizon, 3 runs each (`measure-rule-r1..r3`, 36¢ including the judge).
  - CVS: 0/3, still "probably not". Every answer now gives a second measure, and it points the same way.
  - Verizon: 0/3, against 5/6 before. But all three still say "yes" with the same 16.9% of revenue.
- **Is the judge consistent?** No. Each saved Verizon answer graded 5 more times: the old six passed 27/30, the new three 12/15. The same text can pass or fail, mostly over whether the 2.77 ratio has to be there. So the 0/3 is mostly judge noise, and `00215` being 5/6 was too.
- **Full dev run with the rule** (`measure-rule-full`, one run, $1.72 with the judge): 40/42. The six earlier runs scored 37 to 41, counting Boeing with the corrected reference. Tool calls 4.3 per question (3.4 to 4.0 before), cost $1.67 (average $1.52, highest $1.73). Verizon passed; CVS still says "no" and went to a human.
- **Decision (D65):** keep the rule. The reference stays as it is, because the filing doesn't prove it wrong (D64).

## 3. Boeing production rates (`00494`): evidence so far

- **Reference:** increases for the 737, 777X and 787 (page 9).
- **Filing, page 9:** 787 to 5 per month in 2023; 737 gradually up; 777X "currently paused and is expected to resume in 2023".
- **Filing, page 34:** "we decided to pause production of the 777X-9 during 2022 and 2023". So the two pages seem to disagree about the 777X.
- **Failed runs:** key-r1 read both pages and said no reliable 777X increase; the Verifier rejected it twice and it went to a human. Plain-r2 didn't cite page 9 and only said 777X was paused. Key-r3 was an Azure connection error.
- **Passed:** plain-r1, key-r2, plain-r3, and `measure-rule-full`. All say the 777X is expected to resume in 2023.
- **User's reading of the two pages:** paused. Agreed answer style: report both pages and say they seem to disagree.
- **Did plain-r2 never find page 9, or leave it out?** Can't be proven: the eval saves tool names only, not the search words or the pages returned, and eval runs aren't traced. Most likely it read the page: in 7 of 7 test searches page 9 came back in the top 3 (the agent sees 3), and that run made 7 searches over 2 attempts.
- **Gap found and closed:** each eval row now has `tool_log`: every tool call with its arguments and the pages it returned (`evidence.tool_log`).
- **Three new runs with it** (`toollog-r1..r3`, 14¢): page 9 came back in all 8 searches. All three answers reported both pages on the 777X, without a rule for it. r1 and r3 passed; r2 failed because it added "no specific 2023 monthly 777X rate is clearly forecast".
- **Conflict rule tried (user's call):** "If two pages seem to disagree on something the answer depends on, report what each one says, with its page number. Don't silently pick one." Same question, 6 runs each (`toollog-r1..r6` without, `conflict-rule-r1..r6` with, 63¢ for all 12). Page 9 was read in all 12.

  | | Without | With |
  |---|---|---|
  | Reports both pages on the 777X | 6/6 | 4/6 |
  | Names the page numbers in the text | 1/6 | 4/6 |
  | Goes on to doubt the 2023 restart or rate | 3/6 | 0/6 |
  | Judged correct | 3/6 | 2/6 |

- **So:** the rule didn't make the agent report the conflict more often. Reporting it honestly often costs the point: 7 of the 10 answers that did were failed, because the reference ignores page 34.
- **Decision (D66):** drop the rule, keep the tool log. No full dev run. The reference stays: the filing doesn't clearly prove it wrong (D64). One more case for the Week 5 judge work.

## 4. CVS legal battles (`01107`): evidence so far

- **Reference:** yes, with three "notable" areas: usual and customary pricing, PBM (drug rebates), and controlled substances (opioids). Pages 173-174.
- **Our answer:** yes in all 7 runs (six from 2026-12-30, plus `measure-rule-full`), always with opioids as the main matter.
- **Failed** (plain-r3, key-r3, `measure-rule-full`): only because pricing and PBM weren't named.
- **But key-r2 also left those two out and passed.** So the judge isn't consistent here either.
- **Filing, page 173 (all matters):** CVS "does not believe that any of these pending matters [...] will have a material adverse effect" on its financial position. But government investigations "could be material".
- **Filing, page 175 (opioids):** the outcome "could have a material effect". Charges of $5.2 billion and $99 million in 2022.
- **Filing, page 173 (the other two):** both described. PBM practices are also under FTC and state investigation, so the "could be material" line may cover that one too.
- **User's view:** opioids alone would be fine if CVS says the others aren't important, but the best answer names the other lawsuits next to CVS's claim about them.

- **First guess at the cause, now looks wrong:** `Answer.answer` asks for "one or two sentences", so the agent drops the other lawsuits for space. Tested by allowing more sentences when an answer covers several items (`items-r1..r6`, 31¢):

  | | Before (7 runs) | With the change |
  |---|---|---|
  | Names all three areas | 3/7 | 2/6 |
  | Judged correct | 4/7 | 3/6 |
  | Average length | 89 words | 122 words |

- **More likely cause:** the agent decides only opioids are material, so it sees one item to report, and sums up the rest as "other matters". All six new answers mention CVS's claim about the rest, but four don't say what the rest are.
- **Judge again:** items-r1 named only opioids and passed; r2, r5 and r6 did the same and failed.
- That change was undone.
- **Second try, aimed at the likely cause:** a line in `analyst.md`: "If you leave items out because the filing calls them less important, name them in a few words and say what the filing claims." (`named-r1..r6`, 27¢)

  | | Before (7 runs) | Longer answers (6) | This line (6) |
  |---|---|---|---|
  | Names all three areas | 3 | 2 | 4 |
  | Names at least one of the other two | 3 | 2 | 5 |
  | Judged correct | 4 | 3 | 2 |

- **Reading it:** the behaviour moved the right way, but 6 runs are too few to be sure.
- **Judge:** r1 and r2 named all three and failed for "omitting" two of them. r5 said almost the same as r1 and passed. So the score can't measure this change.
- **Full dev run with the line** (`named-full`, one run, $1.89 with the judge): 34/42, against 37 to 41 in seven earlier runs (with the corrected Boeing reference). Answers were longer (median 40 words, 27 to 34 before). The CVS answer named neither pricing nor PBM.
  - New failures, right in all seven earlier runs: `01079` Amcor acquisitions (added that the filing reports none for 2021 and 2022), `01290` Boeing customers (left out the US government's 40% share), `00005` Corning working capital ($2,278 million, reference $831 million).
  - Some of the drop is probably grading noise: Verizon `00215` still says "yes" and Amcor `00799` gave the same 0.57 and 0.53 that passed before.
- **Decision (D67):** drop the line.

## 5. Amcor quick ratio (`00799`): evidence so far

- **Same figures every time:** all 8 full runs say it improved, from 0.53 to 0.57, citing page 52. 6 passed, 2 failed (key-r1, `named-full`).
- **Reference:** improved, from 0.67 to 0.69.
- **Both are right on page 52; they define the quick ratio differently:**
  - Ours, cash + trade receivables: (689 + 1,875) / 4,476 = 0.57; (775 + 1,935) / 5,103 = 0.53.
  - Reference, current assets minus inventories: (5,308 - 2,213) / 4,476 = 0.69; (5,853 - 2,439) / 5,103 = 0.67.
- **So the earlier suspicion was wrong:** the judge isn't passing a wrong answer. It is inconsistent about whether the figures must match.
- Only 2 of the 8 answers say which formula they used (plain-r1, plain-r2).
- **Tried: a field instead of a prompt line.** `Answer.method`, the formula used if the answer was calculated.
  - This question, `method-r1..r6` (35¢): formula given 6/6, judged correct 6/6. All six needed a second attempt (4 of 8 before).
  - Full dev run `method-full` ($1.87 with the judge): 39/42, inside the usual 37 to 41. `method` was filled in for 23 of 23 answers that used the calculator, and 3 of 19 that didn't. 5 retries (2 to 6 before). The three wrong answers are questions 2, 3 and 4 above.
- **Since solved:** the Verifier now sees `method` and checks it (D68).
- **Not solved:** we don't know why it rejects first attempts here: the eval saves only the final verdict.
- **Eval problem found:** the first `method-full` run crashed and saved nothing. Its output had been thrown away, so the cause is unknown. In the code, an error in the judge stopped the whole run, and results were only saved at the end. Both fixed: an answer that can't be graded is kept and left out of the accuracy (`score_errors`), and each row is saved as it finishes (`.partial.jsonl`, deleted after a clean run).
- **Decision (D68):** keep the field, for transparency and not for accuracy. The workflow now rejects an answer that used the calculator but gives no method.

## Why does the Verifier reject first answers?

Full dev run `verifier-method-full` (2027-01-01, $1.77 with the judge): 41/42, only CVS `00790` wrong. 5 questions needed a retry (2 to 6 before), 2 went to a human. Every verdict is now saved, so we can read the reasons.

- **All 5 first rejections are about opinion or description, none about a wrong figure.** `00438` Adobe, `00684` Amcor, `00723` and `00720` American Express, `00678` Boeing. In 4 of the 5 the rejected sentence says whether the metric is useful; in `00723` it calls AmEx a "bank holding company".
- **The questions ask for that opinion** ("if this isn't a useful metric, say so and explain why"). The Verifier's prompt says a written answer "says nothing the pages don't back up". The two instructions conflict. Book label 1 (instructions).
- **The new code check misfired once:** `00720`, attempt 2. The agent used the calculator, but the answer gives only figures read from the page, so there was no formula to state. It went to a human for that.
- Amcor `00799` passed first time in this run, so we still haven't seen why it is often rejected.
- **Tried (user's call): a judgement rule in `verifier.md`.** If the question asks for a judgement, the answer may give one the pages don't state, as long as its reasons are on the pages. Tested with `evals/opinion_test.py` on the 5 rejected first answers, one round each ($1.12 for all the tests):

  | | Strict rule | Judgement rule |
  |---|---|---|
  | Opinions rejected, Verifier gets the final answer's pages | 3 of 5 | not run |
  | Opinions rejected, Verifier gets every page the agent had read | 1 of 5 | 1 of 5 |
  | Opinions resting on a made-up fact, rejected | 5 of 5 | 5 of 5 |
  | Older planted mistakes accepted (`verifier_test written`) | 0 of 20 | 0 of 20 |

- **So the conflict between the instructions is not the main cause.** With more pages, the strict Verifier accepts 4 of the 5 answers it had rejected. More likely, the analyst states facts from pages it read but didn't cite, and the Verifier only sees cited pages. Not proven: the citations of rejected answers aren't saved, and each case ran once.
- The one still rejected (`00684`) reads as if Amcor's management prefers Adjusted EBIT margin, which the pages don't say. A fair rejection.
- **Decision (D69):** drop the rule. Each saved verdict now has the pages the answer cited, so the next full run can confirm or rule out missing citations.
- **Misfire fixed:** the `method` check runs on the first attempt only, so it can cost a retry but never a human review.
- **Full dev run with citations saved** (`citations-full`, $1.85 with the judge): 38/42, 7 questions retried, 3 sent to a human. `method` was given in 26 of 26 answers that used the calculator.

  | Question | Why the first answer was rejected | First answer graded | Final answer graded |
  |---|---|---|---|
  | `00438` Adobe margin | opinion: why the metric is useful | right | right |
  | `00799` Amcor quick ratio | opinion: how central the metric is | wrong (same 0.53 and 0.57 as the final) | right |
  | `00215` Verizon capital-intensive | judgement: no threshold in the filing | right | right |
  | `00790` CVS capital-intensive | judgement: no benchmark in the filing | wrong | wrong, to a human |
  | `00723` AmEx margin | suggests better metrics the cited pages don't name | right | right |
  | `00517` Boeing categories over 20% | read "categories" as business segments | right | **wrong**, to a human |
  | `00494` Boeing production rates | pages 9 and 34 disagree | right | **wrong**, to a human |

- **Missing citations don't explain these.** At most one fits in part: for `00723`, credit losses are on pages it read but didn't cite, and return on equity wasn't found on any page it read by a word search.
- **Opinion and judgement are the biggest group** (4 of 7, plus `00723` in part). So the first explanation, conflicting instructions, looks right after all, and D69 was decided on a weak test: old rejected answers, with more pages than the Verifier normally sees.
- **In this run the retry did harm:** it turned two right answers wrong, and fixed none in substance (`00799` is the judge grading the same figures differently).
- **Judgement rule tested again, fairly** (`evals/opinion_test.py`, 94¢): the same 7 first answers with the pages they cited, 3 rounds each.

  | Rejected | Strict | Judgement rule |
  |---|---|---|
  | `00438` Adobe | 3/3 | 3/3 |
  | `00799` Amcor | 3/3 | 3/3 |
  | `00790` CVS | 3/3 | 1/3 |
  | `00215` Verizon | 0/3 | 0/3 |
  | The other three (`00723`, `00517`, `00494`) | 6/9 | 7/9 |
  | Made-up facts | not run again | 10/10 |

- **So the rule helps with CVS only.** Adobe and Amcor are still rejected, because the analyst's *reasons* come from general knowledge ("mature, high-gross-margin software company", "inventory and trade payables are normal operating items"), not from the cited pages.
- **The Verifier is also inconsistent:** the strict prompt rejected `00215` in the full run and 0 of 3 times here; `00517` was rejected 1 of 3 times.
- **Decision (D69):** leave the Verifier strict and stop here (user's call). Open for Week 5: is the retry worth its cost?

## Lessons for BCDR

- **Check the reference and the judge before fixing the agent.** All five failures looked the same (marked wrong), but in two of them our answer was right or defensible. Follow the run from the start and find the first wrong step. (D70)
- **Save each run's searches and pages from day one.** Without them we couldn't prove whether one Boeing run never found page 9 or left it out.
- **Need something every time? Make it a required field, not a prompt line.** If a report must always list certain things, give the output its own field, such as `other_matters`, so code can check that it's filled in. A prompt line is a request; a required field is much harder to skip. (From question 4: with a line asking the agent to name the other lawsuits, 1 of 6 answers still named none and another missed one.) Tried in question 5 with `Answer.method`: filled in for 23 of 23 answers that used the calculator (D68). Code can check that the field is filled in, not that the list is complete.

## Hints for the others

- **2 (`00790`):** we say no, because yearly spending on equipment is small next to revenue. The reference says yes, because return on assets is low (1.82%). A question of judgement.
- **3 (`00494`):** failed in `cache-key-r1` (sent to a human), `cache-plain-r2` and `cache-key-r3`. The last was an Azure connection error, not the agent. The reference expects the 737, 777X and 787 (page 9).
- **4 (`01107`):** failed in `cache-plain-r3` and `cache-key-r3`.
- **5 (`00799`):** failed in `cache-key-r1`: 0.57 and 0.53, while the reference has 0.69 and 0.67. Cited the right page (52). In `measure-rule-full` the same 0.57 and 0.53 **passed**, so the judge may be letting a wrong answer through: check this first.
