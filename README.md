# Recourse

[![Tests](https://github.com/vid6848/Recourse/actions/workflows/tests.yml/badge.svg)](https://github.com/vid6848/Recourse/actions/workflows/tests.yml)

**A recall system for bad AI decisions.**

**[Try it in your browser](https://vid6848.github.io/Recourse/)**. The website plays back a recording of a real run, so there is nothing to install.

When a company finds out its AI was wrong, rolling back the model fixes tomorrow's decisions. The people it wrongly rejected yesterday stay rejected. Recourse finds them, works out what the answer should have been, repairs each case with human approval, and leaves proof that anyone can check.

![The homepage: "Recall bad AI decisions" beside a moving line of decision letters. One refused by mistake has turned over and now reads "Recalled"](docs/home.jpg)

| Test | Result |
|---|---|
| Blind test: harmed people repaired when nobody said what broke, average of 149 runs in 8 new states | **70%** (95% interval 62% to 77%). It was 93% for the kinds of fault Recourse has a repair for, and 3% for the others |
| Third blind test: harmed people who got help when the right values were lost, average of 51 runs in 6 more states | **87%** (77% to 96%), nearly all through a specialist. About half of the people sent to one had been harmed |
| Fourth blind test: people sent to a specialist for nothing, 81 runs with lost values in 6 more states | **2,477**, down from 7,744. It cost 4 of the 6,381 harmed people their referral. In an average run 79% (68% to 88%) of harmed people got help |
| Harmed people found when Recourse was told the fault | **623 of 623**, nobody wrongly flagged |
| Repairs lost or doubled while workers were killed 48 times | **0 of 4,648** |
| Edits to an evidence file caught | **449 of 449** |
| Causes named correctly by the AI | **29 of 33**. Fixed rules got 27, blaming the latest change got 18 |

The faults were planted in real US mortgage applications, and the bank is simulated. The people in the second row had four known faults and one pair whose cause the rules worked out. [Results](#results) gives the conditions and the misses.

## Why this matters

- **Wells Fargo:** an error in an underwriting tool ran from 2010 to 2018. About 870 customers were wrongly denied help with their loans, and about 545 lost their homes ([Fortune](https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/)).
- **Equifax:** coding errors in a scoring server underscored over 600,000 people by 10 or more points ([US regulator's order](https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf)).

After a fault like this, a company must answer four questions. Who was affected? Whose result would have been different? What do we owe them? Can we prove we fixed it?

## How it works

| Step | What happens |
|---|---|
| **1. Record** | Every AI decision is saved with its encrypted inputs and exact model, code and settings |
| **2. Diagnose** | A monitor raises alarms, an AI investigator suggests what broke, and code tests each suggestion |
| **3. Replay** | Affected decisions are rerun with the fault removed |
| **4. Repair** | Each harmed person gets a proposed remedy, which two people must approve |
| **5. Prove** | A signed evidence file is exported, and a separate program verifies it |

Contacting everyone would be wasteful. Contacting only those who complain would miss most victims. Recourse narrows the group in stages:

```mermaid
flowchart LR
    A["<b>Exposed</b><br/>Decided while the<br/>fault was live"] --> B["<b>Touched</b><br/>Inputs or model<br/>really differed"]
    B --> C["<b>Changed</b><br/>Replay gives a<br/>different answer"]
    C --> D["<b>Harmed</b><br/>The error went<br/>against the person"]
    B -.-> E["<b>Cannot tell</b><br/>A person reviews it"]
```

If a decision's inputs, model and settings are all the same after the fix, its answer must be the same too, so Recourse skips the rerun.

## Run the demo

You need Docker, [uv](https://docs.astral.sh/uv/), [Go](https://go.dev/dl/) 1.27 or later and [Node.js](https://nodejs.org) 22.12 or later.

```bash
git clone https://github.com/vid6848/Recourse.git && cd Recourse
./demo.sh
```

The script makes the vault's passwords in `.env`, starts PostgreSQL and the vault, downloads the public applications, builds the console and opens http://127.0.0.1:8000. You can run it again: it keeps `.env`, and without that file the records cannot be read. Ctrl+C stops the demo, and `docker compose stop` stops the database and the vault.

Choose **Open the console** and click through it:

1. Send the healthy applications, then break supplier B's income feed.
2. Check for problems. The monitor fires, and the AI's and the rules' answers appear.
3. Open a case. The rings narrow from the 1,053 people exposed to the 409 harmed.
4. Approve the repairs under two other names.
5. Kill a worker while the repairs go out. Another one takes over its batch.
6. Verify the evidence, edit an old record, and watch the verifier reject it.

![One closed case: all 409 people who were wrongly turned down now shown in purple](docs/console.jpg)

No AI model runs in the demo. The AI's answer is a real reply saved from a scored run on the same applications, and code tests it again on the new records. The demo empties its own two databases each time it starts.

`uv run pytest` runs the tests. [Running each part by hand](docs/running.md) covers recalls, the investigator, evidence files and repeating the results.

## Architecture

```mermaid
flowchart LR
    APP["Simulated bank"] -->|application| API["API<br/>FastAPI"]
    API --> MODEL["Loan model<br/>XGBoost"]
    API <--> PG[("PostgreSQL<br/>decisions, jobs,<br/>cases, audit log")]
    API <-->|"wrap keys, sign"| BAO["OpenBao<br/>vault"]
    PG <-->|"claim jobs"| W["Replay workers<br/>2 or more"]
    W <-->|"unlock for open cases"| BAO
    INV["AI investigator"] <-->|"theories and<br/>test results"| API
    UI["Console<br/>React"] <--> API
    API -->|"approved remedy"| APP
    API -->|"evidence file"| VER["Verifier<br/>Go"]
```

The API, workers and investigator are one Python codebase started in different modes. PostgreSQL also acts as the job queue, so there is no separate message system to run.

| Need | Choice | Why |
|---|---|---|
| Backend | Python, FastAPI | Replay must run the same feature code as the live model |
| Loan model | XGBoost | Strong on tables, light and repeatable |
| Comment model | MiniLM on PyTorch | Public and small. Installed only if you use it |
| Database, queue and log | PostgreSQL | One system to run, with real transactions |
| Vault | OpenBao | Open-source fork of HashiCorp Vault |
| Investigator | Qwen3.8 27B on vLLM | An open model that a company can run itself |
| Verifier | Go | A single program that shares no code with the system it checks |
| Console | React, TypeScript, Three.js | Case review, approvals and the explanation of the idea |

## The important parts

**Decision capsule.** This record holds the encrypted inputs, fingerprints of the model and feature code, the cutoff, the score, the answer and a sequence number. It is saved in the same transaction as the decision. If saving fails, no decision is returned, because an unrecorded decision could never be recalled.

**Fault file.** Every fault uses one small, strict format that cannot contain code. Overlapping faults go in one file and are repaired in one case.

```yaml
kind: unit_error
field: income
where: { supplier: B }
window: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }  # excludes the end
correction: { multiply_by: 12 }
```

**Replay workers.** Workers claim small batches from PostgreSQL. A claim expires if its worker dies, and another worker takes over. Every decision is first replayed *unchanged*. If that does not reproduce the original score, it is marked "cannot tell".

**Remedies.** A harmed person is offered reconsideration, and a "cannot tell" case goes to a specialist. If the right value is lost, only people who got the worse answer go there, and only if some usual value of that input would have given them the better one. Three rules are fixed in code: people wrongly approved are reported and left alone, whoever proposes a batch cannot approve it, and each remedy has a unique key so that the bank can ignore a repeat.

**Retrained models.** If bad data was used in *training*, the fix is a new model, and two good retrainings can still disagree about borderline people. Recourse trains five clean models and blames the fault only when all five disagree with the original decision. Split votes go to a person.

**AI investigator.** It reads the monitor's alarms, which hold typical values rounded to two figures, and the notes the business wrote about its own changes. It never sees one person's data, and it cannot open a case, approve or pay anything. It names a cause from a fixed list, and code tests that cause on the records. The one answer code cannot test is "this change was intended", so a person has to check it.

**Audit log.** Each decision's fingerprint and each case event go into a Merkle tree, a structure in which editing an old entry changes the root hash. The vault signs checkpoints of it.

**Evidence file.** One file per closed case holds the fault, each decision's number and ring, the approvals, the remedies sent and a proof that each entry is in the signed log. It names the approvers and holds no application IDs or inputs. The verifier recounts the rings itself.

## Security

- **A key for each person.** Destroying a key makes that person's record unreadable, and a recall then reports "cannot tell". An old database backup would bring the key back.
- **Access to open cases only.** Workers can unlock people in cases that are still replaying, and nobody else.
- **Fingerprints of encrypted records.** A plain hash of an income could be guessed. The encryption is random, so a hash of the encrypted record cannot be.

The log proves that records were not changed after they were saved. It cannot prove that the original input was true or that the clean model was fair.

## Results

Two copies of a simulated bank process the same applications. One is clean and one has a hidden fault. Comparing them gives the true list of changed decisions, and Recourse is scored against it. The applications are real and public, from the [Home Mortgage Disclosure Act](https://ffiec.cfpb.gov/data-browser/). Their file gives only the year, so exact times are simulated.

The loan model learned from half of the Vermont 2023 data, and Vermont was used for building. The tables below are from New Hampshire 2024, which the model never saw. Fault sizes, dates and supplier share were fixed before the first run.

### The blind test

Recourse got only its own records, with a random fault hidden in them. It had to notice, name the cause, find the people and send the repairs. There were 200 runs of 4,000 applications in eight states it had never seen, with random kinds, sizes, dates and suppliers. [The rules](docs/blind-test.md) were pushed before the first run, and nothing was changed afterwards. [Every run](docs/blind-results.json) is published.

| Runs that harmed someone | Noticed | Right cause, nothing else blamed | Harmed people repaired, average run | Everyone repaired, nobody wrongly |
|---|---|---|---|---|
| **All 149** | 95% (91 to 98) | 65% (57 to 72) | **70% (62 to 77)** | **55% (47 to 63)** |
| One fault with a known repair, 78 | 100% (95 to 100) | 91% (83 to 96) | 93% (86 to 98) | 77% (66 to 85) |
| Two of those at once, 32 | 100% (89 to 100) | 81% (65 to 91) | 94% (84 to 99) | 69% (51 to 82) |
| A fault that no fault file can describe, 39 | 82% (67 to 91) | 0% | 3% (0 to 9) | 0% (0 to 9) |

The brackets are 95% intervals. The other 51 runs harmed nobody. This was the first of four blind tests. The other three follow, and each tests a change made because of the one before.

- **Faults outside its list were the main weakness,** which led to the third test. A missing, capped, shifted or stuck value was usually noticed, but Recourse has no way to describe it, so a person must take over. It missed the one run where the debt ratio went missing, because the monitor does not watch that field.
- **A real change in applicants fooled it,** which led to the second test. All 10 such runs raised an alarm, and in 6 the rules "corrected" healthy data and offered a new decision to 51 people who were never harmed. Here a person would have to say no. The other 22 runs with nothing wrong raised no alarm.
- **Even with faults it knows, 28 of 110 runs were imperfect.** In 12 of them it missed at most one person. In 5 it repaired nobody.
- In all, 71 people in 16 runs were offered a new decision without being harmed. Recourse did not crash in any run.
- Only the rules were used. The AI investigator has not taken this test.

### The second blind test: when applicants really change

A unit error moves one input. When different people apply, several inputs move together, and one of them can look like a unit error by chance. So the rules now believe a unit error or a swap only if the same supplier's other inputs look normal in the same period. This was built on Vermont. [New rules](docs/blind-test-2.md) were pushed before 150 runs in six more unseen states, and [every run](docs/blind-results-2.json) is published. Both versions judged the same records:

| | Before | After |
|---|---|---|
| Blamed a fault when applicants had really changed, 48 runs | 6 (12%, 6 to 25) | **1 (2%, 0 to 11)** |
| Named exactly the right causes, 72 runs with known faults | 57 (79%, 68 to 87) | **55 (76%, 65 to 85)** |

- **No healthy person was offered a repair** in the 48 runs with real changes. An alarm was still raised in 37 of them, because something did change. A person sees it, with no fault suggested.
- **The new rule costs some real repairs.** In 2 runs it rejected a real fault that the old rule had named. Those two hurt 416 people, and 30 of them were repaired.
- **The intervals overlap,** so the size of the gain is uncertain. No run got worse on real changes.
- Over the 81 runs that harmed someone, 69% of harmed people were repaired in an average run (56 to 80). For faults outside its list it was still 0%. In 5 runs with known faults, 18 people were offered a repair without being harmed.

### The third blind test: when the right values are lost

If a value was missing, stuck, capped or drifting, the record does not hold the right one, and no correction exists. Recourse can now say so. Whoever was refused goes to a specialist. Whoever was approved cannot have been harmed, and is left alone. The rules suggest this only if one input of a supplier moved and no correction explains it. [The rules of the test](docs/blind-test-3.md) were pushed before 150 runs in six more unseen states, and [every run](docs/blind-results-3.json) is published.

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

### The fourth blind test: fewer people sent to a specialist for nothing

Recourse now tries the usual values of the lost input, taken from the healthy period. Someone who would be refused with every one of them is not sent to a specialist. [The rules of the test](docs/blind-test-4.md) were pushed before 150 runs in six more unseen states, and [every run](docs/blind-results-4.json) is published. Each run was recalled both ways. The table covers the 81 runs with lost values that harmed someone.

| | Sent to a specialist | Of those, harmed | Repaired or sent to a specialist, average run |
|---|---|---|---|
| Without the usual values | 14,125 | 6,381 (45%) | 78.9% (68 to 89) |
| With the usual values | **8,854** | 6,377 (72%) | 78.7% (68 to 88) |

- **Needless referrals fell by 68%,** from 7,744 to 2,477. Four harmed people were missed: their true value would have got them approved, but none of the usual ones would.
- **Fewer harmed people got help than in the third test,** 79% against 87% in an average run. The usual values explain 0.2 points of that. The states and faults were different, and the intervals overlap.
- **In 15 of the 81 runs nobody was helped.** Ten of these faults raised no alarm.
- In none of the 18 runs with a real change did it suggest a fault. The third test had 3 in 24, and nothing was changed to fix that, so it may be luck.
- In all, 10 people in 5 runs were offered a new decision without being harmed. Recourse did not crash in any run.

### Finding who was harmed when the fault is known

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

### Finding the cause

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

### A second kind of decision: comment moderation

The same recording, recall, approval and evidence code also runs on an AI that removes toxic comments. Only one file, [`recourse/comments.py`](recourse/comments.py), knows about comments. The model is a public one, [MiniLMv2-toxic-jigsaw](https://huggingface.co/minuva/MiniLMv2-toxic-jigsaw). A comment is harmed if it was removed but should have stayed, and the platform is told to reconsider it, which puts it back.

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

### Surviving crashes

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

### Catching edits

| What was changed | Rejected |
|---|---|
| One value, hash or entry in a real file: edited, removed, repeated or moved | 449 of 449 |
| One column of a decision in the database, before export | 9 of 9 |
| A case that broke a rule, in a log signed with the real key | 29 of 29 |
| A record and its log entry, with the log signed again | Only when given an earlier checkpoint |

Someone who controls the database and the vault could rewrite the log and sign it again. Only a checkpoint saved earlier exposes that. Checkpoints are published by hand in [recourse-checkpoints](https://github.com/vid6848/recourse-checkpoints).

Encryption and the log raised the median time for a decision from 1.7 to 2.9 ms on one Mac, and cut decisions a second from about 1,450 to 730.

## Related work

- [model-lineage-recovery](https://github.com/apoorve1577/model-lineage-recovery) finds *models* descended from a compromised one. Recourse follows the fault to individual *decisions* and repairs them.
- [PROXAI](https://scispace.com/papers/proxai-interactive-provenance-aware-debugging-of-machine-tgi0dobpxgln) traces odd model behaviour back to data preparation.
- *Algorithmic recourse* in research means advising people on what **they** could change. Here the **system** was wrong, so the system makes the repair.

I found no public tool that covers the whole path from fault to verified repair, though the search was not exhaustive.

## Limits

- Only loan and comment decisions are built. The console, demo and website show loans only, and only decisions recorded by Recourse can be recalled.
- There is no login. Approvers type their own names.
- It is set up for one computer. The vault's unlock key sits in `.env`, and the connection to the vault is not encrypted.
- When two cases cover the same decision, only the first one approved repairs it. The other case's evidence file names the first, but the verifier does not open that case, so ask for its file too.
- "Correct" means what the clean system would have decided, which may still be unfair.
- Decisions that influence later decisions are not followed.
- This is a research project and is not legal or compliance advice.

[Full design](docs/full-design.md) describes a larger version that has not been built. The code is under the [MIT licence](LICENSE).
