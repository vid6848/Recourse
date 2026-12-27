# Rules of the fourth blind test

These rules and the code in `faultlab/blind.py` were committed before any of the six states below was opened by Recourse. Recourse and its limits are not changed afterwards.

**Why again.** In the [third blind test](blind-test-3.md), 9,352 people were sent to a specialist because the right value of an input was lost, and 4,542 of them had been harmed. Recourse now tries the usual values of that input, taken from the healthy period. Someone who would be refused with every one of them is not sent. This was built on Vermont only.

**Questions.** How many needless referrals does this remove? How many harmed people does it miss?

**Data.** Alabama, Arkansas, Kansas, Kentucky, Louisiana and Oregon, all from 2024. Arkansas and Kansas are the two that the third test's draw left out. The other four were chosen by hand for their size, before their files were downloaded. None had been used before. The loan model learned from Vermont 2023, as before.

**Runs.** 150, which is 25 for each state. Everything is drawn as in the third test. Only the mix is different.

| Runs | What is hidden |
|---|---|
| 84 | A fault whose right values are lost |
| 30 | One fault that has a correction |
| 12 | Two of those, of different kinds |
| 18 | A real change in who applies through one supplier |
| 6 | Nothing wrong: no change, or a harmless re-release |

**The comparison.** In every run with a lost value, the same records are also recalled without the usual values. This shows what the change did.

**What counts.** In the runs with lost values that harmed someone:
- Main result 1: how many people were sent to a specialist and how many of them were harmed, with and without the usual values.
- Main result 2: the share of harmed people who were repaired or sent to a specialist, averaged over runs, with and without the usual values.
- Also reported: everything the third test reported, for every kind of run.
- Averages have 95% bootstrap intervals that draw states first and then runs. If Recourse crashes, the run counts as helping nobody. No run is dropped or repeated.

**What it cannot show.** The same limits as the third test. Someone whose true value was unusual can be missed.
