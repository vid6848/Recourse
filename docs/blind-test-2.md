# Rules of the second blind test

These rules and the code in `faultlab/blind.py` (as it was at commit `00e1b40`) were committed before any of the six states below was opened by Recourse. Recourse and its limits are not changed afterwards.

**Why again.** In the [first blind test](blind-test.md), real changes in applicants fooled the rules in 6 of 10 runs, and 51 people were offered a new decision without being harmed. A new rule should stop this: a unit error or swap is believed only if the same supplier's other inputs look normal in the same period. It was built on Vermont only, and it adds no new limit.

**Questions.** Does the new rule stop the false repairs? How many real faults does it cost?

**Data.** Alaska, Washington DC, Idaho, North Dakota, Rhode Island and West Virginia, all from 2024. These are the states left over from the list of 14 in the first test. The loan model learned from Vermont 2023, as before.

**Runs.** 150, which is 25 for each state. Applications, suppliers, dates and faults are drawn as in the first test. Only the mix is different.

| Runs | What is hidden |
|---|---|
| 48 | One fault that a fault file can describe |
| 24 | Two of those, of different kinds |
| 18 | A fault that no fault file can describe |
| 48 | A real change in who applies through one supplier |
| 12 | Nothing wrong: no change, or a harmless re-release |

**Real changes.** From some date, all or half of one supplier's applicants are replaced by other real applicants from one group. The group is the lower or higher half of income, loan amount, property value, loan-to-value or loan term, or everyone with one loan purpose. The first test had only the lower half of loan amounts, so this is a wider set.

**The comparison.** In every run the causes are also worked out without the new rule, from the same records. This shows what the rule changed.

**What counts.**
- Main result 1: the share of real-change runs in which Recourse blamed a fault, with and without the new rule. An alarm in these runs is not a mistake, because something did change.
- Main result 2: the share of runs with known faults in which it named exactly the right causes, with and without the new rule.
- Also reported: people offered a repair without being harmed, and everything the first test reported.
- The unit is a run. Shares of runs have 95% Wilson intervals. If Recourse crashes, the run counts as repairing nobody. No run is dropped or repeated.

**What it cannot show.**
- The faults and changes come from the same person who built Recourse, and the bank is simulated.
- The mix has more real changes than the first test, so totals over all runs cannot be compared between the two.
- A real change that moves only one input can still look like a unit error.
