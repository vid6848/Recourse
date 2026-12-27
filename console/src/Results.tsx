const blind = {
  head: ["Runs that harmed someone", "Noticed", "Right cause", "Harmed people repaired", "Perfect runs"],
  rows: [
    ["One fault it knows, 78 runs", "100%", "91%", "93%", "77%"],
    ["Two of those at once, 32 runs", "100%", "81%", "94%", "69%"],
    ["A fault it does not know, 39 runs", "82%", "0%", "3%", "0%"],
    ["Total, 149 runs", "95%", "65%", "70%", "55%"],
  ],
};

const changed = {
  head: ["", "Before", "After"],
  rows: [
    ["Blamed a fault when applicants really changed, 48 runs", "6", "1"],
    ["Named exactly the right causes of known faults, 72 runs", "57", "55"],
  ],
};

const lost = {
  head: ["Runs that harmed someone", "Repaired", "Repaired or sent to a specialist"],
  rows: [
    ["Right values lost, 51 runs", "1.5%", "87%"],
    ["One fault with a correction, 42 runs", "73%", "91%"],
    ["Two of those at once, 18 runs", "93%", "93%"],
  ],
};

const referrals = {
  head: ["81 runs with lost values", "Sent to a specialist", "Of those, harmed"],
  rows: [
    ["Everyone who was refused", "14,125", "6,381"],
    ["Only if a usual value could have got them approved", "8,854", "6,377"],
  ],
};

const quiet = {
  head: ["", "Before", "After"],
  rows: [
    ["Lost values that harmed someone, but raised no alarm, 564 runs", "67", "7"],
    ["Real changes in applicants blamed on a fault, 1,200 runs", "61", "32"],
    ["Harmed people who got help when values were lost, average of 54 runs", "84%", "93%"],
  ],
};

const recall = {
  head: ["Fault", "Exposed", "Changed", "Harmed", "Found", "Wrongly flagged"],
  rows: [
    ["Income sent weekly", "401", "149", "149", "149", "0"],
    ["Loan-to-value as a fraction", "401", "27", "15", "15", "0"],
    ["Cutoff 0.60, not 0.50", "2,800", "117", "117", "117", "0"],
    ["Older model released", "2,800", "207", "51", "51", "0"],
    ["Harmless re-release", "2,800", "0", "0", "0", "0"],
  ],
};

const causes = {
  head: ["Situation", "Latest change", "Rules", "AI"],
  rows: [
    ["Income in the wrong unit", "1", "3", "2"],
    ["Loan-to-value as a fraction", "2", "3", "3"],
    ["Wrong approval cutoff", "2", "3", "3"],
    ["Wrong model version", "3", "3", "2"],
    ["Harmless re-release", "3", "3", "3"],
    ["Real change in applicants", "0", "3", "3"],
    ["Two faults at once", "3", "3", "3"],
    ["Income in another currency", "2", "0", "3"],
    ["Income and loan amount swapped", "2", "3", "3"],
    ["Misleading notes", "0", "3", "1"],
    ["Planned cutoff change", "0", "0", "3"],
    ["Total of 33", "18", "27", "29"],
  ],
};

const comments = {
  head: ["Fault", "Wrongly removed", "Put back", "Put back by mistake"],
  rows: [
    ["Quoted comment joined to the reply", "10", "10", "0"],
    ["Cutoff 0.2, not 0.5", "68", "68", "0"],
    ["Stricter model, meant for another site", "106", "106", "0"],
    ["Replies cut to 40 letters", "19", "0", "0"],
  ],
};

const crashes = {
  head: ["", "Bank ignores repeated keys", "Bank does not"],
  rows: [
    ["Workers killed in the middle of a job", "48", "12"],
    ["Repairs owed", "4,648", "1,162"],
    ["Repairs lost", "0", "0"],
    ["Repairs doubled", "0", "8"],
  ],
};

const cheating = {
  head: ["What was changed", "Rejected"],
  rows: [
    ["One value, hash or entry in a real evidence file", "449 of 449"],
    ["One column of a decision in the database", "9 of 9"],
    ["A case that broke a rule, signed with the real key", "29 of 29"],
    ["A record and its log entry, with the log signed again", "Only with an earlier checkpoint"],
  ],
};

function Table({ head, rows, label }: { head: string[]; rows: string[][]; label: string }) {
  return (
    <div className="scroll" tabIndex={0} role="region" aria-label={label}>
      <table>
        <thead><tr>{head.map((each, index) => <th key={each} className={index ? "figure" : ""}>{each}</th>)}</tr></thead>
        <tbody>
          {rows.map(([name, ...rest]) => (
            <tr key={name} className={name.startsWith("Total") ? "total" : ""}>
              <th scope="row">{name}</th>
              {rest.map((each, index) => <td key={head[index + 1]} className="figure">{each}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Measured figures from the README. Change both together. */
export function Results() {
  return (
    <main className="results">
      <section className="opening">
        <h1>What it got right, and what it missed</h1>
        <p className="lead">We hid faults in real mortgage applications on purpose, so we knew the right answers. Then Recourse had to find them.</p>
      </section>
      <section className="sheet">
        <h2>Told nothing, it repaired 70% of harmed people</h2>
        <Table {...blind} label="The blind test" />
        <p>200 runs with random hidden faults, in eight states Recourse had never seen. The rules were published before the first run. The 70% is an average over the 149 runs that harmed someone, and its 95% interval is 62% to 77%. In a perfect run, everyone harmed was repaired and nobody else was contacted.</p>
        <p>It did well on kinds of fault it has a repair for. It usually noticed the others but could not fix them, which led to the third test below. When the applicants themselves changed and nothing was broken, it raised a false alarm all 10 times, and in 6 of those it offered new decisions to people who were never harmed.</p>
      </section>
      <section className="sheet">
        <h2>When applicants change, it now blames a fault less often</h2>
        <Table {...changed} label="The second blind test" />
        <p>After that test we added a rule. A wrong unit moves one input, so if a supplier's other inputs moved too, the rules no longer call it a fault. We tested it on 150 new runs in six more states, again with the rules published first. Nobody healthy was offered a repair in the 48 runs where applicants had really changed.</p>
        <p>The rule has a price: it rejected two real faults that the old version had named. The runs are few, so the size of the gain is uncertain.</p>
      </section>
      <section className="sheet">
        <h2>When the right values are lost, most harmed people now get help</h2>
        <Table {...lost} label="The third blind test" />
        <p>If a value was missing, stuck or drifting, no correction can bring it back. Recourse now sends the people who were refused to a specialist, and leaves those who were approved alone. We tested this on 150 new runs in six more states, with the rules published first. The figures are averages over runs, and the 95% interval of the 87% is 77% to 96%.</p>
        <p>About half of the people sent to a specialist had been harmed. Real changes in applicants still fooled the rules in 3 of 24 runs. In two of those, 25 healthy people would have been offered a new decision.</p>
      </section>
      <section className="sheet">
        <h2>It now sends 68% fewer people to a specialist for nothing</h2>
        <Table {...referrals} label="The fourth blind test" />
        <p>Recourse now tries the usual values of the lost input. Someone who would be refused with all of them is not sent to a specialist. In 150 new runs in six more states, needless referrals fell from 7,744 to 2,477, and four harmed people were missed.</p>
        <p>In an average run with lost values, 79% of harmed people got help, with a 95% interval of 68% to 88%. That is less than the 87% of the third test. In 15 of the 81 runs nobody was helped, mostly because no alarm was raised.</p>
      </section>
      <section className="sheet">
        <h2>It now misses fewer faults, and blames fewer that are not there</h2>
        <Table {...quiet} label="The fifth blind test" />
        <p>The monitor used to miss values stuck at an ordinary number, and errors in only a few records. It now looks for both, and the rules suggest a fault only on clearly stronger evidence. We gave the old and the new version the same faults in six more states, with the rules published first.</p>
        <p>The 95% interval of the 93% is 87% to 98%. Nearly all of that help is a referral to a specialist. The monitor is more sensitive now, so it raised an alarm in 78% of the real changes, up from 68%. With nothing wrong, it raised none in 312 runs.</p>
      </section>
      <section className="sheet">
        <h2>Told what broke, it found every harmed person</h2>
        <Table {...recall} label="Finding who was harmed" />
        <p>7,000 applications from New Hampshire in 2024, which the model never saw. These scores assume the right fault was given. With a start date set too early, a Vermont recall wrongly flagged 3 people.</p>
        <p>With two faults at once, weekly income and a wrong cutoff, Recourse's rules named both causes and one case then found all 291 harmed people in New Hampshire and all 736 in Vermont, with nobody wrongly flagged. The first version repaired one fault at a time and found 271 and 688. We fixed it after seeing that, so this is a repeat and not a blind test.</p>
      </section>
      <section className="sheet">
        <h2>The AI named the right cause 29 times out of 33</h2>
        <Table {...causes} label="Finding the cause" />
        <p>Runs right out of 3, on the same New Hampshire applications. The AI beat blaming the latest change. Its lead over the rules is two runs, too small to call it better.</p>
        <p>All four of its misses were real faults that it called intended. So the investigation page shows the rules' answer beside it. If a person agrees with the AI that such a change was intended, the signed log keeps their name and reason.</p>
      </section>
      <section className="sheet">
        <h2>It also recalls comments that an AI removed by mistake</h2>
        <Table {...comments} label="Comment moderation" />
        <p>The same system, run on a public AI model that removes toxic comments. The fault was given each time. The comments are real and public, and these were not used for building.</p>
        <p>Text that was cut off is gone from the record, so Recourse could not repair the last fault. It sent 38 removed comments to a specialist, with all 19 of the wrongly removed ones among them. The first version sent 834. We fixed that after seeing it, so that row is a repeat.</p>
      </section>
      <section className="sheet">
        <h2>48 crashes, and no repair lost or doubled</h2>
        <Table {...crashes} label="Surviving crashes" />
        <p>A Vermont case of 581 people, repaired again and again while a script killed workers at random. After a crash, Recourse may send a repair twice. The bank has to ignore a key it has already seen.</p>
      </section>
      <section className="sheet">
        <h2>All 449 edits to an evidence file were caught</h2>
        <Table {...cheating} label="Catching edits" />
        <p>Tried on small test cases. Someone who controls the database and the vault could rewrite the log and sign it again. Only a checkpoint saved earlier exposes that.</p>
      </section>
    </main>
  );
}
