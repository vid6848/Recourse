import { CheckCircleIcon, HourglassIcon, PaperPlaneTiltIcon, PlugsIcon, SealCheckIcon, SealWarningIcon, UserCheckIcon, UserIcon } from "@phosphor-icons/react";
import { useMemo, useState } from "react";
import { type Case, type Demo, type Job, parts, post, RECORDED, useAction, useLive } from "./api.ts";
import { Glass } from "./Glass.tsx";
import { Crowd } from "./Crowd.tsx";
import type { Area } from "./stage.ts";
import { cause, fix, number, people, when } from "./words.ts";

const MEANING: ["exposed" | "touched" | "changed" | "harmed", string][] = [
  ["exposed", "decided while the fault was live"],
  ["touched", "had inputs or settings that really differed"],
  ["changed", "get a different answer when replayed"],
  ["harmed", "were turned down and should not have been"],
];

/** One letter for each person, as Crowd.tsx expects. */
function codes({ exposed, replayed, rings }: Case) {
  const unclear = rings["cannot tell"];
  return "H".repeat(rings.harmed) + "C".repeat(rings.changed - rings.harmed) + "?".repeat(unclear)
    + "T".repeat(replayed - rings.changed - unclear) + "N".repeat(exposed - replayed);
}

const area = (width: number, height: number): Area => ({ x: 8, y: height * 0.12, width: width - 16, height: height * 0.8 });

const goTo = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });

function headline(one: Case, harmed: number) {
  const unclear = one.rings["cannot tell"];
  if (one.replayed < one.exposed) return `Replaying ${number(one.replayed)} of ${number(one.exposed)} decisions`;
  if (!harmed && unclear) return `${people(unclear)} may have been wrongly turned down`;
  if (!harmed) return one.elsewhere.length ? "Another case already repairs these people" : "This fault harmed nobody";
  return `${people(harmed)} ${harmed === 1 ? "was" : "were"} wrongly turned down`;
}

function Approve({ one, reload }: { one: Case; reload: () => Promise<void> }) {
  const [by, setBy] = useState("");
  const { busy, error, run } = useAction();
  const approve = () =>
    run(async () => {
      await post(`/v1/cases/${one.id}/approvals`, { by, list: one.list });
      setBy("");
      await reload();
    });
  const missing = Math.max(0, one.approvals_needed - one.approved_by.length);
  const ready = one.replayed === one.exposed;

  return (
    <Glass as="section" className="approval" id="approve" aria-label="Approval">
      <h2>{!ready ? "Approval opens after the replay" : missing ? "Two people must approve" : "Approved by two people"}</h2>
      <ul className="owed">
        {one.remedies.map(({ action, owed }) => (
          <li key={action}>
            <b>{number(owed)}</b> {action === "reconsider" ? "offers to reconsider the application" : "cases for a specialist to review"}
          </li>
        ))}
      </ul>
      <ol className="seats">
        {one.approved_by.map((name) => <li key={name} className="taken"><UserCheckIcon /> {name}</li>)}
        {Array.from({ length: missing }, (_, index) => <li key={index}><UserIcon /> Waiting for {index || one.approved_by.length ? "a second person" : "a first person"}</li>)}
      </ol>
      {ready && missing > 0 && one.remedies.length > 0 && (
        <form onSubmit={(event) => { event.preventDefault(); void approve(); }}>
          <label htmlFor="approver">Your name</label>
          <div className="row">
            <input id="approver" value={by} onChange={(event) => setBy(event.target.value)} autoComplete="off" maxLength={100} />
            <button className="primary" disabled={busy || !by.trim()}>{busy ? "Approving" : "Approve repairs"}</button>
          </div>
          <p className="quiet">
            <span className="name">{one.proposed_by}</span> opened this case and cannot approve it. Names are typed, not checked, because
            there is no login yet.
          </p>
        </form>
      )}
      {error && <p className="failed" role="alert">{error}</p>}
    </Glass>
  );
}

function state(job: Job, alive: string[] | undefined) {
  if (job.done) return "done";
  if (!job.worker) return "waiting";
  return job.claim_ended || (alive && !alive.includes(job.worker)) ? "lost" : "working";
}

const STATE = { done: <CheckCircleIcon />, waiting: <HourglassIcon />, lost: <PlugsIcon />, working: <PaperPlaneTiltIcon /> };

function Batches({ jobs, demo }: { jobs: Job[]; demo: Demo | null }) {
  const states = jobs.map((job) => state(job, demo?.workers));
  const working = jobs.filter((_, index) => states[index] === "working");
  const lost = jobs.filter((_, index) => states[index] === "lost");
  return (
    <>
      <ol className="batches" aria-label="Batches of repairs">
        {states.map((each, index) => <li key={jobs[index].first} className={each}>{STATE[each]}<span>{each}</span></li>)}
      </ol>
      <p aria-live="polite">
        {lost.length > 0
          ? `${lost.map((job) => job.worker).join(" and ")} died in the middle of a batch. Another worker takes it over in a few seconds.${RECORDED ? " This crash was recorded in a second run, so the count may have jumped." : ""}`
          : working.length
            ? `${working.map((job) => job.worker).join(" and ")} ${working.length === 1 ? "is" : "are"} sending.`
            : states.every((each) => each === "done")
              ? "Every batch is finished."
              : "Waiting for a worker."}
      </p>
    </>
  );
}

function Proof({ one, demo }: { one: Case; demo: Demo | null }) {
  const [result, setResult] = useState<{ accepted: boolean; said: string } | null>(null);
  const verifying = useAction();
  const editing = useAction();
  const path = `/demo/cases/${one.id}`;
  const verify = () => verifying.run(async () => setResult(await post(`${path}/verify`)));
  const edit = () =>
    editing.run(async () => {
      await post(`${path}/edit`);
      setResult(null);
    });

  if (!one.closed_at) {
    return (
      <>
        <h2>Proof comes when the case closes</h2>
        <p>It closes by itself after the last repair is sent.</p>
      </>
    );
  }
  return (
    <>
      <h2>Proof that anyone can check</h2>
      <p>The evidence file names the approvers but nobody who applied. A separate program recounts it and checks each entry against the signed log.</p>
      <p className="row">
        <a className="button" href={RECORDED ? `evidence-${one.id}.json` : `/v1/cases/${one.id}/evidence`} download={`evidence-${one.id}.json`}>Download the evidence</a>
        <a className="button" href={RECORDED ? "log.pub" : "/v1/log/key"} download="log.pub">Download the public key</a>
      </p>
      {RECORDED && <p className="quiet">The file is the untouched one from the recorded run, so it names that run's approvers and not you.</p>}
      {demo ? (
        <div className="sheet check">
          <div className="row">
            <button className="primary" onClick={verify} disabled={verifying.busy}>{verifying.busy ? "Verifying" : "Verify the evidence"}</button>
            <button onClick={edit} disabled={editing.busy}>{demo.edited ? "Put the record back" : "Secretly edit an old record"}</button>
          </div>
          {demo.edited && <p>Decision {number(demo.edited)} now says approved. It really said denied.</p>}
          {result && (
            <div className={result.accepted ? "accepted" : "rejected"} role="status">
              <strong>{result.accepted ? <SealCheckIcon /> : <SealWarningIcon />} {result.accepted ? "Accepted" : "Rejected"}</strong>
              <pre>{result.said}</pre>
            </div>
          )}
          {(verifying.error ?? editing.error) && <p className="failed" role="alert">{verifying.error ?? editing.error}</p>}
          <p className="quiet">{RECORDED ? "These are the verifier's real answers from the recorded run." : "The demo runs the verifier for you."} A real auditor runs it on their own computer, with a key and a checkpoint they saved earlier.</p>
        </div>
      ) : (
        <p>Then run <code>./check -key log.pub evidence-{one.id}.json</code> on another computer.</p>
      )}
    </>
  );
}

export function CasePage({ id, demo }: { id: string; demo: Demo | null }) {
  const { data: one, error, reload } = useLive<Case>(`/v1/cases/${id}`);
  const crowd = useMemo(() => (one ? codes(one) : ""), [one]);

  if (!one) {
    return (
      <main className="case-missing">
        <h1>{error ? "This case cannot be shown" : `Opening case ${id}`}</h1>
        {error && <p className="lead">{error.message}</p>}
        <a className="button" href="#/console">Back to the overview</a>
      </main>
    );
  }

  const owed = one.remedies.reduce((sum, each) => sum + each.owed, 0);
  const sent = one.remedies.reduce((sum, each) => sum + each.sent, 0);
  const elsewhere = one.elsewhere.reduce((sum, { count }) => sum + count, 0);
  const harmed = one.remedies.find(({ action }) => action === "reconsider")?.owed ?? 0;
  const reconsidered = one.remedies.find(({ action }) => action === "reconsider")?.sent ?? 0;
  const sending = one.jobs.filter(({ kind }) => kind === "send");
  const waiting = one.replayed === one.exposed && owed > 0 && one.approved_by.length < one.approvals_needed;

  return (
    <main className="case">
      <div className="stage">
        <Crowd codes={crowd} scene={sending.length ? "repaired" : "sorted"} repaired={reconsidered} area={area}
          label={sending.length ? `${number(reconsidered)} of ${people(harmed)} contacted` : `${number(one.exposed)} people sorted by what the replay found`} />
      </div>
      <div className="chapters">
        <section className="chapter find">
          <h1>{headline(one, harmed)}</h1>
          <p className="lead">{parts(one.fault).map((fault) => `${cause(fault)} ${fix(fault)}`).join(" ")}</p>
          <dl className="legend">
            {MEANING.map(([name, meaning]) => (
              <div key={name} className={`of-${name}`}>
                <dt>{number(name === "exposed" ? one.exposed : one.rings[name])}</dt>
                <dd>{meaning}</dd>
              </div>
            ))}
          </dl>
          {one.rings["cannot tell"] > 0 && (
            <p>
              {number(one.rings["cannot tell"])} cannot be judged and go to a person:{" "}
              {Object.entries(one.reasons).map(([why, count]) => `${why} (${number(count)})`).join(", ")}.
            </p>
          )}
          {(one.rings["not harmed"] ?? 0) > 0 && (
            <p>{people(one.rings["not harmed"]!)} would not have done better with any usual value in place of the lost one, so they need no repair.</p>
          )}
          {elsewhere > 0 && (
            <p>
              {one.elsewhere.map((each) => `Case ${each.case} already repairs ${people(each.count)}`).join(", and ")}, so this case does not repair them again.
            </p>
          )}
          {waiting && <button className="primary" onClick={() => goTo("approve")}>Review the repairs</button>}
          <p className="quiet">Case {one.id}, opened by <span className="name">{one.proposed_by}</span>. {parts(one.fault).map(({ window }) => `Fault window: ${when(window.from, window.to)}.`).join(" ")}</p>
        </section>

        <div className="chapter decide"><Approve one={one} reload={reload} /></div>

        <section className="chapter send">
          <h2>{sending.length ? `${number(sent)} of ${number(owed)} repairs sent` : "Nothing is sent before approval"}</h2>
          {sending.length > 0 ? <Batches jobs={sending} demo={demo} /> : <p>Each repair carries its own key, so a crash cannot repair the same person twice.</p>}
        </section>

        <section className="chapter prove"><Proof one={one} demo={demo} /></section>
      </div>
      {error && <p className="failed floating" role="alert">{error.message}</p>}
    </main>
  );
}
