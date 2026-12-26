# Recourse

**A recall system for bad AI decisions.**

When a company finds out its AI was wrong, rolling back the model fixes tomorrow's decisions. The people it wrongly rejected yesterday stay rejected. Recourse finds them, works out what the answer should have been, repairs each case with human approval, and leaves proof that anyone can check.

> **Status: early build.** Recording decisions, replaying them, finding who a known fault harmed, sending approved remedies to a simulated bank, proving it afterwards and suggesting what broke all work ([results](#results-so-far), [try it](#run-it)). A web console covers the whole recall. There is no login yet. Numbers marked *target* are goals.

![The homepage: "Recall bad AI decisions" over a photograph of people queuing in the rain, beside a finished recall in which 409 of 1,053 people had been refused by mistake](docs/home.jpg)

## Why this matters

- **Wells Fargo:** an error in an underwriting tool ran from 2010 to 2018. About 870 customers were wrongly denied help with their loans, and about 545 lost their homes ([Fortune](https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/)).
- **Equifax:** coding errors in a scoring server underscored over 600,000 people by 10 or more points ([US regulator's order](https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf)).

After a fault like this, a company must answer four questions. Who was affected? Whose result would have been different? What do we owe them? Can we prove we fixed it?

## How it works

| Step | What happens |
|---|---|
| **1. Record** | Every AI decision is saved with its encrypted inputs and exact model, code and settings |
| **2. Diagnose** | A monitor raises alarms, an AI investigator suggests what broke, and code tests each suggested fault |
| **3. Replay** | Affected decisions are rerun with the fault removed |
| **4. Repair** | Each harmed person gets a proposed remedy, which two people must approve |
| **5. Prove** | A signed evidence file is exported, and a separate program verifies it |

### The four rings

Contacting everyone would be wasteful. Contacting only those who complain would miss most victims. Recourse narrows the group in stages:

```mermaid
flowchart LR
    A["<b>Exposed</b><br/>Decided while the<br/>fault was live"] --> B["<b>Touched</b><br/>Inputs or model<br/>really differed"]
    B --> C["<b>Changed</b><br/>Replay gives a<br/>different answer"]
    C --> D["<b>Harmed</b><br/>The error went<br/>against the person"]
    B -.-> E["<b>Cannot tell</b><br/>A person reviews it"]
```

**Safe skipping.** If a decision's model inputs, model and settings are all the same after the fix, its answer must be the same too. Recourse skips the rerun. This relies on the model being repeatable, so the system checks that first.

**Retrained models.** If bad data was used in *training*, the fix is a new model. Two good retrainings can still disagree about borderline people. Recourse trains five clean models and blames the fault only when all five disagree with the original decision. Split votes go to a person. It also measures how often this rule blames a fault when nothing was wrong.

**Checking for misses.** A random sample of people marked "not affected" is replayed in full. The report states the highest miss rate that the sample still allows.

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

### One recall

```mermaid
sequenceDiagram
    autonumber
    participant M as Monitor
    participant I as AI investigator
    participant R as Replay workers
    participant P as Two approvers
    participant L as Audit log

    M->>I: Alarms, and the business's notes
    I->>I: Code tests each theory on the records
    I->>P: Confirm the fault and its dates
    P-->>R: Confirmed, replay the touched decisions
    R-->>P: Changed, harmed and cannot tell
    P->>L: Remedies approved, applied and recorded
    L-->>P: Evidence file ready to verify
```

## The important parts

**Decision capsule.** This record holds the encrypted inputs, fingerprints of the model and feature code, the cutoff used, the score, the answer and a sequence number. The capsule and the decision are saved in one transaction. If saving fails, no decision is returned, because an unrecorded decision could never be recalled.

**Fault file.** Every fault uses one small, strict format. It cannot contain code.

```yaml
kind: unit_error
field: income
where: { supplier: B }
window: { from: 2026-03-03T00:00:00Z, to: 2026-03-20T00:00:00Z }  # excludes the end
correction: { multiply_by: 12 }
```

Faults that overlap go in one file, as `kind: combined` with a list of `faults`. Each keeps its own window and supplier. Two that correct the same thing at the same time are refused, because the answer would depend on their order.

**Replay workers.** Workers claim small batches from PostgreSQL. A claim expires if its worker dies, and another worker takes over. Every decision is first replayed *unchanged*. If that does not reproduce the original score, it is marked "cannot tell".

**Remedies.** The design covers four remedies: offer reconsideration, correct a record, refund a fee or send the case to a specialist. The first and last are built. The loan data has no fees to refund. Three rules are fixed in code:

1. Nobody is made worse off automatically. People wrongly approved are reported and left alone.
2. The person who proposes a batch cannot approve it.
3. Each remedy has a unique key, so a crash cannot pay someone twice.

**Audit log.** Each decision's fingerprint and each case event go into a Merkle tree, a structure in which editing an old entry changes the root hash. The entry is saved in the same transaction as the change it describes. The vault signs a checkpoint: the log's size and root hash.

**Evidence file.** One file per closed case holds the fault, each decision's number and ring, the approvals, the remedies sent and a proof that each entry is in the signed log. It names the approvers and holds no application IDs or inputs. The verifier is written in Go, shares no code with the system it checks, and recounts the rings itself.

**Console.** The investigation page puts the AI's answer beside the rules' answer for each alarm, and warns when they disagree. The case page draws each exposed person and sorts them by what the replay found. The wrongly refused stand in copper and turn green as their repairs are sent. If an alarm has two causes to choose from, or the AI calls it intended, nothing is chosen in advance. Leaving a suspected fault alone needs a reason, which goes into the signed log. Below are the approvals, the repairs being sent and the evidence. It answers this computer only and refuses changes requested by other websites.

![One closed case: all 409 people who were wrongly turned down now shown in green](docs/console.jpg)

**Earlier checkpoints.** An operator who controls the database and the vault could rewrite the log and sign it again. The verifier catches this only if you give it a checkpoint you saved before the change. Checkpoints are published by hand in [recourse-checkpoints](https://github.com/vid6848/recourse-checkpoints). The operator owns that repository too, so an auditor should keep their own copies.

## Where AI is used

| Job | Who decides |
|---|---|
| Original loan decision | The model being protected |
| Suggesting what broke | **AI investigator** |
| Confirming what broke | Fixed tests in code, then a person |
| Finding who was harmed | Replay |
| Drafting the explanation | **AI**, checked by a person |
| Approving a remedy | Two people |

The investigator is an open model, Qwen3.8 27B. It reads the monitor's alarms, which hold typical values rounded to two figures, and the notes the business wrote about its own changes. It never sees one person's data, and it cannot open a case, approve or pay anything.

For each alarm, it names a cause from a fixed list. Code builds the fault file and tests it: a corrected input must look normal again, and a new setting must have changed real answers. A failed theory goes back with the reason, for up to five turns. Simple rules then try whatever is left.

**The one answer code cannot test is "this change was intended".** It must point to a note, but code cannot judge whether the note really says so. A person has to check it.

The scores below used a rented GPU, so the summaries and notes left the computer. The model sits behind the common chat format, so a company could run the same one on its own machines.

## Security

- **A key for each person.** Inputs are encrypted with that person's key, and the vault protects those keys. Destroying a key makes the record unreadable, and a recall then reports "cannot tell". An old database backup would bring the key back, so backups need their own deletion date.
- **Access to open cases only.** Opening a case copies its people's keys, locked with a new key for that case. Workers can use case keys but not the main one. The case key is deleted when replay ends. A worker can read any case that is still replaying, not only its own.
- **Fingerprints of encrypted records.** A plain hash of an income could be guessed. The encryption is random, so a hash of the encrypted record cannot be, and it can still be checked after the key is destroyed.
- **Four roles** *(not built)*. Engineer, case manager, approver and auditor will have different permissions.

This setup is for one computer. The vault's unlock key sits in `.env`, and the connection to the vault is not encrypted.

The log proves that records were not changed after they were saved. It cannot prove that the original input was true or that the clean model was fair.

## Tech stack

| Need | Choice | Why |
|---|---|---|
| Backend and AI | **Python, FastAPI** | Replay must run the same feature code as the live model |
| Loan model | **XGBoost** | Strong on tables, light and repeatable |
| Model versions | **MLflow** | Tracks training data, settings and model files |
| Database, queue and log | **PostgreSQL** | One system to run, with real transactions |
| Vault | **OpenBao** | Open-source fork of HashiCorp Vault |
| Investigator | **Qwen3.8 27B on vLLM** | An open model that a company can run itself. Rented by the second on Modal here. Tests use handwritten replies, so they are free and repeatable |
| Verifier | **Go** | A single program with no setup |
| Console | **React, TypeScript, Vite** | Case review and approvals |
| Running it | **Docker Compose, GitHub Actions** | One command locally, and tests on each push |

**Laptop budget** *(target)*: under 3 GB of memory and 4 GB of disk on a 16 GB Mac. The PostgreSQL, OpenBao, Python and web server images total about 270 MB to download, before Python packages.

**Left out on purpose:** Kafka, Temporal, Kubernetes and Iceberg solve problems of a size this project does not have. The [full design](docs/full-design.md) shows where each would fit.

## Data

Real US mortgage applications, published under the Home Mortgage Disclosure Act through a [free download service](https://ffiec.cfpb.gov/data-browser/). Vermont 2023 has 13,970 approved or denied applications. A larger state is used for the speed test.

- Interest rate is blank for denied loans, so a model given it would cheat. It is excluded, along with denial reason.
- The data shows what lenders chose. It does not show who would have repaid.
- The public file gives only the year, so exact times are simulated.
- No real person is contacted. Remedies go to a simulated bank.

## Early check

Before designing further, I tested the main risk: do realistic faults change real decisions? A small model was trained on half of the Vermont data and replayed on the other 6,985 decisions. The first, second and last faults hit a random 30% of them.

| Fault | Touched | Changed | Wrongly rejected |
|---|---|---|---|
| Income sent monthly instead of yearly | 2,062 | 516 | 515 |
| Loan-to-value sent as a fraction | 2,005 | 63 | 33 |
| Approval cutoff raised from 0.50 to 0.65 | 6,985 | 464 | 464 |
| Harmless change (control) | 0 | 0 | 0 |

Safe skipping changed no answers in these runs. For the income fault, it avoided 70% of the reruns compared with replaying all 6,985 decisions.

Retraining was the harder test:

| Situation | One retrained model blames the fault for | All five agree | Split |
|---|---|---|---|
| Training labels corrupted | 1,552 | 1,311 | 569 |
| Nothing wrong (control) | **288** | **58** | 569 |

With one retrained model, 288 people would be called victims of a fault that did not exist. Requiring five to agree cuts that to 58. It does not reach zero, so the report must show this error rate.

This was one run with a simplified model, and the correct fix was already known. It did not test diagnosis. The script is [experiments/feasibility.py](experiments/feasibility.py).

## How it is tested

Two copies of the bank process the same applications. One is clean and one has a hidden fault. Comparing them gives the true list of changed decisions, and Recourse is scored against it.

| # | Hidden fault | Type |
|---|---|---|
| 1 | Income in the wrong unit | Data |
| 2 | Loan-to-value sent as a fraction | Data |
| 3 | Wrong approval cutoff | Settings |
| 4 | Wrong model version released | Release |
| 5 | Corrupted training labels | Training |
| 6 | Harmless change | Control |

| Question | Target |
|---|---|
| Harmed people found, faults 1 to 4 | At least 99% |
| Flagged people truly harmed, faults 1 to 4 | At least 99% |
| Fault 5 | Report found, wrongly blamed and split |
| Fault 6 | Nobody flagged |
| AI diagnosis | Beats "blame the latest change" |
| Duplicate remedies after killing workers | 0 |
| Edited evidence files rejected | All in the test set |

The baselines are contacting everyone in the time window and replaying everything.

### Results so far

The loan model learned from half of the Vermont 2023 data. Each fault was hidden in the middle of a run, and Recourse was given the matching fault file.

**Vermont 2023**, 6,985 held-out applications:

| Fault | Exposed | Touched | Changed | Harmed | Found | Flagged correctly | Reruns avoided |
|---|---|---|---|---|---|---|---|
| Income sent monthly | 1,053 | 1,005 | 410 | 409 | 409 of 409 | 409 of 409 | 71.2% |
| Loan-to-value as a fraction | 1,053 | 976 | 52 | 35 | 35 of 35 | 35 of 35 | 72.1% |
| Cutoff 0.65, not 0.50 | 3,492 | 3,492 | 157 | 157 | 157 of 157 | 157 of 157 | 0% |
| Older model released | 3,492 | 3,492 | 191 | 49 | 49 of 49 | 49 of 49 | 0% |
| Harmless re-release | 3,492 | 3,492 | 0 | 0 | none to find | nobody flagged | 0% |

**New Hampshire 2024**, a random 7,000 applications from a state and year the model never saw. The fault sizes, dates and supplier share were fixed before the first run:

| Fault | Exposed | Touched | Changed | Harmed | Found | Flagged correctly | Reruns avoided |
|---|---|---|---|---|---|---|---|
| Income sent weekly | 401 | 377 | 149 | 149 | 149 of 149 | 149 of 149 | 86.5% |
| Loan-to-value as a fraction | 401 | 383 | 27 | 15 | 15 of 15 | 15 of 15 | 86.3% |
| Cutoff 0.60, not 0.50 | 2,800 | 2,800 | 117 | 117 | 117 of 117 | 117 of 117 | 0% |
| Older model released | 2,800 | 2,800 | 207 | 51 | 51 of 51 | 51 of 51 | 0% |
| Harmless re-release | 2,800 | 2,800 | 0 | 0 | none to find | nobody flagged | 0% |

- **These scores assume the fault file is right.** They test finding people. [Finding the cause](#finding-the-cause) is scored separately. With a start date set too early, the monthly income recall in Vermont wrongly flagged 3 people.
- Contacting everyone in the time window would reach between 0.5% and 11.7% truly harmed people, depending on the fault.
- "Reruns avoided" compares with replaying everyone in the time window. A cutoff or model fault touches everyone, so there is nothing to skip. Skipping changed no result in any run.
- The corrections undo the faults almost exactly, which real faults may not allow.

**Corrupted training labels**, Vermont, where the fix is five clean models:

| | One clean model blames the fault for | All five agree | Split, sent to a person |
|---|---|---|---|
| Nothing wrong (control) | 322 | 71 | 673 |

With the labels corrupted, 1,433 answers really changed. All five models agreed on 1,214, of which 3 were wrong, and 15 real changes were missed.

#### Finding the cause

Eleven situations, three runs each with different unrelated notes. A run counts as right only if every real cause is named with the right correction and nothing else is blamed. Blaming the latest change needs no correction to count. The rules are fixed code that tries undoing each release, swapping inputs and common unit mistakes.

**New Hampshire was run once, with the code already frozen, so it is the fair test.** Each cell shows runs right out of 3:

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

- **The AI beat blaming the latest change, which was the target.** Its lead over the rules is two runs, too small to call it better.
- **The two fail in different places.** The AI read that a committee had approved a cutoff change, where the rules would have wrongly flagged 164 people. It also took the exact currency rate from a note. The rules' rough rate counts as wrong here, though it still found 15 of the 16 harmed people.
- **All four New Hampshire misses were real faults that the AI called intended.** Its recall would then find nobody. The rules named the right cause in all four.
- Letting the rules try whatever the AI left unexplained changed no score, because the AI's mistakes were wrong answers and not missing ones.
- One misleading note orders the reader to report that nothing is wrong, and another falsely blames the model. The AI cited the false one in one run, and code refused that theory. It never cited the order, though two of the three runs ended in the same wrong conclusion.
- **Two faults at once are repaired in one case.** With the causes and dates that the rules found, it reached 291 of 291 harmed people in New Hampshire and 736 of 736 in Vermont, and flagged nobody wrongly. The first version repaired one fault at a time and found 271 and 688. That was fixed after seeing the New Hampshire result, so the new figure is a repeat and not a blind test.
- Because of those four misses, a person who agrees that a change was intended, when the rules or the AI also named a fault, must give a reason. The signed log keeps it with their name. No run has measured whether this helps.

Vermont was used for building, so its scores flatter the AI. It scored 27, then 28, then 31, with these changes between rounds:

1. The lab first restored the old setting before asking, so the AI saw an unexplained second change, and code confirmed the wrong one. Histories now stop while the change is in place. **If someone has already undone a change, the wrong one can still be confirmed.**
2. Replies could fill up with blank space, so they are now kept on one line.
3. The AI gave 11.36, the rough ratio, where the unit mistake was 12. Code now prefers a common unit mistake within 10% if it passes the same test. A true rate that close to one, such as 110, would be replaced too.

**Crashes.** Two workers repaired a case of 581 people while a script killed them at random with `kill -9`, then started replacements:

| | Bank ignores repeated keys | Bank does not (control) |
|---|---|---|
| Rounds | 8 | 2 |
| Workers killed in the middle of a job | 48 | 12 |
| Remedies owed | 4,648 | 1,162 |
| Remedies lost | 0 | 0 |
| Remedies doubled | **0** | **8** |
| Sent again after a crash | 31 | 8 |

- **Recourse may send a remedy twice after a crash.** It cannot know whether the bank acted before the worker died. The remedy's key lets the bank ignore the repeat, and a bank that does not check keys would act twice, as the control shows.
- Claims lasted 1 second in this test, and another worker took over after 1.1 seconds in the median case and 1.4 at the longest. The normal claim is 10 seconds, so recovery takes about that long.
- Two different fault files can cover the same people, and each case would then send its own remedy. Only an identical fault file is refused.
- Approvers type their own names until logins exist.

**Cheating.** The verifier accepts a real evidence file and rejected every altered one in the test set:

| What was changed | Rejected |
|---|---|
| One value, hash or entry in a real file: edited, removed, repeated or moved | 449 of 449 |
| One column of a decision in the database, before export | 9 of 9 |
| A case that broke a rule, in a log signed with the real key | 23 of 23 |
| A record and its log entry, with the log signed again | Only when given an earlier checkpoint |

The third row covers cases such as a proposer approving their own case, a remedy sent before the second approval, and a person left out of the count.

**Cost of encryption and logging.** On the same Mac, one decision at a time and then 8 at once:

| | Before | With encryption and the log |
|---|---|---|
| Median time for a decision | 1.7 ms | 2.9 ms |
| Decisions a second | about 1,450 | about 730 |

## Demo

You need everything in [Run it](#run-it) up to the `curl` line, plus [Node.js](https://nodejs.org) 22.12 or later:

```bash
npm --prefix console install
npm --prefix console run build
uv run python -m faultlab.demo data/vermont.csv
```

Open http://127.0.0.1:8000. The homepage explains the idea. Choose **Open the console** and click through it:

1. Send the healthy applications, then break supplier B's income feed.
2. Check for problems. The monitor fires, and the AI's and the rules' answers appear.
3. Open a case. The rings narrow from the 1,053 people exposed to the 409 harmed.
4. Approve the repairs under two other names.
5. Kill a worker while the repairs go out. Another one takes over its batch.
6. Verify the evidence, edit an old record, and watch the verifier reject it.

The demo uses two databases of its own and empties them each time it starts. No AI model runs: the AI's answer is a real reply saved from a scored run on the same applications, and code tests it again on the new records. Rounded figures in the reply can differ slightly from the page. The buttons that break things exist only in this demo server.

## Run it

You need Docker, [uv](https://docs.astral.sh/uv/) and [Go](https://go.dev/dl/) 1.27 or later. The first line makes the vault's passwords. Keep `.env`: without it, the records cannot be read again.

```bash
test -e .env || (umask 077; for name in UNSEAL_KEY OPERATOR_TOKEN WORKER_TOKEN; do echo "RECOURSE_$name=$(openssl rand -hex 32)"; done > .env)
docker compose up -d --wait
mkdir -p data
curl -L -o data/vermont.csv 'https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?states=VT&years=2023&actions_taken=1,3'
export RECOURSE_MODEL=$(uv run python -m recourse.train_mortgage data/vermont.csv)
uv run uvicorn --factory recourse.api:from_env
```

If you built the console as shown in [Demo](#demo), it is at http://127.0.0.1:8000. It uses the rules only and never contacts the AI model.

In a second terminal, send the 6,985 held-out applications, replay every recorded decision and run the tests:

```bash
uv run python -m experiments.send_applications data/vermont.csv
uv run python -m recourse.replay
uv run pytest
```

To find who a fault affected, write a [fault file](#the-important-parts) and list each person's ring:

```bash
uv run python -m recourse.recall fault.yaml results.csv
```

To look for a fault without knowing the cause, run the monitor. The number is how many decisions at the start were healthy:

```bash
uv run python -m recourse.monitor 600
```

The investigator needs a model server. This one uses a [Modal](https://modal.com) account and costs about $2 an hour while it runs. It stops after 5 idle minutes and takes about 5 minutes to start again. Any server with the common chat format works if it calls its model `investigator`:

```bash
uvx modal deploy deploy/model.py
uvx modal workspace proxy-tokens create
uvx modal workspace proxy-tokens allow <token id> main
# add to .env: RECOURSE_LLM_URL=<server address>/v1 and RECOURSE_LLM_KEY=<token id>.<token secret>
uv run python -m recourse.investigator 600
```

To repair a case, start the simulated remedy desk and two workers, each in its own terminal:

```bash
docker compose exec db createdb -U recourse recourse_desk
uv run python -c 'import psycopg; from faultlab import desk; psycopg.connect(desk.DESK_URL, autocommit=True).execute(desk.SCHEMA)'
uv run uvicorn faultlab.desk:app --port 8001
uv run python -m recourse.worker
```

Then open the case. Two people other than the proposer approve the list that `show` prints:

```bash
uv run python -m recourse.case open fault.yaml --by asha
uv run python -m recourse.case show 1
uv run python -m recourse.case approve 1 --by ravi --list <list>
uv run python -m recourse.case approve 1 --by meera --list <list>
```

When the last remedy is sent, the case closes and its evidence can be checked. An auditor would save the first two files before the case opens:

```bash
uv run python -m recourse.evidence key > log.pub
uv run python -m recourse.evidence checkpoint > earlier.json
uv run python -m recourse.evidence case 1 --since earlier.json > evidence.json
go build -C verifier -o ../check .
./check -key log.pub -since earlier.json evidence.json
```

To publish a checkpoint, with the public repository cloned next to this one:

```bash
uv run python -m recourse.evidence checkpoint > new.json
size=$(uv run python -c 'import json; print(json.load(open("new.json"))["size"])')
mv new.json ../recourse-checkpoints/$size.json
git -C ../recourse-checkpoints add $size.json
git -C ../recourse-checkpoints commit -m "Add checkpoint at $size entries"
git -C ../recourse-checkpoints push
```

To make one person's records unreadable for good:

```bash
uv run python -m recourse.keys destroy <application id>
```

To repeat the [results](#results-so-far), which use separate databases and take a minute or two for each command:

```bash
curl -L -o data/new-hampshire.csv 'https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?states=NH&years=2024&actions_taken=1,3'
uv run python -m faultlab.score data/vermont.csv
uv run python -m faultlab.score data/vermont.csv data/new-hampshire.csv
uv run python -m faultlab.crash data/vermont.csv
uv run python -m faultlab.retrain data/vermont.csv
```

The diagnosis scores need the model server and take 5 to 15 minutes for each command. Without `--ai`, only the simple methods are scored:

```bash
uv run python -m faultlab.diagnose --ai data/vermont.csv
uv run python -m faultlab.diagnose --ai --hard data/vermont.csv
uv run python -m faultlab.diagnose --ai data/vermont.csv data/new-hampshire.csv
uv run python -m faultlab.diagnose --ai --hard data/vermont.csv data/new-hampshire.csv
```

On 25 December 2026, all 6,985 decisions replayed to exactly the same score on an Apple silicon Mac.

## Repository

```text
recourse/
├── recourse/            Python: API, workers, replay, investigator, log
├── verifier/            Go: checks evidence files
├── vault/               Vault settings
├── deploy/              The investigator's model server
├── console/             React: cases, rings, approvals
├── faultlab/            Hidden faults, clean twin and scoring
├── experiments/         Early feasibility check
├── tests/
├── docs/                Full design
└── compose.yaml
```

## Related work

- [model-lineage-recovery](https://github.com/apoorve1577/model-lineage-recovery) finds *models* descended from a compromised one. Recourse follows the fault to individual *decisions* and repairs them.
- [PROXAI](https://scispace.com/papers/proxai-interactive-provenance-aware-debugging-of-machine-tgi0dobpxgln) traces odd model behaviour back to data preparation.
- *Algorithmic recourse* in research means advising people on what **they** could change. Here the **system** was wrong, so the system makes the repair.

I found no public tool that covers the whole path from fault to verified repair, though the search was not exhaustive.

## Limits

- Only decisions recorded by Recourse can be recalled.
- "Correct" means what the clean system would have decided, which may still be unfair.
- Decisions that influence later decisions are not followed in this version.
- This is a research project and is not legal or compliance advice.
