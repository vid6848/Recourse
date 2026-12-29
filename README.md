# Recourse

[![Tests](https://github.com/vid6848/Recourse/actions/workflows/tests.yml/badge.svg)](https://github.com/vid6848/Recourse/actions/workflows/tests.yml)

**A recall system for bad AI decisions.**

**[Try it in your browser](https://vid6848.github.io/Recourse/)**. The website plays back a recording of a real run, so there is nothing to install.

When a company finds out its AI was wrong, rolling back the model fixes tomorrow's decisions. The people it wrongly rejected yesterday stay rejected. Recourse finds them, works out what the answer should have been, repairs each case with human approval, and leaves proof that anyone can check.

![The homepage: "Recall bad AI decisions" beside a moving line of decision letters. One refused by mistake has turned over and now reads "Recalled"](docs/home.jpg)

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

You need Docker, [uv](https://docs.astral.sh/uv/), [Go](https://go.dev/dl/) 1.27.5 or later and [Node.js](https://nodejs.org) 22.12 or later.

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

| Test | Result |
|---|---|
| Harmed people repaired when nobody said what broke, for the kinds of fault Recourse can correct | **93%** in an average run (95% interval 86% to 98%, 78 runs in 8 unseen states). The latest test had fewer such runs and got 86% (65% to 100%, 22 runs) |
| Harmed people repaired or sent to a specialist when the right values were lost | **93%** in an average run (87% to 98%, 54 runs in 6 more states), nearly all through a specialist |
| Faults with lost values that harmed someone but raised no alarm | **7 of 564 runs** (1%), down from 67 |
| Real changes in applicants wrongly blamed on a fault | **32 of 1,200 runs** (3%), down from 61 |
| Alarms when nothing was wrong | **0 of 312 runs** |
| Harmed people found when Recourse was told the fault | **623 of 623**, nobody wrongly flagged |
| Repairs lost or doubled while workers were killed 48 times | **0 of 4,648** |
| Edits to an evidence file caught | **449 of 449** |
| Causes named correctly by the AI investigator | **29 of 33**. Fixed rules got 27, blaming the latest change got 18 |
| Wrongly removed comments put back, in a second kind of decision | **184 of 184** for three faults, given the fault |

Two copies of a simulated bank process the same real mortgage applications, from the public [Home Mortgage Disclosure Act](https://ffiec.cfpb.gov/data-browser/) files. One copy is clean and one has a hidden fault, so the true list of harmed people is known.

The first five rows are blind tests: a random fault was hidden, Recourse got only its own records, and the rules were published before each run. The main weak spots:

- **Lost values.** If a value was missing or stuck, no correction can bring it back, so a specialist has to take over.
- **Real changes.** When different people start to apply, Recourse still raises an alarm in most cases and now and then suggests a fault that is not there. A person has to approve every repair, and should say no.

[Results in detail](docs/results.md) has every test, with its conditions, intervals and misses.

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
- This is a personal project, tested with a simulated bank and faults I planted myself. No company has used it, and it is not legal or compliance advice.

[Full design](docs/full-design.md) describes a larger version that has not been built. The code is under the [MIT licence](LICENSE).
