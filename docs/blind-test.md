# Rules of the blind test

These rules and the code in `faultlab/blind.py` (as it was at commit `592f28c`) were committed before any of the eight states below was opened by Recourse. Recourse and its limits were not changed afterwards.

**Question.** If something unknown goes wrong, how often does Recourse notice, find the cause and repair the right people?

**Data.** Eight states: Delaware, Hawaii, Maine, Montana, Nebraska, New Mexico, South Dakota and Wyoming, all from 2024. A seeded random draw picked them from a list of 14 smaller states (AK, DE, DC, HI, ID, ME, MT, NE, NM, ND, RI, SD, WV, WY), chosen for file size. None had been used before. The loan model learned from Vermont 2023, as in the other tests.

**Runs.** 200, which is 25 for each state. Each run samples 4,000 real applications, splits them between two to four suppliers, and sends them through the real decision API. The seed is the state and the run number, so nobody picks the faults.

| Runs | What is hidden |
|---|---|
| 96 | One fault that a fault file can describe: a unit error, two swapped inputs, a wrong cutoff or an older model |
| 32 | Two of those, of different kinds, each with its own dates and supplier |
| 40 | A fault that **no** fault file can describe: a value that is stuck, missing, shifted, capped or drifting, or a unit error in only some records |
| 32 | Nothing wrong: no change, a harmless re-release, or a real change in who applies |

Fields, sizes, dates, suppliers and lengths are random. Half of the unit errors use a common mistake such as 12 or 100, and the others any factor from 1.3 to 100, up or down. A change starts after application 600 at the earliest. Half of them last until the end of the run.

**What Recourse gets.** Only its own records. It runs its monitor and its rules, opens one case for the causes that pass their test, replays it, and sends the repairs after two approvals. The AI investigator is not used.

**The truth.** The same applications go to a clean copy of the model. A person is harmed if the bank said no and the clean copy says yes.

**What counts.**
- The unit is a run, never a person, because people in one run share one fault.
- Main result 1: the share of harmed people who are offered a new decision, averaged over the runs that harmed someone.
- Main result 2: the share of those runs in which every harmed person was offered one and nobody else was.
- Also reported: how often it noticed, how often it named exactly the right causes, false alarms, people offered a repair without being harmed, and results for each kind of fault and each state.
- If Recourse crashes, the run counts as repairing nobody. No run is dropped or repeated.
- Shares of runs have 95% Wilson intervals. Averages have 95% bootstrap intervals that draw states first and then runs.

**What it cannot show.**
- The faults come from the same person who built Recourse, and the bank is simulated.
- Each run is a random sample, so its applicants do not change over time unless the run says so.
- It assumes that people accept each cause that passed its test. A deliberate change of cutoff would look like a fault.

The results are in the [detailed results](results.md#the-blind-test), and [every run](blind-results.json) is listed.
