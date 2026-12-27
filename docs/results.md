# Results in detail

The short version is in the [README](../README.md#results).

Two copies of a simulated bank process the same applications. One is clean and one has a hidden fault. Comparing them gives the true list of changed decisions, and Recourse is scored against it. The applications are real and public, from the [Home Mortgage Disclosure Act](https://ffiec.cfpb.gov/data-browser/). Their file gives only the year, so exact times are simulated.

The loan model learned from half of the Vermont 2023 data, and Vermont was used for building. The tables below are from New Hampshire 2024, which the model never saw. Fault sizes, dates and supplier share were fixed before the first run.

## The blind test

Recourse got only its own records, with a random fault hidden in them. It had to notice, name the cause, find the people and send the repairs. There were 200 runs of 4,000 applications in eight states it had never seen, with random kinds, sizes, dates and suppliers. [The rules](blind-test.md) were pushed before the first run, and nothing was changed afterwards. [Every run](blind-results.json) is published.

| Runs that harmed someone | Noticed | Right cause, nothing else blamed | Harmed people repaired, average run | Everyone repaired, nobody wrongly |
|---|---|---|---|---|
| **All 149** | 95% (91 to 98) | 65% (57 to 72) | **70% (62 to 77)** | **55% (47 to 63)** |
| One fault with a known repair, 78 | 100% (95 to 100) | 91% (83 to 96) | 93% (86 to 98) | 77% (66 to 85) |
| Two of those at once, 32 | 100% (89 to 100) | 81% (65 to 91) | 94% (84 to 99) | 69% (51 to 82) |
| A fault that no fault file can describe, 39 | 82% (67 to 91) | 0% | 3% (0 to 9) | 0% (0 to 9) |

The brackets are 95% intervals. The other 51 runs harmed nobody. This was the first of five blind tests. The other four follow, and each tests a change made because of the one before.

- **Faults outside its list were the main weakness,** which led to the third test. A missing, capped, shifted or stuck value was usually noticed, but Recourse has no way to describe it, so a person must take over. It missed the one run where the debt ratio went missing, because the monitor does not watch that field.
- **A real change in applicants fooled it,** which led to the second test. All 10 such runs raised an alarm, and in 6 the rules "corrected" healthy data and offered a new decision to 51 people who were never harmed. Here a person would have to say no. The other 22 runs with nothing wrong raised no alarm.
- **Even with faults it knows, 28 of 110 runs were imperfect.** In 12 of them it missed at most one person. In 5 it repaired nobody.
- In all, 71 people in 16 runs were offered a new decision without being harmed. Recourse did not crash in any run.
- Only the rules were used. The AI investigator has not taken this test.

## The second blind test: when applicants really change

A unit error moves one input. When different people apply, several inputs move together, and one of them can look like a unit error by chance. So the rules now believe a unit error or a swap only if the same supplier's other inputs look normal in the same period. This was built on Vermont. [New rules](blind-test-2.md) were pushed before 150 runs in six more unseen states, and [every run](blind-results-2.json) is published. Both versions judged the same records:

| | Before | After |
|---|---|---|
| Blamed a fault when applicants had really changed, 48 runs | 6 (12%, 6 to 25) | **1 (2%, 0 to 11)** |
| Named exactly the right causes, 72 runs with known faults | 57 (79%, 68 to 87) | **55 (76%, 65 to 85)** |

- **No healthy person was offered a repair** in the 48 runs with real changes. An alarm was still raised in 37 of them, because something did change. A person sees it, with no fault suggested.
- **The new rule costs some real repairs.** In 2 runs it rejected a real fault that the old rule had named. Those two hurt 416 people, and 30 of them were repaired.
- **The intervals overlap,** so the size of the gain is uncertain. No run got worse on real changes.
- Over the 81 runs that harmed someone, 69% of harmed people were repaired in an average run (56 to 80). For faults outside its list it was still 0%. In 5 runs with known faults, 18 people were offered a repair without being harmed.

## The third blind test: when the right values are lost

If a value was missing, stuck, capped or drifting, the record does not hold the right one, and no correction exists. Recourse can now say so. Whoever was refused goes to a specialist. Whoever was approved cannot have been harmed, and is left alone. The rules suggest this only if one input of a supplier moved and no correction explains it. [The rules of the test](blind-test-3.md) were pushed before 150 runs in six more unseen states, and [every run](blind-results-3.json) is published.

| Runs that harmed someone | Harmed people repaired, average run | Repaired or sent to a specialist, average run | Sent to a specialist | Of those, harmed |
|---|---|---|---|---|
| Right values lost, 51 | 1.5% (0 to 6) | **87% (77 to 96)** | 9,352 | 4,542 |
| One fault with a correction, 42 | 73% (56 to 87) | 91% (79 to 99) | 819 | 173 |
| Two of those at once, 18 | 93% (78 to 100) | 93% (78 to 100) | 0 | 0 |

- **A specialist is the start of a repair, not the end.** About half of the people sent there had been harmed, so the other half is work for nothing.
- **In 5 of the 51 runs nobody was helped.** Four of these faults raised no alarm.
- **Real changes still fool it sometimes.** In 3 of 24 such runs it suggested a fault. Two of them would have offered 25 healthy people a repair, and one would have sent 57 to a specialist. A person has to say no.
- In all, 45 people in 12 runs were offered a new decision without being harmed. Recourse did not crash in any run.
- The states and the mix of faults differ from the first test, so the two cannot be compared exactly.

## The fourth blind test: fewer people sent to a specialist for nothing

Recourse now tries the usual values of the lost input, taken from the healthy period. Someone who would be refused with every one of them is not sent to a specialist. [The rules of the test](blind-test-4.md) were pushed before 150 runs in six more unseen states, and [every run](blind-results-4.json) is published. Each run was recalled both ways. The table covers the 81 runs with lost values that harmed someone.

| | Sent to a specialist | Of those, harmed | Repaired or sent to a specialist, average run |
|---|---|---|---|
| Without the usual values | 14,125 | 6,381 (45%) | 78.9% (68 to 89) |
| With the usual values | **8,854** | 6,377 (72%) | 78.7% (68 to 88) |

- **Needless referrals fell by 68%,** from 7,744 to 2,477. Four harmed people were missed: their true value would have got them approved, but none of the usual ones would.
- **Fewer harmed people got help than in the third test,** 79% against 87% in an average run. The usual values explain 0.2 points of that. The states and faults were different, and the intervals overlap.
- **In 15 of the 81 runs nobody was helped.** Ten of these faults raised no alarm.
- In none of the 18 runs with a real change did it suggest a fault. The third test had 3 in 24, and nothing was changed to fix that, so it may be luck.
- In all, 10 people in 5 runs were offered a new decision without being harmed. Recourse did not crash in any run.

## The fifth blind test: fewer silent faults, fewer false suspicions

Two weaknesses were left. The monitor missed values stuck at an ordinary number and errors in only a few records, and the rules sometimes blamed a fault when the applicants had really changed. The monitor now also looks for one value that repeats too often and for values outside everything seen before. The rules suggest an input fault only if the evidence is clearly stronger than an alarm needs. [The rules of the test](blind-test-5.md) were pushed before the data for six more states was downloaded. The old and the new version were given the same applications and faults.

Such mistakes are rare, so the first two rows below come from 2,100 runs that stop after the alarms and the causes. The last two come from 150 runs that go all the way to the repairs.

| | Before | After |
|---|---|---|
| Lost values that harmed someone, but raised no alarm, 564 runs | 67 (12%, 9 to 15) | **7 (1%, 1 to 3)** |
| Real changes in applicants blamed on a fault, 1,200 runs | 61 (5%, 4 to 6) | **32 (3%, 2 to 4)** |
| Harmed people repaired or sent to a specialist when values were lost, average of 54 runs | 84% (71 to 94) | **93% (87 to 98)** |
| Runs with lost values where nobody was helped, of 54 | 5 | **0** |

- **Alarms on real changes went up,** from 68% to 78% of those runs, because the monitor is more sensitive. Something did change, so a person should look, but no fault is suggested. With nothing wrong there was no alarm in 312 runs.
- **Faults with a correction did not change.** The right cause was named in 18 of 22 runs with one such fault and in 9 of 11 with two, before and after. In an average run with one, 86% of harmed people were repaired (65 to 100).
- **A few people were still contacted for nothing.** In 8 runs, 23 people were offered a new decision without being harmed (25 in 9 runs before). Of the 4,210 people sent to a specialist when values were lost, 2,877 had been harmed. Real changes sent 74 more for nothing (136 before).
- **The recipes for the faults are the same as before,** and the new code was built on them. Only the states are new, so other kinds of fault may do worse. The intervals of the first two rows are a little too narrow, because runs within a state share applicants.
- Every run is published: from alarms to causes [before](many-results-5-before.json) and [after](many-results-5.json), and to the repairs [before](blind-results-5-before.json) and [after](blind-results-5.json). Recourse did not crash in any run.

## Finding who was harmed when the fault is known

| Fault | Exposed | Touched | Changed | Harmed | Found | Flagged correctly | Reruns avoided |
|---|---|---|---|---|---|---|---|
| Income sent weekly | 401 | 377 | 149 | 149 | 149 of 149 | 149 of 149 | 86.5% |
| Loan-to-value as a fraction | 401 | 383 | 27 | 15 | 15 of 15 | 15 of 15 | 86.3% |
| Cutoff 0.60, not 0.50 | 2,800 | 2,800 | 117 | 117 | 117 of 117 | 117 of 117 | 0% |
| Older model released | 2,800 | 2,800 | 207 | 51 | 51 of 51 | 51 of 51 | 0% |
| Harmless re-release | 2,800 | 2,800 | 0 | 0 | none to find | nobody flagged | 0% |

- **These scores assume the fault file is right.** With a start date set too early, a Vermont recall wrongly flagged 3 people.
- **Two faults at once:** 291 of 291 harmed people, and nobody wrongly flagged. The first version repaired one fault at a time and found 271. That was fixed after seeing the result, so the new figure is a repeat and not a blind test. The 623 at the top is this pair plus the four faults in the table.
- "Reruns avoided" compares with replaying everyone in the time window. A cutoff or model fault touches everyone, so there is nothing to skip.
- **Retraining is harder.** With nothing wrong, one clean model blamed the fault for 322 people in Vermont. Requiring five to agree cut that to 71. With the training labels corrupted, 1,433 answers really changed. All five agreed on 1,214, of which 3 were wrong, and 15 real changes were missed. The rest were split and go to a person.

## Finding the cause

These runs were made before the changes that followed the blind tests, and the AI has not been run again since.

Eleven situations, three runs each with different unrelated notes. A run counts only if every real cause is named with the right correction and nothing else is blamed. New Hampshire (NH) was run once with the code frozen, so it is the fair test. Vermont (VT) was used for building, so its scores flatter the AI.

| Situation | Latest change, NH | Rules, NH | **AI, NH** | Rules, VT | AI, VT |
|---|---|---|---|---|---|
| Income in the wrong unit | 1 | 3 | **2** | 3 | 3 |
| Loan-to-value as a fraction | 2 | 3 | **3** | 3 | 3 |
| Wrong approval cutoff | 2 | 3 | **3** | 3 | 3 |
| Wrong model version | 3 | 3 | **2** | 3 | 2 |
| Harmless re-release (no alarm, so nothing is asked) | 3 | 3 | **3** | 3 | 3 |
| Real change in applicants | 0 | 3 | **3** | 3 | 3 |
| Two faults at once | 3 | 3 | **3** | 3 | 2 |
| Income in another currency | 2 | 0 | **3** | 3 | 3 |
| Income and loan amount swapped | 2 | 3 | **3** | 3 | 3 |
| Misleading notes | 0 | 3 | **1** | 3 | 3 |
| Planned cutoff change | 0 | 0 | **3** | 0 | 3 |
| **Total of 33** | **18** | **27** | **29** | **30** | **31** |

- **The AI's lead over the rules is two runs, too small to call it better.** The two fail in different places. The AI understood that a committee had approved a cutoff change, where the rules would have wrongly flagged 164 people.
- **All four New Hampshire misses were real faults that the AI called intended.** Its recall would then find nobody. The rules named the right cause in all four, so the console shows both answers. A person who agrees that a change was intended must then give a reason, which goes into the signed log. No run has measured whether this helps.

## A second kind of decision: comment moderation

The same recording, recall, approval and evidence code also runs on an AI that removes toxic comments. Only one file, [`recourse/comments.py`](../recourse/comments.py), knows about comments. The model is a public one, [MiniLMv2-toxic-jigsaw](https://huggingface.co/minuva/MiniLMv2-toxic-jigsaw). A comment is harmed if it was removed but should have stayed, and the platform is told to reconsider it, which puts it back.

The comments are real ones from [Civil Comments](https://huggingface.co/datasets/google/civil_comments). Half of the test split was used for building. These figures come from the other half, scored once with the code frozen. Each row is 3,000 comments, and the fault hit 1,500 of them or one source's share of those.

| Fault, given to Recourse | Wrongly removed | Put back | Put back by mistake |
|---|---|---|---|
| The quoted comment was joined to the reply, so people were judged on someone else's words | 10 | **10** | 0 |
| Cutoff 0.2, not 0.5 | 68 | **68** | 0 |
| A stricter model, meant for another site | 106 | **106** | 0 |
| Replies cut to 40 letters | 19 | none, 38 went to a specialist, with all 19 among them | 0 |

- **Every decision replayed to exactly the same score,** 12,000 of 12,000, and the verifier accepted all four evidence files. This was measured on one Mac.
- **The monitor raised an alarm for all four faults,** and none in 50 shuffled runs with nothing wrong.
- **Lost text cannot be repaired from the record,** so a specialist gets it. The first version sent 834 comments, and 796 of them had never been removed. Now only removed ones go. That was fixed after seeing the result, so the last row is a repeat on the same comments. The other rows did not change.
- **The fault file was given.** The rules can suggest a wrong cutoff or model for comments, but not a joined or shortened text.
- The dataset does not say which comment a reply answers, so the quoted comments were picked at random.

## Surviving crashes

Two workers repaired a case of 581 people while a script killed them at random with `kill -9`, then started replacements:

| | Bank ignores repeated keys | Bank does not (control) |
|---|---|---|
| Rounds | 8 | 2 |
| Workers killed in the middle of a job | 48 | 12 |
| Remedies owed | 4,648 | 1,162 |
| Remedies lost | 0 | 0 |
| Remedies doubled | **0** | **8** |
| Sent again after a crash | 31 | 8 |

**Recourse may send a remedy twice after a crash**, because it cannot know whether the bank acted before the worker died. A bank that does not check keys would act twice, as the control shows.

## Catching edits

| What was changed | Rejected |
|---|---|
| One value, hash or entry in a real file: edited, removed, repeated or moved | 449 of 449 |
| One column of a decision in the database, before export | 9 of 9 |
| A case that broke a rule, in a log signed with the real key | 29 of 29 |
| A record and its log entry, with the log signed again | Only when given an earlier checkpoint |

Someone who controls the database and the vault could rewrite the log and sign it again. Only a checkpoint saved earlier exposes that. Checkpoints are published by hand in [recourse-checkpoints](https://github.com/vid6848/recourse-checkpoints).

Encryption and the log raised the median time for a decision from 1.7 to 2.9 ms on one Mac, and cut decisions a second from about 1,450 to 730.
