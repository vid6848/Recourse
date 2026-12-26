import {
  ArrowsClockwiseIcon, BankIcon, BellRingingIcon, BriefcaseIcon, FingerprintIcon, FirstAidKitIcon, GaugeIcon, GraduationCapIcon, HandCoinsIcon, PlugsIcon, SealCheckIcon, UsersIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ANSWERS } from "./answers.ts";
import { Crowd } from "./Crowd.tsx";
import { Glass } from "./Glass.tsx";
import { NewHampshire, Vermont } from "./Houses.tsx";
import type { Area, Scene } from "./stage.ts";
import { Valley } from "./Valley.tsx";
import { number } from "./words.ts";

// What the AI would have said with the right incomes: the wrongly refused approved, the mistaken approval refused.
const CORRECT = ANSWERS.replaceAll("H", "T").replaceAll("C", "t");

const narrow = (width: number) => width < 900;

const storyArea = (width: number, height: number, scene: Scene): Area => {
  if (narrow(width)) return { x: 14, y: 100, width: width - 28, height: height * 0.5 - 110 };
  // Standing crowds pass behind the glass card, which bends them. Sorted groups need room for their labels.
  const left = scene === "sorted" ? Math.max(width / 2 - 112, 480) + 44 : width * 0.24;
  return { x: left, y: height * 0.13, width: width - left - 40, height: height * 0.82 };
};

const STEPS: { scene: Scene; title: string; icon: ReactNode }[] = [
  { scene: "answered", title: "It starts with one bad number", icon: <PlugsIcon /> },
  { scene: "answered", title: "Notice that something broke", icon: <BellRingingIcon /> },
  { scene: "sorted", title: "Ask the AI again, with the mistake removed", icon: <ArrowsClockwiseIcon /> },
  { scene: "repaired", title: "Put it right, with two people agreeing", icon: <UsersIcon /> },
  { scene: "record", title: "Leave proof nobody can quietly change", icon: <FingerprintIcon /> },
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
      <p>Take a bank whose AI approves or refuses loans. A supplier sends it each person's yearly income. One day it starts sending monthly income instead.</p>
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
        <Crowd codes={at === 0 && !monthly ? CORRECT : ANSWERS} scene={STEPS[at].scene} area={storyArea} label="The 1,053 people in the example, rearranged at each step" />
      </div>
      <ol ref={steps}>
        {STEPS.map(({ title, icon }, index) => (
          <li key={title} data-step={index}>
            <Glass as="article" className="step" bezel={30} strength={90} frost={5}>
              <span className="badge">{icon}</span>
              <h2>{title}</h2>
              {body[index]}
            </Glass>
          </li>
        ))}
      </ol>
    </section>
  );
}

// Counted from the public files, using applications their lender approved or refused.
const STATES = [
  {
    name: "Vermont", year: 2023, job: "Used to build", Scene: Vermont,
    about: "Recourse was built and tried out on these. The demo uses them too.",
    count: 13970, approved: 79, income: 104, loan: 165, home: 355,
    bands: [319, 1285, 2368, 2329, 1808, 1405, 955, 681, 432, 325, 251, 188, 1079],
  },
  {
    name: "New Hampshire", year: 2024, job: "Used to test", Scene: NewHampshire,
    about: "Another state and a later year, kept aside. 7,000 of these were picked at random for the scores above.",
    count: 39655, approved: 76, income: 123, loan: 225, home: 495,
    bands: [710, 1966, 4619, 6117, 5856, 4796, 3586, 2569, 1869, 1273, 985, 698, 2952],
  },
];

function Incomes({ bands, name }: { bands: number[]; name: string }) {
  const [at, setAt] = useState<number | null>(null);
  const total = bands.reduce((sum, each) => sum + each, 0);
  const range = (band: number) => (band === bands.length - 1 ? "$300,000 or more" : `$${band * 25},000 to $${band * 25 + 25},000`);
  return (
    <figure className="incomes" onPointerLeave={() => setAt(null)}>
      <figcaption aria-live="polite">{at === null ? "Yearly income of the people applying" : `${range(at)}: ${number(bands[at])} people`}</figcaption>
      <div role="img" aria-label={`${name}: most applicants earn between $50,000 and $125,000 a year`}>
        {bands.map((count, band) => (
          <span key={band} onPointerEnter={() => setAt(band)}><i style={{ "--share": (count / total) * 5.5, "--at": band } as React.CSSProperties} /></span>
        ))}
      </div>
      <p><span>$0</span><span>$150,000</span><span>$300,000+</span></p>
    </figure>
  );
}

const FIELDS = [
  ["Yearly income", "$104,000"], ["Loan amount", "$165,000"], ["Home value", "$355,000"], ["Loan as a share of the home", "46%"], ["Debt payments against income", "39%"],
  ["Years to repay", "30"], ["Reason for the loan", "Buying a home"], ["Type of loan", "Conventional"], ["First or second loan on it", "First"], ["Who will live there", "The owner"],
];

function Data() {
  return (
    <section className="data block" aria-labelledby="data">
      <h2 id="data">Tested on real decisions</h2>
      <p className="lead">Most US mortgage lenders must publish the applications they get, without names. That made lending the first field we could test properly.</p>
      <div className="states">
        {STATES.map(({ name, year, job, Scene, about, count, approved, income, loan, home, bands }) => (
          <article key={name} className="sheet">
            <Scene />
            <h3>{name} {year}</h3>
            <p><strong>{job}.</strong> {about}</p>
            <dl>
              <div><dt>Applications</dt><dd>{number(count)}</dd></div>
              <div><dt>Approved by the lender</dt><dd>{approved}%</dd></div>
              <div><dt>Middle income</dt><dd>${income},000</dd></div>
              <div><dt>Middle loan</dt><dd>${loan},000</dd></div>
              <div><dt>Middle home value</dt><dd>${home},000</dd></div>
            </dl>
            <Incomes bands={bands} name={name} />
          </article>
        ))}
      </div>
      <div className="record sheet">
        <div>
          <h3>What the AI sees about one person</h3>
          <p className="quiet">A made-up applicant, using middle values from Vermont where there is one. The AI is not given anyone's race, sex or age.</p>
        </div>
        <dl>{FIELDS.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
      </div>
    </section>
  );
}

const USES: { name: string; icon: ReactNode; figure: string; case: string; link: [string, string]; recall: string }[] = [
  {
    name: "Lending", icon: <BankIcon />, figure: "545",
    case: "people lost their homes after a Wells Fargo tool wrongly denied them help with their loans. The error ran from 2010 to 2018.",
    link: ["Fortune", "https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/"],
    recall: "Rerun each refusal with the error removed, and offer to reconsider the ones that change. Recourse does this for loan applications today.",
  },
  {
    name: "Credit scores", icon: <GaugeIcon />, figure: "600,000",
    case: "people got a credit score at least 10 points too low because of coding errors at Equifax.",
    link: ["The regulator's order", "https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf"],
    recall: "Work out each score again, then tell the lenders that used a wrong one.",
  },
  {
    name: "Benefits", icon: <HandCoinsIcon />, figure: "40,000",
    case: "people, roughly, were wrongly accused of fraud by Michigan's unemployment system between 2013 and 2015.",
    link: ["Bridge Michigan", "https://bridgemi.com/michigan-politics/michiganders-falsely-accused-jobless-fraud-share-20m-settlement/"],
    recall: "Rerun each accusation without the fault, then list the people owed their money back.",
  },
  {
    name: "Healthcare", icon: <FirstAidKitIcon />, figure: "Hundreds",
    case: "of people in Arkansas got the wrong hours of home care, mostly too few, because a formula coded cerebral palsy wrongly.",
    link: ["The Verge, republished", "https://ihpi.umich.edu/news/what-happens-when-algorithm-cuts-your-health-care"],
    recall: "Work out each patient's hours again and send the shortfalls to a specialist.",
  },
  {
    name: "Hiring", icon: <BriefcaseIcon />, figure: "200+",
    case: "applicants were rejected by iTutorGroup's software because of their age, a US regulator said. The firm paid $365,000 and denied wrongdoing.",
    link: ["EEOC", "https://eeoc.gov/newsroom/itutorgroup-pay-365000-settle-eeoc-discriminatory-hiring-suit"],
    recall: "Rerun the applications without the age rule and invite back those who should have passed.",
  },
  {
    name: "Exams", icon: <GraduationCapIcon />, figure: "39%",
    case: "of the A-level grades that teachers gave in England in 2020 were lowered by a formula, after exams were cancelled.",
    link: ["Tes", "https://www.tes.com/news/levels-2020-39-teachers-grades-moderated-down"],
    recall: "Show which grades change under a corrected formula, student by student.",
  },
];

function Uses() {
  const [at, setAt] = useState(0);
  const use = USES[at];
  return (
    <section className="uses block" aria-labelledby="uses">
      <h2 id="uses">Fixing the AI does not fix the people</h2>
      <p className="lead">A company that finds a fault repairs it for tomorrow. Those it refused yesterday stay refused. It has happened wherever a machine says yes or no.</p>
      <div className="use">
        <div className="use-names" role="group" aria-label="Fields">
          {USES.map(({ name, icon }, index) => <button key={name} aria-pressed={index === at} onClick={() => setAt(index)}>{icon}{name}</button>)}
        </div>
        <div className="use-case" key={use.name} aria-live="polite">
          <p className="use-figure">{use.figure}</p>
          <p className="big">{use.case} <a href={use.link[1]}>{use.link[0]}</a></p>
          <h3>What a recall would do</h3>
          <p>{use.recall}</p>
        </div>
      </div>
      <p className="quiet">Only lending is built so far. Another field needs its own inputs and decision rule, which Recourse keeps in one file. None of these organisations use Recourse.</p>
    </section>
  );
}

// Runs right out of 33, New Hampshire.
const NAMED: [string, number][] = [["AI", 29], ["Plain rules", 27], ["Blaming the latest change", 18]];

export function Home() {
  return (
    <main className="home">
      <section className="hero">
        <Valley />
        <div className="hero-text">
          <h1>Recall bad AI decisions</h1>
          <p className="lead">When a car has a fault, its maker calls it back. Recourse does that for AI. It finds everyone a fault hurt, corrects each case and proves it.</p>
          <div className="row">
            <a className="button primary" href="#/console">Open the console</a>
            <button onClick={() => document.getElementById("how")!.scrollIntoView({ behavior: "smooth" })}>See how it works</button>
          </div>
        </div>
        <Glass as="aside" className="finished" bezel={26} strength={80} frost={7} aria-label="A finished recall from the demo">
          <h2>A finished recall, from the demo</h2>
          <dl>
            <div><dt>Fault</dt><dd>Monthly income sent as yearly</dd></div>
            <div><dt>Decisions replayed</dt><dd>1,053</dd></div>
            <div className="hurt"><dt>Refused by mistake</dt><dd>409</dd></div>
            <div><dt>Approved by</dt><dd>2 people</dd></div>
            <div><dt>Offers to reconsider sent</dt><dd>409</dd></div>
          </dl>
          <p><SealCheckIcon weight="fill" /> Evidence accepted by a separate program</p>
        </Glass>
      </section>

      <Uses />
      <Story />

      <section className="proof">
        <div className="block">
          <h2>We broke it on purpose to see if it works</h2>
          <p className="lead">Hiding the faults ourselves meant we knew the right answers. Then we compared.</p>
          <dl>
            <div>
              <dt>623 of 623</dt>
              <dd>
                <strong>harmed people found, with nobody wrongly flagged</strong>
                Four single faults and one pair, in 7,000 applications from New Hampshire. Recourse was told the single faults, and its rules worked out the pair. The first version missed 20 people hit by both faults of the pair. We fixed that and ran the same test again.
              </dd>
            </div>
            <div>
              <dt>29 of 33</dt>
              <dd>
                <strong>causes named correctly by the AI</strong>
                <span className="named">
                  {NAMED.map(([name, right]) => <span key={name}><span>{name}</span><span className="bar-line"><i style={{ width: `${(right / 33) * 100}%` }} /></span><b>{right}</b></span>)}
                </span>
                Its lead over the rules is too small to call it better. All four misses were real faults that it called intended, so a person who agrees with it must now sign a reason.
              </dd>
            </div>
            <div>
              <dt>0 lost</dt>
              <dd>
                <strong>out of 4,648 repairs, and none doubled</strong>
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
        </div>
      </section>

      <Data />

      <section className="end">
        <div className="block">
          <h2>Run a recall yourself</h2>
          <p className="lead">Break the income feed, find who it hurt, approve the repairs, then try to cheat the record.</p>
          <a className="button primary" href="#/console">Open the console</a>
          <p className="quiet">The applications are real public records with no names. The bank, its AI and the fault are simulated. Recourse is an early build with no login yet.</p>
          <p className="quiet">
            Photograph: <a href="https://commons.wikimedia.org/wiki/File:Blassenstein_Erlauftal_mit_Nebel_02_Panorama.JPG">fog in the Erlauf valley, Austria</a> by Uoaei1,{" "}
            <a href="https://creativecommons.org/licenses/by-sa/3.0/">CC BY-SA 3.0</a>, with the fog and clouds set in motion.
          </p>
        </div>
      </section>
    </main>
  );
}
