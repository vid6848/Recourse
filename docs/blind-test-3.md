# Rules of the third blind test

These rules and the code in `faultlab/blind.py` (as it was at commit `09bb88c`) were committed before any of the six states below was opened by Recourse. Recourse and its limits are not changed afterwards.

**Why again.** In the first two tests, Recourse repaired almost nobody when a value was missing, stuck, shifted, capped or drifting, or in the wrong unit in only some records. The right values are not in the record, so no correction exists. Recourse can now say that a supplier's input is lost. Whoever was refused then goes to a specialist. Whoever was approved cannot have been harmed, and is left alone. The rules suggest this only if one input of a supplier moved and no correction explains it. The monitor also watches the debt ratio now. This was built on Vermont only, and the alarm limit is the same.

**Questions.** How many of the people harmed by such faults now reach a specialist? How many people are sent there for nothing?

**Data.** Connecticut, Iowa, Mississippi, Nevada, Oklahoma and Utah, all from 2024. A seeded random draw picked them from eight middle-sized states (AR, CT, IA, KS, MS, NV, OK, UT). None had been used before. The loan model learned from Vermont 2023, as before.

**Runs.** 150, which is 25 for each state. Everything is drawn as in the [second test](blind-test-2.md). Only the mix is different.

| Runs | What is hidden |
|---|---|
| 48 | One fault that has a correction |
| 18 | Two of those, of different kinds |
| 54 | A fault whose right values are lost |
| 24 | A real change in who applies through one supplier |
| 6 | Nothing wrong: no change, or a harmless re-release |

**What counts.**
- Main result 1: in the runs with lost values that harmed someone, the share of harmed people who were repaired or sent to a specialist, averaged over runs.
- Main result 2: in the same runs, how many people were sent to a specialist, and how many of them were harmed.
- Also reported: the same two figures for the other faults, real changes in which Recourse suggested a fault, and everything the first test reported.
- The unit is a run. Shares of runs have 95% Wilson intervals. Averages have 95% bootstrap intervals that draw states first and then runs. If Recourse crashes, the run counts as helping nobody. No run is dropped or repeated.

**What it cannot show.**
- A specialist is only the start of a repair. The test assumes nothing about what the specialist decides.
- The faults come from the same person who built Recourse, and the bank is simulated.
- It assumes that people accept each suggested cause.
