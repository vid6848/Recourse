# Running each part by hand

Run `./demo.sh` once first, as in the [README](../README.md#run-the-demo), and stop it with Ctrl+C. To use the console with your own records, start the server like this and open http://127.0.0.1:8000. It uses the rules only and never contacts the AI model.

```bash
export RECOURSE_MODEL=$(uv run python -m recourse.train_mortgage data/vermont.csv)
uv run uvicorn --factory recourse.api:from_env
```

In a second terminal, send the 6,985 held-out applications, replay every recorded decision and run the tests:

```bash
uv run python -m experiments.send_applications data/vermont.csv
uv run python -m recourse.replay
uv run pytest
```

To find who a fault affected, write a [fault file](../README.md#the-important-parts) and list each person's ring:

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

To repeat the [results](../README.md#results), which use separate databases and take a minute or two for each command:

```bash
curl -L -o data/new-hampshire.csv 'https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?states=NH&years=2024&actions_taken=1,3'
uv run python -m faultlab.score data/vermont.csv
uv run python -m faultlab.score data/vermont.csv data/new-hampshire.csv
uv run python -m faultlab.crash data/vermont.csv
uv run python -m faultlab.retrain data/vermont.csv
```

To repeat the comment moderation results, which download about 110 MB and take about 5 minutes. The packages are large, so they are in a group of their own:

```bash
export RECOURSE_DECISIONS=comments
uv run --group comments python -m faultlab.moderate --final
uv run --group comments python -m faultlab.moderate --final --clean
uv run --group comments pytest tests/test_comments.py
unset RECOURSE_DECISIONS
```

The diagnosis scores need the model server and take 5 to 15 minutes for each command. Without `--ai`, only the simple methods are scored:

```bash
uv run python -m faultlab.diagnose --ai data/vermont.csv
uv run python -m faultlab.diagnose --ai --hard data/vermont.csv
uv run python -m faultlab.diagnose --ai data/vermont.csv data/new-hampshire.csv
uv run python -m faultlab.diagnose --ai --hard data/vermont.csv data/new-hampshire.csv
```

The [website](https://vid6848.github.io/Recourse/) plays back the files in `console/recording`. To record them again and see the result, run these and open the address that the last one prints:

```bash
uv run python -m faultlab.record data/vermont.csv
npm --prefix console test
npm --prefix console run build:website
npm --prefix console exec -- vite preview console --outDir dist-website
```

The recorder stops without saving if its two runs disagree or if a file holds a password, an application ID or a path on your computer.
