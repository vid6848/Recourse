# Recourse

**A recall system for bad AI decisions.**

When a company discovers its AI was wrong, Recourse finds the decisions the fault changed, works out what each answer should have been, repairs them under human approval, and leaves evidence that an outsider can check.

> **This is the long-term version.** The version being built is in the [main README](../README.md).
>
> **Status: a plan.** It describes more than has been built, including parts that may never be. Every number marked *target* is a goal, not a result.

## Contents

1. [The problem](#1-the-problem)
2. [What Recourse does](#2-what-recourse-does)
3. [A worked example](#3-a-worked-example)
4. [The core idea: four rings](#4-the-core-idea-four-rings)
5. [Architecture](#5-architecture)
6. [How each part works](#6-how-each-part-works)
7. [Where AI is used, and where it is not](#7-where-ai-is-used-and-where-it-is-not)
8. [Security and privacy](#8-security-and-privacy)
9. [Tech stack](#9-tech-stack)
10. [Data](#10-data)
11. [How it will be tested](#11-how-it-will-be-tested)
12. [Data model and API](#12-data-model-and-api)
13. [Screens](#13-screens)
14. [Running it](#14-running-it)
15. [Repository layout](#15-repository-layout)
16. [Build order](#16-build-order)
17. [Prior work](#17-prior-work)
18. [Limits and risks](#18-limits-and-risks)
19. [Glossary](#19-glossary)

## 1. The problem

Software teams know how to roll back a bad model. The rollback fixes tomorrow's decisions. People who were wrongly rejected yesterday stay rejected until somebody finds them.

This has happened with ordinary automated systems:

| Case | What went wrong | Who was affected |
|---|---|---|
| **Wells Fargo**, disclosed 2018 | A calculation error in an underwriting tool overstated legal fees from 2010 to 2018 | About 870 customers were wrongly denied loan changes or repayment plans, and about 545 lost their homes ([Fortune](https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/)) |
| **Equifax**, 2022 | Coding errors in a scoring server | The US regulator said over 600,000 people were underscored by 10 or more points ([consent order](https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf)) |

After a fault like this, a company has to answer four questions:

1. Which decisions did the fault touch?
2. Which of those would have come out differently?
3. What do we owe each person?
4. Can we prove we fixed all of it?

The data needed to answer them usually sits in model registries, logs, data warehouses and support tickets that were never designed to be joined.

**Law is moving the same way.** Under the EU AI Act, high-risk systems must allow automatic event logging ([Article 12](https://artificialintelligenceact.eu/article/12/)). Their providers must correct, withdraw, disable or recall a system that breaks the rules ([Article 20](https://artificialintelligenceact.eu/article/20/)). Both are listed as applying from 2 December 2027 for Annex III uses. Recourse is an engineering project and does not claim legal compliance.

## 2. What Recourse does

| Step | What happens |
|---|---|
| **1. Record** | Saves a sealed "capsule" for each AI decision: inputs, model, code, settings and result |
| **2. Diagnose** | An AI investigator proposes what broke, and controlled experiments confirm or reject each theory |
| **3. Trace** | Finds the decisions the fault could have reached |
| **4. Replay** | Reruns those decisions with the fault removed and compares the answers |
| **5. Repair** | Drafts a remedy per person, checks it against fixed rules, and waits for approval |
| **6. Prove** | Publishes evidence that an auditor can verify without trusting the company's servers |

**Who uses it**

| Person | What they need |
|---|---|
| ML engineer | The cause of the fault and the size of the damage |
| Case manager | A queue of remedies to approve, with reasons |
| Auditor or regulator | Independent proof of what was done |
| Affected person | A plain explanation, the corrected result and a receipt |

Lending is the first use case because public data exists and everyone understands a rejected loan. The core knows nothing about loans. Each industry plugs in through an **adapter** (section 6.8).

## 3. A worked example

*The figures here are invented to show the flow.*

1. On 3 March, a data supplier starts sending monthly income where the lender expects yearly income. The model sees applicants as twelve times poorer.
2. On 20 March, a monitor notices that approvals have dropped in two states.
3. The investigator suggests three causes. Experiments reject two and confirm the income change.
4. Recourse finds 41,000 decisions in the period. Of these, 9,200 used the faulty feed, 1,340 come out differently on replay, and 1,310 of those people were wrongly rejected.
5. It drafts 1,310 offers of reconsideration. Fixed rules check each one, and two people approve the batch.
6. A worker crashes halfway. The run resumes, and nobody is contacted twice.
7. The auditor opens the evidence file in a browser, which checks it locally and shows green.

The other 30 people were wrongly *approved*. Recourse reports them and takes no action against them, because the error was not theirs.

## 4. The core idea: four rings

Contacting all 41,000 people would be wasteful and alarming. Contacting only those who complained would miss most victims. Recourse narrows the group in stages, and each stage has a precise test.

```mermaid
flowchart LR
    A["<b>Exposed</b><br/>Used the faulty part<br/>during the fault window"] --> B["<b>Touched</b><br/>Its inputs or model<br/>really were different"]
    B --> C["<b>Changed</b><br/>Replay gives a<br/>different decision"]
    C --> D["<b>Harmed</b><br/>The change went<br/>against the person"]
    B -.-> E["<b>Cannot tell</b><br/>Sent to a human<br/>with the reason"]
    C -.-> E
```

**Safe skipping.** If a decision has identical model inputs, an identical model and identical settings after the fix, its result must also be identical, provided the model is deterministic. Recourse can skip rerunning those cases without losing accuracy. It checks determinism before relying on this rule.

**"Cannot tell" is a real answer.** A decision lands there when its data was erased, when the original result cannot be reproduced, or when the replay is unstable.

### The hard case: retrained models

If bad data was used to *train* a model, the fix is a new model. Two sensible retrainings can disagree on borderline people even when nothing is wrong. One replay would blame the fault for ordinary randomness.

Recourse trains several clean models with different random seeds:

| Clean models say | Verdict |
|---|---|
| All disagree with the original decision | **Changed** |
| All agree with the original decision | **Not changed** |
| Split | **Unstable**, sent to a human |

As a control, it also retrains several models on the *faulty* data. This measures how many flips come from randomness alone.

### Checking for misses

Recourse takes a random sample from the people it plans to leave alone and replays them in full. If 3,000 sampled cases show no changes, the true miss rate is below about 0.1% with 95% confidence. The final report includes this figure.

## 5. Architecture

```mermaid
flowchart TB
    subgraph LIVE["Live path"]
        APP["Business app"] --> GW["Decision gateway<br/>Go"]
        GW --> MS["Model service<br/>Python"]
    end

    subgraph STORE["Record"]
        K[["Kafka"]]
        CAP[("Capsules<br/>Iceberg on SeaweedFS")]
        PG[("Postgres<br/>cases and lineage")]
        LOG[("Transparency log<br/>Tessera")]
        VAULT["OpenBao<br/>keys and secrets"]
    end

    subgraph RECALL["Recall path"]
        MON["Monitors<br/>Python"]
        INV["AI investigator<br/>Python"]
        TR["Tracer<br/>Go"]
        TEMP["Temporal<br/>workflows"]
        RW["Replay workers<br/>Python, many copies"]
        REM["Remedy service<br/>Go"]
        OPA["Policy rules<br/>OPA"]
    end

    subgraph PEOPLE["People"]
        UI["Console<br/>React"]
        VER["Verifier<br/>Rust, CLI and browser"]
    end

    GW -->|outbox| K
    K --> CAP
    K --> LOG
    K --> MON
    MON -->|alert| INV
    INV -->|proposed fault| TEMP
    TEMP --> TR
    TR --> PG
    TEMP --> RW
    RW --> CAP
    RW -.->|short-lived key| VAULT
    GW -.->|encrypt| VAULT
    TEMP --> REM
    REM --> OPA
    REM -->|approved action| APP
    REM --> LOG
    UI --> TEMP
    LOG --> VER
```

The **live path** must stay fast and simple. The **recall path** can be slow, but it must be correct and able to resume after a crash. They share only stored records, so a large recall cannot slow new decisions through shared code.

### One recall from start to finish

```mermaid
sequenceDiagram
    autonumber
    participant M as Monitor
    participant I as AI investigator
    participant W as Workflow
    participant R as Replay workers
    participant P as Policy rules
    participant H as Two approvers
    participant L as Evidence log

    M->>I: Approval rate dropped
    I->>W: Fault theories in a strict format
    W->>R: Test each theory on a small sample
    R-->>W: One theory confirmed
    W->>H: Confirm the fault and its scope
    H-->>W: Confirmed
    W->>R: Replay touched decisions
    R-->>W: Changed, harmed, cannot tell
    W->>P: Check each proposed remedy
    P-->>W: Allowed, blocked or needs a person
    W->>H: Approve the batch
    H-->>W: Approved
    W->>W: Apply remedies, each exactly one time in effect
    W->>L: Seal results and publish the evidence file
```

### States of a case

```mermaid
stateDiagram-v2
    [*] --> Suspected
    Suspected --> Diagnosing
    Diagnosing --> Dismissed: no theory confirmed
    Diagnosing --> Scoped: fault confirmed by a person
    Scoped --> Replaying
    Replaying --> Review
    Review --> Scoped: scope was wrong
    Review --> Repairing: two approvals
    Repairing --> Proving
    Proving --> Closed
    Dismissed --> [*]
    Closed --> [*]
```

## 6. How each part works

### 6.1 Decision gateway

A small Go service between the business app and the model. For each request it calls the model, builds a capsule, and saves the result and an outgoing event in **one database transaction**. A separate process forwards the event to Kafka. This is the *outbox pattern*, and it prevents a decision from being served with no record.

If the record cannot be saved, the gateway refuses the decision. An unrecorded decision could never be recalled.

Each gateway partition numbers its decisions in order, so a missing number exposes a missing record.

### 6.2 Decision capsule

| Field | Why it is there |
|---|---|
| Decision ID, time, sequence number | Ordering and gap detection |
| Pseudonymous person ID | Groups decisions without exposing a name |
| Raw inputs (encrypted) | Needed for replay |
| Final model inputs (encrypted) | Shows exactly what the model saw |
| Fingerprints of the model, feature code, container and training data | Pins the exact versions |
| Threshold and policy version | Many faults are bad settings, not bad models |
| Score, decision and reason codes | The original answer |
| Parent decision IDs | Lets errors be followed through chains |

### 6.3 Lineage and tracing

Lineage is a graph: supplier feed → dataset → training run → model → deployment → decision. Recourse stores it in Postgres and walks it with recursive queries. Pipelines report events in the open **OpenLineage** format, so existing tools can feed it.

Decisions also depend on each other. A wrong credit score can cause a rejected loan, which can cause a higher insurance price. The tracer follows parent links, and replay handles the earliest decisions first.

### 6.4 Fault description

Every fault is written in a small, strict format. People, monitors and the AI investigator all use it:

```yaml
fault:
  kind: feature_unit_error
  component: feed/income@sha256:4be1...
  window: { from: 2026-03-03T00:00Z, to: 2026-03-20T14:10Z }
  where: supplier == "B"
  correction:
    replace_with: feed/income@sha256:91ac...
```

A parser rejects unknown fields, missing versions and open-ended windows. The format describes a correction but cannot run arbitrary code.

### 6.5 Replay engine

1. **Reproduce.** Rerun the original decision unchanged. If the score differs from the record, mark it "cannot tell".
2. **Correct.** Swap in the fixed part and rebuild the model inputs.
3. **Skip safely.** Stop if nothing the model uses has changed.
4. **Rerun.** Score with the correct model and settings.
5. **Compare.** Assign the decision to a ring and store the evidence.

Work is split into batches that Temporal assigns to workers. Batches save progress as they finish, so a crash repeats only unfinished ones. Workers run in pinned containers without internet access.

### 6.6 Remedies

| Remedy | Example |
|---|---|
| Reconsider | Reopen the application with correct data |
| Correct a record | Send the right score to systems that received the wrong one |
| Refund | Return a fee or price difference |
| Notify | Explain what happened |
| Escalate | Hand the case to a specialist |

**Rules that cannot be switched off in the console**

- No remedy may leave a person worse off without a human decision on that specific case.
- A replayed approval becomes an *offer to reconsider*. It never creates a loan automatically.
- The person who proposed a batch cannot approve it.
- Batches above a set size begin with a small pilot group.

Each remedy has a unique key made from the case, person and action. The receiving system must ignore repeats of the same key, which prevents double refunds after a crash. Actions that can be undone have a matching undo step.

### 6.7 Evidence

Recourse adds a fingerprint of each capsule and case event to a **transparency log**. This is an append-only structure in which changing an old entry breaks the mathematics of later checkpoints. A separate witness keeps copies of the checkpoints, so the operator cannot quietly rewrite history.

Closing a case produces an **evidence file** containing the fault, the counts for each ring, approvals, proofs and the miss-rate check. It contains no personal data. The Rust verifier checks it from the command line or in the browser.

The evidence proves that records were not altered or removed after logging. It cannot prove that the input was true or that the fix was morally right, and the report states this.

### 6.8 Industry adapters

An adapter supplies five things: an input schema, feature code, a decision rule, a definition of "worse for the person", and a list of allowed remedies.

| Adapter | Version | Purpose |
|---|---|---|
| Mortgage decisions | 1 | Main demonstration on real public data |
| Card payment blocks | 2 | Shows that the core works outside lending |
| LLM claim triage | 3 | Tests replay when the model's answers can vary |

For the LLM adapter, one replay is not enough. Recourse compares the *distribution* of repeated answers and treats overlapping results as unstable.

### 6.9 Fairness report

After each recall, Recourse shows whether some groups were hit harder, such as by age, sex or race where the data allows. These fields are kept away from the model and the investigator. Small groups are hidden to protect privacy.

## 7. Where AI is used, and where it is not

| Job | AI? | Why |
|---|---|---|
| Making the original decision | Yes | This is the system being protected |
| Spotting unusual behaviour | Yes | Statistical monitors and change detection |
| Suggesting the cause | Yes | An LLM can connect alerts, code changes and lineage |
| Grouping complaints | Yes | Text embeddings find similar problems |
| Drafting explanations | Yes | A person approves the wording |
| Confirming the cause | **No** | Experiments decide |
| Deciding who was affected | **No** | Replay decides |
| Approving a remedy | **No** | Rules and people decide |

**The AI investigator** works in a loop: read the evidence, propose a fault in the strict format, request an experiment, read the result, then try again or stop. It has five read-only tools: search lineage, compare versions, read summary statistics, search complaints and request a sample replay.

It never receives raw personal data. Complaints and logs are treated as untrusted text because they could contain instructions aimed at the AI. A hijacked investigator could waste experiments, but it has no tool that approves, pays or contacts anyone. It also has a fixed budget, and "I could not find the cause" is an accepted result.

## 8. Security and privacy

```mermaid
flowchart LR
    P["Personal data"] -->|"encrypted with a key<br/>for that person"| C[("Capsule store")]
    K["Person's key"] -->|"wrapped by<br/>master key"| V["OpenBao"]
    W["Replay worker"] -->|"case ID and<br/>worker identity"| V
    V -->|"short-lived access<br/>for this case only"| W
    C --> W
    W -->|"results only"| R[("Case results")]
```

- **One key per person.** Destroying that key makes the person's capsules unreadable, including in backups. Their past decisions then become "cannot tell".
- **No bare fingerprints of personal data.** Someone could guess an income and test it against a plain hash, so Recourse uses keyed fingerprints.
- **Access tied to a case.** A worker can open only the records in its approved case, for a limited time.
- **Signed builds.** Containers and models are signed, and unsigned ones are refused.
- **Separate roles.** Engineer, case manager, approver and auditor have different permissions.

| Threat | Defence | What remains |
|---|---|---|
| Insider edits an old decision | Transparency log and outside witness | False data entered at the start |
| Insider hides affected people | Sequence gaps, scope in evidence, random miss check | Collusion before a decision is logged |
| Stolen worker | Case-limited, short-lived access and no internet | Data for that case during that time |
| Malicious text in a complaint | Read-only tools and strict output format | Wasted investigation effort |
| Swapped model file | Signature and fingerprint checks | A stolen signing key |
| Fake remedy request | Two approvals and policy rules | Two dishonest approvers |
| Repeated payment after a crash | Unique action keys | A receiving system that ignores keys |

## 9. Tech stack

Four languages, each with one clear job:

| Language | Used for | Reason |
|---|---|---|
| **Go** | Gateway, tracer, remedies, log service | Good at concurrent services, and Temporal and Tessera both support it |
| **Python** | Models, replay, monitors, investigator | The ML tools live here, and replay must use the same code as the live model |
| **Rust** | Evidence verifier | One codebase runs as a command-line tool and in the browser |
| **TypeScript** | Console | React with typed API clients |

| Need | Choice | Why this one |
|---|---|---|
| Event stream | **Apache Kafka** | Durable, ordered and replayable. Runs without ZooKeeper |
| Long workflows | **Temporal** | Survives crashes and handles retries, timers and human approvals |
| Main database | **PostgreSQL** | Transactions for cases, plus recursive queries for lineage |
| Capsule history | **Apache Iceberg** | Can read a table as it was on an earlier date |
| Object storage | **SeaweedFS** | Speaks the S3 protocol. MinIO's main repository is now archived |
| Analytics | **DuckDB** | Fast on one machine, with no server to run |
| Models | **XGBoost** and **PyTorch** | A strong table model, and a neural model for the harder replay case |
| Model registry | **MLflow** | Versions, training runs and links to data |
| Lineage format | **OpenLineage** | Open standard for pipeline events |
| Keys and secrets | **OpenBao** | Open-source fork of Vault under MPL 2.0 |
| Policy rules | **Open Policy Agent** | Rules are versioned, testable and separate from code |
| Transparency log | **Tessera** | A maintained Go library for tamper-evident logs |
| Signing | **Sigstore Cosign** | Signs containers and model files |
| LLM | **A hosted model** through its API, or a small local model through **Ollama** | One interface for both. Local mode is free and offline, and the two are scored separately |
| Monitoring | **OpenTelemetry, Prometheus, Grafana** | Traces a decision across services |
| Interface | **React, Vite, TanStack Query, D3** | A plain web app is enough for an internal console |
| Service contracts | **Protobuf** with **Connect** | One definition produces Go, Python and TypeScript types |
| Deployment | **Docker Compose**, then **Kubernetes, Helm and Terraform** | Simple on a laptop, realistic in the cloud |
| Automation | **GitHub Actions** | Tests, security scans and signed builds |

**Considered and left out**

- **Redpanda:** its main repository is archived, so Kafka is the safer base.
- **Neo4j:** Postgres can handle this graph, and another database adds cost.
- **Spark:** the data fits on one machine.
- **Feast:** capsules already store the exact model inputs.
- **Blockchain:** a transparency log gives tamper evidence without a coin or a network.
- **KServe and a service mesh:** useful at company scale, but too heavy here.

## 10. Data

**Main source: US mortgage records (HMDA).** US lenders report mortgage applications under the Home Mortgage Disclosure Act, and the government publishes them through an [open download service](https://ffiec.cfpb.gov/data-browser/).

Checked on 24 December 2026:

| Slice | Approved | Denied | Total |
|---|---|---|---|
| Vermont, 2023 | 11,030 | 2,940 | **13,970** |
| California, Texas and Florida, 2024 | 1,482,377 | 572,421 | **2,054,798** |

"Approved" here means the loan was made. Vermont is used for quick tests and the three-state slice for scale tests.

**Traps already found in the Vermont file**

- Interest rate is filled for 97% of approvals and 0% of denials. A model given this column would cheat, so it is excluded. Denial reason is excluded for the same reason.
- Loan-to-value is missing for 14% of denials and 5% of approvals. Missing values carry information and need care.

**What the data cannot show**

- It contains the lender's choice, so a model learns to imitate lenders. It does not learn who would repay.
- The public file has no credit score and gives only the year of each application. The project **simulates** exact times.
- Nobody in the file is contacted. Remedies go to a simulated bank.

## 11. How it will be tested

### Creating a known right answer

Real companies rarely know the full list of victims, so a recall tool is hard to score. This project runs two copies of the same system:

```mermaid
flowchart LR
    D["Same applications"] --> A["Clean system"]
    D --> B["System with a<br/>hidden fault"]
    A --> T["True list of<br/>changed decisions"]
    B --> R["Recourse searches<br/>without seeing the fault"]
    R --> S["Compare"]
    T --> S
```

"Right" means what the clean system would have decided. It does not mean the decision was fair or wise.

### Fault set

| # | Fault | Difficulty |
|---|---|---|
| 1 | Income arrives in the wrong unit | Easy |
| 2 | Supplier sends old data | Medium |
| 3 | Bug in a feature calculation | Medium |
| 4 | Wrong approval threshold | Easy |
| 5 | Missing values silently become zero (an early check on debt ratio changed no decisions, so pick another field) | Medium |
| 6 | Wrong model version is released | Medium |
| 7 | Training labels are corrupted | Hard |
| 8 | A data join fails in one region | Hard |
| 9 | Two faults overlap | Hard |
| 10 | A harmless change | Control: it should find **no** harm |

Several versions of each fault use different sizes, dates and seeds. Some stay hidden until final testing.

### What it is compared with

- **Contact everyone** in the time window
- **Lineage only**, with no replay
- **Replay everything**, with no skipping
- **Blame the latest change**, as a simple rival to the AI investigator

### Measures and targets

| Question | Measure | Target |
|---|---|---|
| Did it find the harmed people? | Share found, faults 1 to 6 | At least 99% |
| Did it bother the wrong people? | Share of flagged people truly harmed, faults 1 to 6 | At least 99% |
| How does it handle retraining? | Share found, wrongly flagged and unstable, faults 7 to 9 | Report openly, with no preset target |
| Does skipping save work? | Replays avoided against "replay everything" | Report, with **zero** changed answers |
| Does the AI help? | Correct cause in its first three guesses | Beat "blame the latest change" |
| Does it survive crashes? | Duplicate remedies after random worker kills | 0 |
| Is evidence tamper-evident? | Altered evidence files rejected | All in the test set |
| Is the live path fast? | Added delay at the 99th percentile | Under 25 ms on the test machine |

Each result is published with its seed, hardware, range and failed cases.

**Other tests:** property tests for the safe-skip rule, contract tests between services, attack tests for the investigator, permission tests for each role, and a full recall in continuous integration on a small dataset.

## 12. Data model and API

```mermaid
erDiagram
    PERSON ||--o{ DECISION : receives
    DECISION ||--o{ DECISION : influences
    ARTIFACT ||--o{ ARTIFACT : produces
    ARTIFACT }o--o{ DECISION : used_by
    CASE ||--|| FAULT : describes
    CASE ||--o{ REPLAY_RESULT : contains
    DECISION ||--o{ REPLAY_RESULT : replayed_as
    REPLAY_RESULT ||--o{ REMEDY : leads_to
    CASE ||--o{ APPROVAL : requires
    CASE ||--o{ EVIDENCE_FILE : publishes
```

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/decisions` | Make and record a decision |
| `GET` | `/v1/decisions/{id}` | View a decision, limited by role |
| `POST` | `/v1/cases` | Open a case |
| `POST` | `/v1/cases/{id}/faults` | Propose a fault |
| `POST` | `/v1/cases/{id}/confirm` | Confirm the fault and scope |
| `POST` | `/v1/cases/{id}/replay` | Start or resume replay |
| `GET` | `/v1/cases/{id}/results` | Counts and results for each ring |
| `POST` | `/v1/cases/{id}/approvals` | Approve or reject a batch |
| `GET` | `/v1/cases/{id}/evidence` | Download the evidence file |
| `GET` | `/v1/receipts/{id}` | Let a person view their own receipt |

Requests that change something need an `Idempotency-Key` header.

## 13. Screens

| Screen | What it shows |
|---|---|
| **Overview** | Open cases, live decision health and alerts |
| **Investigation** | Each AI theory, its experiment and whether it passed |
| **Blast map** | The path from the faulty part to affected decisions |
| **Rings** | Exposed, touched, changed and harmed, narrowing as replay runs |
| **Decision view** | Original and corrected answers side by side, with the input that changed |
| **Approvals** | Remedy batches, rule checks and pilot results |
| **Evidence** | Browser verification with a clear pass or fail |
| **Personal receipt** | What happened, the corrected result and the next step |

**Demo script**

1. Show loan decisions flowing normally.
2. Quietly break the income feed.
3. Watch the monitor fire and the investigator test its theories.
4. Watch the rings narrow from everyone to the harmed group.
5. Kill two replay workers and show the run continue.
6. Approve the remedies with two accounts.
7. Edit one old record and watch verification fail.

## 14. Running it

*Planned commands. They do not work yet.*

```bash
make up
```

```bash
make demo FAULT=income_unit
```

```bash
make verify CASE=latest
```

| Profile | Contents | Meant for |
|---|---|---|
| **Lite** | Core services, one replay worker, Vermont data, no local LLM | A laptop with 16 GB of memory |
| **Full** | All services, many workers, monitoring and three-state data | A cloud machine |
| **Cluster** | Kubernetes with network rules, scaling and failure tests | Short cloud sessions |

The Lite profile needs measuring early. If it uses more than 8 GB, monitoring becomes optional first.

## 15. Repository layout

```text
recourse/
├── proto/                 Shared service contracts
├── services/
│   ├── gateway/           Go: records decisions
│   ├── tracer/            Go: finds exposed decisions
│   ├── remedy/            Go: plans and applies repairs
│   └── evidence/          Go: transparency log and evidence files
├── ml/
│   ├── models/            Training and model service
│   ├── replay/            Replay workers
│   ├── monitors/          Drift and change detection
│   └── investigator/      AI investigator and its tools
├── verifier/              Rust: command line and browser verifier
├── console/               React interface
├── adapters/              mortgage, card-block, claim-triage
├── policies/              OPA rules and their tests
├── faultlab/              Hidden faults, twin system and scoring
├── deploy/                Compose, Helm and Terraform
└── docs/                  Decisions, threat model and results
```

## 16. Build order

Each stage ends in something that works and can be shown.

| Stage | Build | Finished when |
|---|---|---|
| **0. Prove the idea** | One Python script: train a model, add fault 1, replay, compare | It finds the true changed list on Vermont data |
| **1. Record** | Gateway, capsules, Kafka, Postgres | Killing any service loses no served decision |
| **2. Replay** | Tracer, Temporal workers, safe skipping | Faults 1 to 6 meet their targets |
| **3. Repair** | Remedies, rules, approvals, simulated bank | Random crashes cause no duplicate remedy |
| **4. Prove** | Encryption, transparency log, Rust verifier | Each tampered test file is rejected |
| **5. Investigate** | Monitors and the AI investigator | It is scored against "blame the latest change" |
| **6. Hard cases** | Retraining, chains, overlapping faults | Results are published, including failures |
| **7. Show** | Console, cloud deployment, second adapter, video | A stranger can run the demo from this file |

**Smallest version worth showing:** stages 0 to 4 with a basic console. Stages 5 to 7 make it exceptional.

Stage 0 is the checkpoint. If faults barely change any decisions, or random retraining hides them, the design must change before any services are built.

## 17. Prior work

| Work | What it does | How Recourse differs |
|---|---|---|
| [model-lineage-recovery](https://github.com/apoorve1577/model-lineage-recovery) | Finds models descended from a compromised one and plans rebuilds, using generated data | Follows the fault to individual decisions and repairs them |
| [PROXAI](https://scispace.com/papers/proxai-interactive-provenance-aware-debugging-of-machine-tgi0dobpxgln) | Traces odd model behaviour to data preparation | Adds replay, remedies and proof |
| [Traceprop](https://scispace.com/papers/traceprop-end-to-end-provenance-guided-data-attribution-for-cyvmois8gx8l) | Links source files to individual predictions | Uses such links as a starting point for a recall |
| [CULPA](https://github.com/AnshKanyadi/culpa) | Records and replays AI agent runs for debugging | Works across a population of affected people |
| [After Harm](https://scispace.com/papers/after-harm-a-plea-for-moral-repair-after-algorithms-have-thv4fks6vzr8) | Argues that AI ethics neglects what happens after harm | Builds a practical part of that missing step |

The search found no public tool covering the full path from fault to verified repair. It was not exhaustive, and companies may have private systems.

**About the name.** In research, *algorithmic recourse* means telling someone what **they** could change to get a better result. This project covers the opposite case: the **system** was wrong, so the system must make the repair.

## 18. Limits and risks

| Risk | Response |
|---|---|
| Decisions made before installation have no capsules | State the start date and do not claim earlier coverage |
| The clean model may also be unfair | Report group effects and keep people in charge |
| Some decisions cannot be reproduced | Count and show them as "cannot tell" |
| Faults may have changed later behaviour, such as who applied again | Limit claims to recorded decisions |
| Storing inputs creates a privacy risk | Encrypt per person, limit access and set a deletion date |
| Too many services for one builder | Follow the stages and stop at stage 4 if needed |
| Simulated remedies are simpler than real ones | Say so in the results and demo |
| Laws differ by country | Keep rules in policy files and get expert review before real use |

**Out of scope:** real customers, real payments, legal advice, and deciding what fairness should mean.

## 19. Glossary

| Term | Meaning |
|---|---|
| **Adapter** | The part that teaches Recourse about one industry |
| **Capsule** | The sealed record of one decision |
| **Fault** | A confirmed cause, written in a strict format |
| **Idempotency key** | A unique label that makes repeated requests act only once |
| **Lineage** | The history linking data, models and decisions |
| **Outbox** | A way to save a result and its event together |
| **Replay** | Rerunning an old decision under controlled conditions |
| **Transparency log** | A record where hidden edits can be detected |
| **Witness** | An outside party that keeps copies of log checkpoints |
