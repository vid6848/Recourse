# Rules of the fifth blind test

These rules and the code in `faultlab/blind.py` and `faultlab/many.py` were committed before any of the six states below was downloaded. Recourse and its limits are not changed afterwards.

**Why again.** Two weaknesses were left after the [fourth blind test](blind-test-4.md).

1. In 15 of 81 runs with lost values nobody was helped, and 10 of those raised no alarm. The monitor looked for values that were unusually low or high. A value stuck at an ordinary number is neither, and a unit error in one record out of four was too faint. The monitor now also looks for one value that repeats too often, and for values outside everything seen before.
2. Real changes in applicants were blamed on a fault in 3 of 24 runs in the third test and in 0 of 18 in the fourth, with no change in between. The rules now suggest an input fault only if the evidence is clearly stronger than an alarm needs (4.0, where an alarm needs 3.0).

Both were built on Vermont and on the eight states of the first test, which are used up.

**Data.** Maryland, Minnesota, Missouri, South Carolina, Tennessee and Wisconsin, all from 2024. They were chosen by hand for their size, before their files were downloaded. None had been used before. The loan model learned from Vermont 2023, as before.

**The comparison.** Everything is run twice on the same applications with the same faults: with the new code, and with Recourse as it was at commit 359dd65.

**Part 1: everything, from the records to the repairs.** 150 runs, which is 25 for each state, drawn as in the fourth test. Only the mix is different.

| Runs | What is hidden |
|---|---|
| 54 | A fault whose right values are lost |
| 24 | One fault that has a correction |
| 12 | Two of those, of different kinds |
| 48 | A real change in who applies through one supplier |
| 12 | Nothing wrong: no change, or a harmless re-release |

**Part 2: only the alarms and the causes.** A real change is blamed so rarely that 48 runs cannot measure it. So the same faults are also hidden in 2,100 runs without the database and the repairs: for each state 100 with lost values, 200 with a real change and 50 with nothing wrong.

**What counts.**
- Main result 1, from part 2: the share of runs with lost values that harmed someone and raised no alarm, before and after.
- Main result 2, from part 2: the share of real changes that were blamed on a fault, before and after.
- Main result 3, from part 1: the share of harmed people who were repaired or sent to a specialist in the runs with lost values, averaged over runs, before and after.
- Also reported: everything the fourth test reported.
- If Recourse crashes, the run counts as helping nobody. No run is dropped or repeated.

**What it cannot show.** The faults and the real changes are drawn from the same recipes as before, and the new code was built on those recipes. Only the states are new, so other kinds of fault may do worse. Runs within a state share applicants, so the intervals in part 2 are too narrow. The numbers for each state are given as well.
