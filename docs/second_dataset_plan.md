# Test plan for the second dataset

Written on 26 December 2026, before any model was trained on this data. We had only looked at the number of payments and
frauds per two hours. Nothing below was changed after seeing results.

**Data.** The public credit card dataset of the ULB Machine Learning Group: 284,807 real card payments of two days, 492 frauds.
It has no links between payments, so every bank uses only its XGBoost teacher.

**Time.** 24 steps of two hours. Models go live at step 12 and are tested on steps 12 to 23.

**Banks.** 15% of the payments are shared without labels. The others go to three banks by the same rule as before: each bank
gets 70% of the payments of "its" type (three equal groups along the main direction of the data). Five random splits.

**Settings.** All settings stay as they are in `ml/trust.py`, `ml/trees.py` and `ml/simulate.py`. Label delays: 1, 4 and 8 steps,
in the three rotations used before.

**Test A, the data as it is.** We know of no sudden fraud change in these two days. We expect little or no gain from trust.

**Test B, a new kind of fraud.** We group all frauds into two types (k-means, two groups, on standardised columns). The smaller
type is removed from all data before step 16, so it appears for the first time in step 16. If our idea is right, trust in recent
experience should help here. This change is made by us and is not natural.

**Main measure.** PR-AUC over steps 12 to 23. Second measure: frauds found in the riskiest 0.5% of each step.

**Compared methods.** FinShield, each bank alone, equal trust, and the weighting rule of Fed-ET.

**What counts as success.** FinShield has a higher average PR-AUC than equal trust and than each bank alone, and the 95% range of
the gain over the five splits is above zero. We report the result either way.
