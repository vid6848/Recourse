import { NotePencilIcon, RobotIcon, RulerIcon } from "@phosphor-icons/react";
import { useState } from "react";
import { type Alarm, type Demo, type Investigation as Found, post, RECORDED, type Single, useAction } from "./api.ts";
import { cause, fix, noticed, number, percent, reason, when } from "./words.ts";

const key = ({ kind, field, fields, where, correction }: Single) => JSON.stringify([kind, field, fields, where, correction]);

/** Each cause once, with who suggested it. */
function choices(alarm: Alarm) {
  const seen = new Map<string, { fault: Single; by: string[] }>();
  for (const [by, faults] of [["the AI", alarm.ai_faults], ["the rules", alarm.rule_faults]] as const) {
    for (const fault of faults) {
      const each = seen.get(key(fault)) ?? { fault, by: [] };
      each.by.push(by);
      seen.set(key(fault), each);
    }
  }
  return [...seen.values()];
}

const LEAVE = "leave";

/** One person decides about every alarm. Nothing is chosen for them where the AI and the rules disagree. */
function OpenCase({ alarms }: { alarms: Alarm[] }) {
  const asked = alarms.map((alarm) => ({ alarm, options: choices(alarm) })).filter(({ options }) => options.length);
  const [chosen, choose] = useState<Record<string, string>>(() =>
    Object.fromEntries(asked.flatMap(({ alarm, options: [first, ...others] }) => (others.length || alarm.ai_intended ? [] : [[alarm.name, key(first.fault)]]))),
  );
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [logged, setLogged] = useState<string[]>([]);
  const [by, setBy] = useState("");
  const { busy, error, run } = useAction();
  const picked = new Map<string, Single>();
  for (const { alarm, options } of asked) {
    for (const { fault } of options) if (chosen[alarm.name] === key(fault)) picked.set(key(fault), fault);
  }
  const faults = [...picked.values()];
  const undecided = asked.filter(({ alarm }) => !chosen[alarm.name]).length;

  const left = asked.filter(({ alarm }) => chosen[alarm.name] === LEAVE).map(({ alarm }) => alarm);
  const unlogged = left.filter(({ name }) => !logged.includes(name));
  const unexplained = left.some(({ name }) => !reasons[name]?.trim());

  const decide = () =>
    run(async () => {
      for (const alarm of unlogged) {
        await post("/v1/dismissals", { by, change: noticed(alarm), reason: reasons[alarm.name] });
        setLogged((before) => [...before, alarm.name]);
      }
      if (!faults.length) return;
      const fault = faults.length === 1 ? faults[0] : { kind: "combined", faults };
      const { id } = await post<{ id: number }>("/v1/cases", { fault, by });
      location.hash = `#/case/${id}`;
    });

  if (!asked.length) return <p>No confirmed cause, so there is no case to open yet. A person needs to look into this.</p>;
  return (
    <form className="open-case sheet" onSubmit={(event) => { event.preventDefault(); void decide(); }}>
      <h2>Your decision</h2>
      {asked.map(({ alarm, options }) => (
        <fieldset key={alarm.name}>
          <legend>{noticed(alarm)}</legend>
          {options.map(({ fault, by }) => (
            <label key={key(fault)}>
              <input type="radio" name={alarm.name} disabled={logged.includes(alarm.name)} checked={chosen[alarm.name] === key(fault)} onChange={() => choose({ ...chosen, [alarm.name]: key(fault) })} />
              <span>{cause(fault)} {fix(fault)} <em>Suggested by {by.join(" and ")}.</em></span>
            </label>
          ))}
          <label>
            <input type="radio" name={alarm.name} disabled={logged.includes(alarm.name)} checked={chosen[alarm.name] === LEAVE} onChange={() => choose({ ...chosen, [alarm.name]: LEAVE })} />
            <span>This change was intended. Leave it. {alarm.ai_intended && <em>Suggested by the AI.</em>}</span>
          </label>
          {chosen[alarm.name] === LEAVE && (
            <div className="why-left">
              <label htmlFor={`reason-${alarm.name}`}>Why is this not a fault?</label>
              <input id={`reason-${alarm.name}`} value={reasons[alarm.name] ?? ""} disabled={logged.includes(alarm.name)} maxLength={300} autoComplete="off"
                onChange={(event) => setReasons({ ...reasons, [alarm.name]: event.target.value })} />
              <p className="quiet">Your name and reason go into the signed log and cannot be removed. Do not name customers.</p>
            </div>
          )}
        </fieldset>
      ))}
      {faults.length > 1 && <p>One case will repair these faults together, so people hit by more than one are not missed.</p>}
      <label htmlFor="opened-by">Your name</label>
      <div className="row">
        <input id="opened-by" value={by} onChange={(event) => setBy(event.target.value)} autoComplete="off" maxLength={100} />
        <button className="primary" disabled={busy || !by.trim() || undecided > 0 || unexplained || (!faults.length && !unlogged.length)}>
          {faults.length ? (busy ? "Opening the case" : "Open a case") : busy ? "Recording" : "Record the decision"}
        </button>
      </div>
      <p className="quiet" aria-live="polite">
        {undecided
          ? "Choose an answer for each change first."
          : faults.length
            ? "You will not be able to approve the repairs. Two other people must do that."
            : unlogged.length
              ? "You left every change alone, so there is nothing to repair."
              : "Recorded. No case was opened."}
      </p>
      {error && <p className="failed" role="alert">{error}</p>}
    </form>
  );
}

function AlarmReport({ alarm, found, saved }: { alarm: Alarm; found: Found; saved: boolean }) {
  const said = reason(found.conversation, alarm.name);
  const [suggested] = alarm.ai_faults;
  const [ruled] = alarm.rule_faults;
  const used = suggested?.correction?.multiply_by;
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
              slightly.{suggested && (RECORDED ? " The test was run again during this recording." : " The test ran just now, on this record.")}
            </p>
          )}
        </section>
        <section className="sheet">
          <h3><RulerIcon /> What the rules found</h3>
          {ruled ? (
            <>
              <p className="verdict">{cause(ruled)} {fix(ruled)}</p>
              <p>
                {ruled.kind === "lost_values"
                  ? "Only this input moved, and no common mistake explains it. The rules cannot tell whether the change is real."
                  : ruled.where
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
      {found && found.alarms.length > 0 && <OpenCase key={found.alarms.map(({ about }) => about.start).join()} alarms={found.alarms} />}
    </main>
  );
}
