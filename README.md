# FinShield

Three banks catch fraud together without sharing customer data. Each bank trains its own models ("teachers"). A central
server decides which bank to trust at each moment, blends their answers, and teaches one small model (the "student").
Every bank then scores its payments with the student and its own teacher.

## Start the website

```bash
cd "Final year project"
./start.sh
```

Open http://localhost:8000. Stop with Ctrl+C. Only the page *Train together* trains models live. All other pages read the saved files in `results/`.

### With the banks as separate programs

```bash
./start_federated.sh
```

Each bank then runs as its own program and loads only its own file. The website acts as the central server and reaches them
over HTTP. The *Train together* pages list every message that carried data, with its size. The script prints how to switch a
bank off; the server then continues with the other two. The result is the same as with `./start.sh` (test TC16).

What this does and does not show: the programs run on one computer, with no login or encryption. The screen itself goes
through the website, so an uploaded CSV file passes through it on the way to the bank. The other pages still read the saved
files. The exam in step 5 sends risks and true answers back, for the comparison table only.

The front page is a live dashboard: **Start payment stream** replays test transactions through the scoring service. The *About* page has an 11-minute demo plan. The menu has five parts: Home, The idea, Live demo, Results and System.

| Page | What to show |
|---|---|
| Home | The project in short, the main result and the demo plan |
| How it works | One real transaction: three bank answers, their weights, the blended answer |
| Our research | The problem, related papers, the novelties with sliders, how much each one helps, and the second dataset |
| Train together | Each bank adds its data, trains its teacher and sends its answers. The central server then shows all formulas with real numbers and trains the student |
| All payments | A bank's payments, riskiest first: search, fraud trail, how strict to be, and checking a whole CSV file |
| Simulation | Press Play. Fraud changes at step 43; compare the three lines and watch the fraud change warning |
| One payment | Pay with one transaction and see what the bank sends, receives and does |
| Alerts | Look at a held payment, decide, then see what it really was. Print a case report |
| Audit | Let a bank lie, run the audit, change a log entry in secret, and add privacy noise |
| Results | Comparison with other methods, and what each part adds |
| Design | Architecture and UML diagrams, modules, and how a bank connects |
| Test cases | The last complete test run |

## Documents

| Folder | What is in it |
|---|---|
| `report/` | The project report (Word and PDF) and the viva questions |
| `presentation/` | Your original slides and the updated copy |
| `docs/diagrams/` | The diagrams. Files ending in `.mmd` are Mermaid text that you can edit |

## The code, in reading order

| File | What it does |
|---|---|
| `ml/config.py` | All settings |
| `ml/data.py` | Splits the Elliptic Bitcoin graph into three banks and one shared, unlabelled set |
| `ml/models.py` | The GraphSAGE + Transformer teacher and the GraphSAGE student |
| `ml/teachers.py` | Each bank trains two teachers (XGBoost, GraphSAGE + Transformer) again at every time step |
| **`ml/trust.py`** | **The four novelties** |
| `ml/trees.py` | The XGBoost teacher and the small student |
| `ml/student.py` | The GraphSAGE student, only for comparison |
| `ml/simulate.py` | Replays steps 35 to 49 in order |
| `ml/evaluate.py` | Compares all methods over five data splits, writes `results/results.json` |
| `ml/second_dataset.py` | The same method on 284,807 card payments (plan: `docs/second_dataset_plan.md`) |
| `ml/export.py` | Packs the demo files for the website |
| `backend/` | `workflow.py` runs the live training, `scoring.py` scores a payment, `audit.py` checks reported frauds, `bank.py` is everything inside a bank, `banknode.py` runs one bank alone, `app.py` is the API, `database.py` stores alerts |
| `frontend/src/` | One file per page |

## The four novelties and where they are

| On the slides | In simple words | Function in `ml/trust.py` |
|---|---|---|
| Temporal-aware teacher selection | Trust the bank that confirmed frauds recently | `bank_trust`, `live_score` |
| Transaction-level adaptive weighting | A bank that is sure counts more for that transaction | `transaction_weights` |
| Fraud-aware knowledge distillation | Hard, rare and recent cases teach the student more | `lesson_importance`, `practice_questions` |
| Audited trust (added later, not on the first slides) | An auditor opens reported cases, so lying does not pay | `catch_chance`, `backend/audit.py` |

## Results

Each cell shows PR-AUC on all test steps / frauds caught after the change in step 43 (out of 121, average of five data splits).

| Method | Aurora first | Borealis first | Cobalt first | All quick |
|---|---|---|---|---|
| Trained once, never updated | 0.816 / 6 | 0.813 / 5 | 0.812 / 5 | 0.816 / 7 |
| Same method, equal trust | 0.855 / 42 | 0.836 / 29 | 0.835 / 31 | 0.871 / 55 |
| Each bank alone | 0.869 / 52 | 0.824 / 32 | 0.831 / 39 | 0.877 / 55 |
| Weighting rule of Fed-ET (Cho et al., 2022) in our system | 0.858 / 44 | 0.835 / 28 | 0.836 / 32 | 0.870 / 53 |
| **FinShield** | 0.884 / 61 | 0.848 / 31 | 0.834 / 39 | 0.884 / 61 |
| One model on all raw data (not allowed) | 0.902 / 67 | 0.872 / 56 | 0.869 / 54 | 0.918 / 76 |

What each novelty adds (Aurora first, PR-AUC):

| Version | PR-AUC |
|---|---|
| Equal trust | 0.855 |
| + trust in recent experience | 0.884 |
| + per-transaction weights | 0.885 |
| + fraud-aware lessons (complete) | 0.884 |
| Complete, without practice questions | 0.882 |
| Complete, with a GraphSAGE student | 0.856 |

**Read this before the viva.** Trust in recent experience is the novelty that works. The other two change the score by 0.002 or
less, so do not claim that they improve accuracy. FinShield beats each bank alone in 5 of 5 splits in three situations, but only
3 of 5 when Cobalt is first, where the average is about level. After the change even FinShield misses about half of the frauds.

## The new tests (Aurora first, PR-AUC)

| Test | Result |
|---|---|
| Cobalt claims 200 false frauds per step, no audit / with audit | 0.832 / 0.886 |
| Noise on fraud counts, epsilon 1 | 0.884 |
| Banks send only "fraud" or "normal" | 0.875 |
| Half-life 1, 2, 4, 8 steps | 0.886, 0.884, 0.877, 0.868 |
| **Second dataset, as it is: FinShield / equal trust** | **0.785 / 0.810** |
| **Second dataset, new fraud type: FinShield / equal trust** | **0.670 / 0.726** |

**The second dataset test failed.** Trust in recent experience helped after the sudden change in the Bitcoin data, but not on
the card data. Say this openly. Do not change settings to make it pass: that would make the test worthless.

## The formulas

1. **Which bank do we trust?** points = frauds confirmed × ½^(age ÷ 2), added up over all steps. trust = the bank's points ÷ all points.
2. **How much does a bank count for one payment?** confidence = |2 × answer − 1|. weight = trust × e^confidence, scaled to add up to 100%.
3. **What does the student study most?** importance = (1 + 4 × server's answer) × (1 + 8 × disagreement) × ½^(age ÷ 4).
4. **Risk at a bank** = trust × its own teacher + (1 − trust) × the student.

Age is counted in time steps. Disagreement is the standard deviation of the banks' answers. The numbers 2, 4, 8 are settings we chose.

## Live training and the full system

The page *Train together* uses the same formulas and the same code, but only the XGBoost teachers, because the graph teachers need
minutes. Its numbers therefore differ a little from the Results page. Teacher models stay inside the banks. Only their answers and the
fraud counts go to the central server. When the server makes practice payments, each bank's teacher answers them too.

## Rules we follow so the test is fair

- A bank with a label delay of 4 steps never uses a label before it is 4 steps old. This holds for training and for trust.
- The server and the student never see any label.
- The student for step 40 is trained on shared transactions up to step 40, without labels, and then scores the banks' step 40.
- Every method is measured on the same transactions and the same five data splits.

## Limits to say openly

- The banks are simulated from one public dataset, and all of it runs on one computer, also when they are separate programs.
- We chose the method while looking at steps 35 to 49. On a second dataset it did not beat equal trust.
- Noise gives the fraud counts differential privacy. The shared predictions have no formal guarantee.
- The deployed student is a set of 150 small decision trees, because it did better than the GraphSAGE student. Present the updated slides: the first version still says GraphSAGE.
- The audit needs a neutral auditor and was tested only on invented cases.
- Banks learn from analyst decisions only when you tick the box on *Train together*. We have not measured how much this helps.
- The fraud change warning noticed step 43 in all five splits (Aurora first), but it also gave 4 false warnings before it.
- Our search for related papers was short. A full literature review is needed before publishing.

## Rebuild everything

`./ml/run_all.sh` recreates all results from the dataset. It takes about 2.5 hours. Tests: `venv/bin/python -m pytest tests -q`
(run `venv/bin/pip install pytest httpx` once first).

The first version of the project is kept in `old_version/`.

## Attempt to improve accuracy (not adopted)

A stronger teacher (random forest mixed with XGBoost) and a self-checked trust formula were chosen on steps 23 to 34 and
tested once. PR-AUC fell from 0.884 to 0.857 and 0.856, so the method is unchanged. See `docs/formula_plan.md`.
