import { useEffect, useRef, useState } from "react";
import { ANSWERS } from "./answers.ts";
import { Crowd, People } from "./Crowd.tsx";
import { Glass } from "./Glass.tsx";
import type { Area, Scene } from "./stage.ts";

// What the AI would have said with the right incomes: the wrongly denied approved, the mistaken approval denied.
const CORRECT = ANSWERS.replaceAll("H", "T").replaceAll("C", "t");

const narrow = (width: number) => width < 900;

const heroArea = (width: number, height: number): Area =>
  narrow(width)
    ? { x: -10, y: height * 0.54, width: width + 20, height: height * 0.46 }
    : { x: -20, y: height * 0.46, width: width + 40, height: height * 0.55 };

const storyArea = (width: number, height: number, scene: Scene): Area => {
  if (narrow(width)) return { x: 14, y: 100, width: width - 28, height: height * 0.5 - 110 };
  // Standing crowds pass behind the glass card, which bends them. Sorted groups need room for their labels.
  const left = scene === "sorted" ? Math.max(width / 2 - 112, 480) + 44 : width * 0.24;
  return { x: left, y: height * 0.13, width: width - left - 40, height: height * 0.82 };
};

const STEPS: { scene: Scene; title: string }[] = [
  { scene: "answered", title: "It starts with one bad number" },
  { scene: "answered", title: "Notice that something broke" },
  { scene: "sorted", title: "Ask the AI again, with the mistake removed" },
  { scene: "repaired", title: "Put it right, with two people agreeing" },
  { scene: "record", title: "Leave proof nobody can quietly change" },
];

function Story() {
  const [at, setAt] = useState(0);
  const [monthly, setMonthly] = useState(false);
  const steps = useRef<HTMLOListElement>(null);

  useEffect(() => {
    const watcher = new IntersectionObserver(
      (entries) => {
        for (const { isIntersecting, target } of entries) if (isIntersecting) setAt(Number((target as HTMLElement).dataset.step));
      },
      { rootMargin: "-50% 0px -50% 0px" },
    );
    for (const step of steps.current!.children) watcher.observe(step);
    return () => watcher.disconnect();
  }, []);

  const body = [
    <>
      <p>A bank's AI approves or refuses mortgages. A data supplier sends it each person's yearly income. One day the supplier starts sending monthly income instead.</p>
      <div className="switch" role="group" aria-label="Income the supplier sends">
        <button aria-pressed={!monthly} onClick={() => setMonthly(false)}>Yearly income</button>
        <button aria-pressed={monthly} onClick={() => setMonthly(true)}>Monthly income</button>
      </div>
      <p aria-live="polite">{monthly ? "409 people lose their approval over one wrong unit." : "Switch it to monthly and watch the crowd."}</p>
    </>,
    <p>A monitor sees that incomes suddenly look twelve times too small. An AI and a set of plain rules each suggest a cause, and code tests both on the saved decisions. A person decides which one is right.</p>,
    <p>Each decision was saved with everything the AI saw. Recourse corrects the income and runs all 1,053 again. Most answers stay the same. 409 people should have been approved.</p>,
    <p>Two people other than the one who opened the case must approve. Then the bank gets an offer to reconsider for each of the 409. If a computer crashes halfway, another carries on, and the bank ignores any repeat.</p>,
    <p>Each step goes into a signed log. A separate program checks it, so an auditor does not have to trust the bank. Change one old record and the check fails.</p>,
  ];

  return (
    <section className="story" id="how" aria-label="How it works">
      <div className="story-stage">
        <Crowd codes={at === 0 && !monthly ? CORRECT : ANSWERS} scene={STEPS[at].scene} area={storyArea} label="The 1,053 people in the demo, rearranged at each step" />
      </div>
      <ol ref={steps}>
        {STEPS.map(({ title }, index) => (
          <li key={title} data-step={index}>
            <Glass as="article" className="step" bezel={30} strength={90} frost={5}>
              <h2>{title}</h2>
              {body[index]}
            </Glass>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function Home() {
  return (
    <main className="home">
      <section className="hero">
        <Crowd codes={ANSWERS} scene="crowd" lens area={heroArea} label="1,053 people who asked for a mortgage. Those the AI approved are in colour, those it refused are grey." />
        <div className="hero-text">
          <h1>An AI refused 409 people by mistake. Find them.</h1>
          <div className="hero-say">
            <p className="lead">Recourse is a recall system for bad AI decisions. Grey people were refused. Move the glass over them: it colours in those who should have been approved.</p>
            <div className="row">
              <a className="button primary" href="#/console">Open the console</a>
              <button onClick={() => document.getElementById("how")!.scrollIntoView({ behavior: "smooth" })}>See how it works</button>
            </div>
          </div>
        </div>
      </section>

      <section className="why">
        <h2>Fixing the AI does not fix the people</h2>
        <p className="lead">A company that finds a fault in its AI repairs it for tomorrow. Those it refused yesterday stay refused. Recourse goes back for them.</p>
        <div className="cases">
          <a href="https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/">
            <b>545</b>
            <span>people lost their homes after a Wells Fargo tool wrongly denied them help. The error ran from 2010 to 2018.</span>
            <cite>Read it in Fortune</cite>
          </a>
          <a href="https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf">
            <b>600,000</b>
            <span>people got a credit score at least 10 points too low because of coding errors at Equifax.</span>
            <cite>Read the regulator's order</cite>
          </a>
        </div>
      </section>

      <Story />

      <section className="proof">
        <h2>Does it work? We broke things on purpose to find out</h2>
        <p className="lead">Hiding the faults ourselves meant we knew the right answers. Then we compared.</p>
        <dl>
          <div>
            <dt>332 of 332</dt>
            <dd>
              <strong>harmed people found, with nobody wrongly flagged</strong>
              Four different faults in 7,000 applications from New Hampshire. Recourse was told the fault and had to find the people.
            </dd>
          </div>
          <div>
            <dt>29 of 33</dt>
            <dd>
              <strong>causes named correctly by the AI</strong>
              <People right={29} of={33} label="29 of 33" />
              Plain rules got 27, and blaming the latest change got 18. All four misses were real faults that the AI called intended, so the rules' answer is always shown beside it.
            </dd>
          </div>
          <div>
            <dt>0 lost</dt>
            <dd>
              <strong>out of 4,648 repairs, and none sent double</strong>
              A script killed the workers 48 times in the middle of a job. This needs a bank that ignores a repair it has already seen.
            </dd>
          </div>
          <div>
            <dt>449 of 449</dt>
            <dd>
              <strong>edits to an evidence file caught</strong>
              Someone holding both the database and the signing keys could still rewrite the log. A checkpoint saved earlier exposes that.
            </dd>
          </div>
        </dl>
        <a className="button" href="#/results">See the full results</a>
      </section>

      <section className="end">
        <h2>Run a recall yourself</h2>
        <p className="lead">Break the income feed, find the 409, approve the repairs, then try to cheat the record.</p>
        <a className="button primary" href="#/console">Open the console</a>
        <p className="quiet">The applications are real public records from Vermont, with no names. The bank, its AI and the fault are simulated. Recourse is an early build with no login yet.</p>
      </section>
    </main>
  );
}
