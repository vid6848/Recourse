import { NotePencilIcon, RobotIcon, RulerIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { type Alarm, type Demo, type Fault, type Investigation as Found, post, useAction } from "./api.ts";
import { cause, fix, noticed, number, percent, reason, when } from "./words.ts";

/** The AI and the rules may name the same fault. Offer it once. */
function choices(alarm: Alarm): Fault[] {
  const seen = new Map<string, Fault>();
  for (const fault of [...alarm.ai_faults, ...alarm.rule_faults]) {
    seen.set(JSON.stringify([fault.kind, fault.field, fault.fields, fault.where, fault.correction]), fault);
  }
  return [...seen.values()];
}

function OpenCase({ faults }: { faults: Fault[] }) {
  const [chosen, choose] = useState(0);
  const [by, setBy] = useState("");
  const { busy, error, run } = useAction();
  const open = () =>
    run(async () => {
      const { id } = await post<{ id: number }>("/v1/cases", { fault: faults[chosen], by });
      location.hash = `#/case/${id}`;
    });
  return (
    <form className="open-case sheet" onSubmit={(event) => { event.preventDefault(); void open(); }}>
      <h3>Agree, and find who was harmed</h3>
      {faults.length > 1 && (
        <fieldset>
          <legend>Which cause is right?</legend>
          {faults.map((fault, index) => (
            <label key={fix(fault) + cause(fault)}>
              <input type="radio" name="cause" checked={chosen === index} onChange={() => choose(index)} />
              {cause(fault)} {fix(fault)}
            </label>
          ))}
        </fieldset>
      )}
      <label htmlFor="opened-by">Your name</label>
      <div className="row">
        <input id="opened-by" value={by} onChange={(event) => setBy(event.target.value)} autoComplete="off" maxLength={100} />
        <button className="primary" disabled={busy || !by.trim()}>{busy ? "Opening the case" : "Open a case"}</button>
      </div>
      <p className="quiet">You will not be able to approve its repairs. Two other people must do that.</p>
      {error && <p className="failed" role="alert">{error}</p>}
    </form>
  );
}

function AlarmReport({ alarm, found, saved }: { alarm: Alarm; found: Found; saved: boolean }) {
  const said = reason(found.conversation, alarm.name);
  const [suggested] = alarm.ai_faults;
  const [ruled] = alarm.rule_faults;
  const used = suggested?.correction?.multiply_by;
  const faults = choices(alarm);
  const { about } = alarm;

  return (
    <article className="alarm">
      <header>
        <h2>{noticed(alarm)}</h2>
        <p className="lead">
          {when(about.start, about.end)}.{" "}
          {about.kind === "input"
            ? `Missing values went from ${percent(about.missing_before)} to ${percent(about.missing_during)}.`
            : `The change flipped ${percent(about.changed)} of answers.`}
        </p>
      </header>

      {alarm.ai_intended && ruled && (
        <p className="warning" role="note">
          <strong>The AI and the rules disagree.</strong> The AI thinks someone meant to make this change, and no test can check
          that. The rules found a fault that fits. Read the note it cites before you decide.
        </p>
      )}

      <div className="opinions">
        <section className="sheet">
          <h3><RobotIcon /> What the AI thinks</h3>
          {suggested ? (
            <p className="verdict">{cause(suggested)} {fix(suggested)}</p>
          ) : alarm.ai_intended ? (
            <p className="verdict">This change was intended.</p>
          ) : (
            <p className="verdict">{found.ai_problem ?? "It found no cause that passed the tests."}</p>
          )}
          {said && <blockquote>{said.why}</blockquote>}
          {suggested && said?.operation === "multiply" && said.number !== used && (
            <p>It suggested {said.number}. Code tried {used} too, a common unit mistake close to it, and kept that because it also passed.</p>
          )}
          {saved && said && (
            <p className="quiet">
              This is a saved reply from an earlier run of these same applications. Times and rounded figures in it can differ
              slightly.{suggested && " The test ran just now, on this record."}
            </p>
          )}
        </section>
        <section className="sheet">
          <h3><RulerIcon /> What the rules found</h3>
          {ruled ? (
            <>
              <p className="verdict">{cause(ruled)} {fix(ruled)}</p>
              <p>
                {ruled.where
                  ? "With this correction, the values look like they did before the alarm."
                  : "Going back to the old setting changes real answers. The rules cannot tell whether the change was a mistake."}
              </p>
            </>
          ) : (
            <p className="verdict">No common mistake fits this alarm.</p>
          )}
        </section>
      </div>

      <section className="notes sheet">
        <h3><NotePencilIcon /> What the bank wrote down</h3>
        <ol>
          {found.notes.map(({ at, note }, index) => (
            <li key={at + note} className={said?.note === index + 1 ? "cited" : ""}>
              <q>{note}</q> {said?.note === index + 1 && <span>The AI cites this note.</span>}
            </li>
          ))}
        </ol>
        {!found.notes.length && <p>No notes for this period.</p>}
      </section>

      {faults.length ? <OpenCase faults={faults} /> : <p>No confirmed cause, so there is no case to open yet. A person needs to look into this.</p>}
    </article>
  );
}

export function Investigation({ found, demo, checking, problem, check }: {
  found: Found | null;
  demo: Demo | null;
  checking: boolean;
  problem: string | null;
  check: () => void;
}) {
  const button = (
    <button className={found?.alarms.length ? "" : "primary"} onClick={check} disabled={checking || demo?.sending}>
      {checking ? "Checking the record" : found ? "Check again" : "Check for problems"}
    </button>
  );
  return (
    <main className="investigation">
      <section className="opening">
        <h1>
          {!found ? "Nothing checked yet" : found.alarms.length ? (found.alarms.length === 1 ? "Something changed" : `${found.alarms.length} things changed`) : "All looks normal"}
        </h1>
        <p className="lead">
          {!found
            ? "The monitor compares recent decisions with the first 600 and points out what moved."
            : found.alarms.length
              ? `Found in ${number(found.decisions)} decisions. A cause is only offered if it passed a test on the record.`
              : `${number(found.decisions)} decisions, and nothing moved more than chance allows.`}
        </p>
        {button}
        {problem && <p className="failed" role="alert">{problem}</p>}
      </section>
      {found?.alarms.map((alarm) => <AlarmReport key={alarm.name + alarm.about.start} alarm={alarm} found={found} saved={!!demo} />)}
    </main>
  );
}
