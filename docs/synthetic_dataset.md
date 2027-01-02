# FinShield synthetic transaction dataset

This dataset provides a realistic transaction-style substitute for unavailable bank data. Every row and identifier is generated locally; it contains no real customer, bank, merchant, card, or transaction record.

## Generate it

From the project root:

```powershell
python tools/generate_synthetic_dataset.py
```

The default output is `datasets/synthetic/`. The fixed seed makes repeated runs reproducible. Use `--out PATH`, `--seed N`, or `--rows-per-step N` to change the output location, random seed, or dataset size.

## Dataset contents

The default dataset has 50,000 transactions over 50 daily steps. It contains exactly 15 frauds in each step: **750 frauds (1.5%)** overall. Fraud behavior changes at step 25: the synthetic signal that ranks fraud-like transactions changes from an account and velocity pattern to a remote purchase and authentication pattern. The change is deliberately constructed for temporal adaptation experiments; it is not evidence of a naturally occurring fraud shift.

Readable columns include synthetic transaction, customer, merchant, and device IDs; UTC timestamp; bank partition; amount; channel; merchant category; card-present and cross-border flags; account age and balance; credit limit and utilization; recent transaction and decline counts; device trust; merchant risk; geography distance; authentication; tokenization; fraud label; and a synthetic fraud-pattern tag. `fraud_pattern` is metadata for analysis and should not be used as a model input.

The CSV also contains `local_1` through `local_93` and `agg_1` through `agg_72`, the 165 numeric columns expected by FinShield's existing training and CSV upload code. Local columns summarize transaction, account, device, merchant, and risk signals. Aggregate columns represent rolling-window-style counts and signals. Since there is no real history, aggregate values are synthetic measurements rather than actual joins or computed customer histories.

The `bank` field divides rows among Aurora, Borealis, Cobalt, and a 15% shared set. The banks are intentionally non-identical: each receives most transactions from one synthetic customer segment, with overlap. The `upload_samples_step44/` files contain each bank's own rows only, with labels no newer than its configured confirmation delay at step 44 (steps 43, 40, and 36).

## Use and limits

The upload sample files are schema-compatible with the current Train together bank upload. The master CSV is for dataset inspection and analysis. The training script below creates a separate synthetic payment-scoring bundle. The precomputed Results and Simulation comparisons still come from the Elliptic-based experiment. Do not combine these rows with the existing Elliptic shared-set rows: both use the same 165 column names, but the feature meanings differ.

This dataset is suitable for developing and demonstrating the workflow, feature handling, time delays, class imbalance, and bank partitioning. It is not a validated substitute for a real financial dataset. Report results as synthetic-data results and disclose the chosen fraud patterns and generated correlations. The generator also includes its designed fraud signal among the numeric model features, so model scores measure learning this simulation and must not be presented as real-world fraud performance.

## Train and run FinShield on this dataset

From the project root, after installing the requirements:

```powershell
venv\Scripts\python.exe tools\generate_synthetic_dataset.py
venv\Scripts\python.exe tools\train_synthetic_model.py
$env:FINSHIELD_ARTIFACTS = "results/synthetic"
$env:PYTHONPATH = "backend"
venv\Scripts\python.exe -m uvicorn app:app --app-dir backend --port 8000
```

On macOS/Linux, set `FINSHIELD_ARTIFACTS=results/synthetic` and `PYTHONPATH=backend` before starting Uvicorn. The training script makes one XGBoost teacher per bank and time step, combines the teachers using FinShield's existing trust and transaction weighting, then trains a student on shared-set teacher predictions. It saves student models for steps 35–49 plus the data bundle used by the app in `results/synthetic/`. The original `results/` artifacts are left intact.

In this mode, payment scoring and the live training workflow read the synthetic bundle. The existing research Results page and saved comparison reports still describe the older Elliptic experiment; do not use those reports as metrics for this synthetic model.
