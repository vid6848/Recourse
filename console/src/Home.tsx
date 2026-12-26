import {
  ArrowsClockwiseIcon, BankIcon, BellRingingIcon, BriefcaseIcon, CalendarDotsIcon, CoinsIcon, FingerprintIcon, FirstAidKitIcon, GraduationCapIcon,
  HandCoinsIcon, HandHeartIcon, HouseLineIcon, KeyIcon, LightningIcon, MagnifyingGlassIcon, PercentIcon, PlugsIcon, ScalesIcon, SealCheckIcon, StackIcon, TagIcon, UsersThreeIcon,
} from "@phosphor-icons/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { ANSWERS } from "./answers.ts";
import { Crowd, People } from "./Crowd.tsx";
import { Glass } from "./Glass.tsx";
import { NewHampshire, Street, Vermont } from "./Houses.tsx";
import type { Area, Scene } from "./stage.ts";
import { number } from "./words.ts";

// What the AI would have said with the right incomes: the wrongly refused approved, the mistaken approval refused.
const CORRECT = ANSWERS.replaceAll("H", "T").replaceAll("C", "t");

const narrow = (width: number) => width < 900;

const heroArea = (width: number, height: number): Area => ({ x: -20, y: height * (narrow(width) ? 0.66 : 0.53), width: width + 40, height: height * (narrow(width) ? 0.35 : 0.49) });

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
  { scene: "repaired", title: "Put it right, with two people agreeing", icon: <HandHeartIcon /> },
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
    name: "Vermont", year: 2023, job: "The practice set", Scene: Vermont,
    about: "Recourse was built and tried out on these. The demo uses them too.",
    count: 13970, approved: 79, income: 104, loan: 165, home: 355,
    bands: [319, 1285, 2368, 2329, 1808, 1405, 955, 681, 432, 325, 251, 188, 1079],
  },
  {
    name: "New Hampshire", year: 2024, job: "The final exam", Scene: NewHampshire,
    about: "Another state and a later year, kept aside. 7,000 of these were picked at random for the scores below.",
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

const FIELDS: [ReactNode, string, string][] = [
  [<CoinsIcon />, "Yearly income", "$104,000"],
  [<HandCoinsIcon />, "Loan amount", "$165,000"],
  [<HouseLineIcon />, "Home value", "$355,000"],
  [<PercentIcon />, "Loan as a share of the home", "46%"],
  [<ScalesIcon />, "Debt payments against income", "39%"],
  [<CalendarDotsIcon />, "Years to repay", "30"],
  [<TagIcon />, "Reason for the loan", "Buying a home"],
  [<BankIcon />, "Type of loan", "Conventional"],
  [<StackIcon />, "First or second loan on it", "First"],
  [<KeyIcon />, "Who will live there", "The owner"],
];

function Data() {
  return (
    <section className="data block" aria-labelledby="data">
      <h2 id="data">Two states of real mortgage applications</h2>
      <p className="lead">Most US mortgage lenders must publish the applications they get, without names. We used two states: one to build with, one to be tested on.</p>
      <div className="states">
        {STATES.map(({ name, year, job, Scene, about, count, approved, income, loan, home, bands }) => (
          <article key={name}>
            <Scene />
            <div className="state-text">
              <h3>{name} {year}</h3>
              <p><strong>{job}.</strong> {about}</p>
              <dl>
                <div><dt><UsersThreeIcon /> Applications</dt><dd>{number(count)}</dd></div>
                <div><dt><SealCheckIcon /> Approved by the lender</dt><dd>{approved}%</dd></div>
                <div><dt><CoinsIcon /> Middle income</dt><dd>${income},000</dd></div>
                <div><dt><HandCoinsIcon /> Middle loan</dt><dd>${loan},000</dd></div>
                <div><dt><HouseLineIcon /> Middle home value</dt><dd>${home},000</dd></div>
              </dl>
              <Incomes bands={bands} name={name} />
            </div>
          </article>
        ))}
      </div>
      <h3 className="sees">What the AI sees about one person</h3>
      <ul className="fields">
        {FIELDS.map(([icon, name, value]) => <li key={name}>{icon}<span>{name}</span><b>{value}</b></li>)}
      </ul>
      <p className="quiet">A made-up applicant, using middle values from Vermont where there is one. The AI is not given anyone's race, sex or age.</p>
    </section>
  );
}

const USES: { name: string; icon: ReactNode; what: string; case: string; link: [string, string]; recall: string }[] = [
  {
    name: "Mortgages", icon: <HouseLineIcon />, what: "Who gets a home loan",
    case: "A Wells Fargo tool wrongly denied about 870 customers help with their loans. About 545 of them lost their homes.",
    link: ["Fortune", "https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/"],
    recall: "This is what Recourse does today, in the example on this page.",
  },
  {
    name: "Benefits", icon: <HandCoinsIcon />, what: "Who gets state support",
    case: "Michigan's unemployment system wrongly accused about 40,000 people of fraud between 2013 and 2015.",
    link: ["Bridge Michigan", "https://bridgemi.com/michigan-politics/michiganders-falsely-accused-jobless-fraud-share-20m-settlement/"],
    recall: "A recall would rerun each accusation without the fault, then list the people owed their money back.",
  },
  {
    name: "Healthcare", icon: <FirstAidKitIcon />, what: "Who gets care, and how much",
    case: "In Arkansas, cerebral palsy was coded wrongly in a care formula. Hundreds of people got the wrong hours of home care, mostly too few.",
    link: ["The Verge, republished", "https://ihpi.umich.edu/news/what-happens-when-algorithm-cuts-your-health-care"],
    recall: "A recall would work out each patient's hours again and send the shortfalls to a specialist.",
  },
  {
    name: "Hiring", icon: <BriefcaseIcon />, what: "Whose application gets read",
    case: "A US regulator said iTutorGroup's software rejected more than 200 people because of their age. The firm paid $365,000 and denied wrongdoing.",
    link: ["EEOC", "https://eeoc.gov/newsroom/itutorgroup-pay-365000-settle-eeoc-discriminatory-hiring-suit"],
    recall: "A recall would rerun the applications without the age rule and invite back those who should have passed.",
  },
  {
    name: "Exams", icon: <GraduationCapIcon />, what: "Which grade a student gets",
    case: "With exams cancelled in 2020, a formula in England lowered 39% of the A-level grades that teachers had given.",
    link: ["Tes", "https://www.tes.com/news/levels-2020-39-teachers-grades-moderated-down"],
    recall: "A recall would show which grades change under a corrected formula, student by student.",
  },
];

function Uses() {
  const [at, setAt] = useState(0);
  const use = USES[at];
  return (
    <section className="uses block" aria-labelledby="uses">
      <h2 id="uses">Anywhere a machine says yes or no</h2>
      <p className="lead">Mortgages are the first example. The same kind of mistake has happened in other places.</p>
      <div className="use">
        <div className="use-names" role="group" aria-label="Places to use Recourse">
          {USES.map(({ name, icon, what }, index) => (
            <button key={name} aria-pressed={index === at} onClick={() => setAt(index)} style={{ "--hue": 20 + index * 62 } as React.CSSProperties}>
              {icon}<span><b>{name}</b>{what}</span>
            </button>
          ))}
        </div>
        <div className="use-case" key={use.name} aria-live="polite" style={{ "--hue": 20 + at * 62 } as React.CSSProperties}>
          <span className="use-icon" aria-hidden="true">{use.icon}</span>
          <h3>What went wrong</h3>
          <p className="big">{use.case} <a href={use.link[1]}>{use.link[0]}</a></p>
          <h3>What a recall would do</h3>
          <p>{use.recall}</p>
        </div>
      </div>
      <p className="quiet">Only mortgages are built. Another field needs its own inputs and decision rule, which Recourse keeps in one file. None of these organisations use Recourse.</p>
    </section>
  );
}

export function Home() {
  return (
    <main className="home">
      <section className="hero">
        <Street />
        <Crowd codes={ANSWERS} scene="crowd" lens area={heroArea} label="1,053 people who asked for a mortgage. Those the AI approved are in colour, those it refused are grey." />
        <div className="hero-text">
          <h1>Recall bad AI decisions</h1>
          <div className="hero-say">
            <p className="lead">When a car has a fault, its maker calls it back. Recourse does that for AI. It finds everyone a fault hurt, corrects each case and proves it.</p>
            <div className="row">
              <a className="button primary" href="#/console">Open the console</a>
              <button onClick={() => document.getElementById("how")!.scrollIntoView({ behavior: "smooth" })}>See how it works</button>
            </div>
          </div>
        </div>
        <Glass className="key" bezel={16} strength={50} frost={6}>
          <p><HouseLineIcon /> 1,053 people asked for a mortgage</p>
          <ul>
            <li><People right={3} of={3} label="" /> Approved</li>
            <li><People right={0} of={1} label="" /> Refused</li>
            <li><MagnifyingGlassIcon /> Refused by mistake</li>
          </ul>
        </Glass>
      </section>

      <section className="why">
        <div className="block">
          <h2>Fixing the AI does not fix the people</h2>
          <p className="lead">A company that finds a fault in its AI repairs it for tomorrow. Those it refused yesterday stay refused. Recourse goes back for them.</p>
          <div className="cases">
            <a href="https://fortune.com/2018/11/07/wells-fargo-error-foreclosures/">
              <HouseLineIcon />
              <b>545</b>
              <span>people lost their homes after a Wells Fargo tool wrongly denied them help. The error ran from 2010 to 2018.</span>
              <cite>Read it in Fortune</cite>
            </a>
            <a href="https://files.consumerfinance.gov/f/documents/cfpb_equifax-inc-consent-order_2025-01.pdf">
              <PercentIcon />
              <b>600,000</b>
              <span>people got a credit score at least 10 points too low because of coding errors at Equifax.</span>
              <cite>Read the regulator's order</cite>
            </a>
          </div>
        </div>
      </section>

      <Story />
      <Data />

      <section className="proof">
        <div className="block">
          <h2>We broke it on purpose to see if it works</h2>
          <p className="lead">Hiding the faults ourselves meant we knew the right answers. Then we compared.</p>
          <dl>
            <div>
              <dt><MagnifyingGlassIcon /> 332 of 332</dt>
              <dd>
                <strong>harmed people found, with nobody wrongly flagged</strong>
                Four different faults in 7,000 applications from New Hampshire. Recourse was told the fault and had to find the people. With two faults at once it found 271 of 291, because it repairs one fault at a time.
              </dd>
            </div>
            <div>
              <dt><LightningIcon /> 29 of 33</dt>
              <dd>
                <strong>causes named correctly by the AI</strong>
                <People right={29} of={33} label="29 of 33" />
                Plain rules got 27, and blaming the latest change got 18. All four misses were real faults that the AI called intended, so the rules' answer is always shown beside it.
              </dd>
            </div>
            <div>
              <dt><HandHeartIcon /> 0 lost</dt>
              <dd>
                <strong>out of 4,648 repairs, and none sent double</strong>
                A script killed the workers 48 times in the middle of a job. This needs a bank that ignores a repair it has already seen.
              </dd>
            </div>
            <div>
              <dt><FingerprintIcon /> 449 of 449</dt>
              <dd>
                <strong>edits to an evidence file caught</strong>
                Someone holding both the database and the signing keys could still rewrite the log. A checkpoint saved earlier exposes that.
              </dd>
            </div>
          </dl>
          <a className="button" href="#/results">See the full results</a>
        </div>
      </section>

      <Uses />

      <section className="end">
        <div className="block">
          <h2>Run a recall yourself</h2>
          <p className="lead">Break the income feed, find who it hurt, approve the repairs, then try to cheat the record.</p>
          <a className="button primary" href="#/console">Open the console</a>
          <p className="quiet">The applications are real public records with no names. The bank, its AI and the fault are simulated. Recourse is an early build with no login yet.</p>
        </div>
        <Street />
      </section>
    </main>
  );
}
