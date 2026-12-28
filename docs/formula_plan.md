# Plan for better formulas, written before the test run

1. Everything is chosen on Bitcoin time steps 23 to 34. The test steps 35 to 49 are run once, with what was chosen.
2. Chosen there so far (PR-AUC on steps 23 to 34, three splits): each bank's tabular teacher becomes 75% random forest
   (100 trees, a label 16 steps old counts half) and 25% the old XGBoost. 0.866 against 0.844 for XGBoost alone.
3. New formula, first version (choose student and own share): on steps 23 to 34 it scored 0.846, no better than the old
   formula (0.849). Dropped before the test.
4. We then tried seven simpler variants on steps 23 to 34. Chosen: self-checked trust (`check_advice` in ml/trust.py). The
   server trains two students, one with trust in recent experience and one with equal trust, and each bank uses the one
   that did better on the newest 8 time steps it has confirmed (at least 10 frauds, else trust). Score 0.855, old formula
   0.849, equal trust 0.859. These differences are small, so we expect little change on steps that have no sudden change.
5. Honest warning: the idea came from the failed test on card data. So the card data is no longer an unseen test for it,
   and the Bitcoin test steps have been looked at many times. A third dataset would be needed as proof.

## Result of the one test run (26 December 2026): not adopted

PR-AUC, 5 splits, steps 35 to 49. "Now" is the method in this project.

| When | Now | Random forest teacher | Forest plus self-checked trust |
|---|---|---|---|
| Aurora confirms first | 0.884 | 0.857 | 0.856 |
| Borealis confirms first | 0.848 | 0.827 | 0.827 |
| Cobalt confirms first | 0.834 | 0.818 | 0.818 |
| All quick | 0.884 | 0.858 | 0.857 |
| Card data, as it is | 0.785 | 0.755 | 0.759 |
| Card data, new fraud | 0.670 | 0.647 | 0.648 |

Both changes looked good or harmless on the earlier steps and were not better on the test. We kept the old formulas and did
not tune further against the test steps. Our reading, not tested: steps 23 to 34 have no sudden change, so they cannot show
how a method copes with one.

To repeat the trial: `patch -p1 < docs/formula_trial/forest_and_selfcheck.patch`, then `ml/run_all.sh`.
`docs/formula_trial/earlier_steps.py` is the replay on steps 23 to 34 (paths inside it point to the machine it ran on).
