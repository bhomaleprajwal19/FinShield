"""Train FinShield's deployable XGBoost teachers and students on the generated card dataset.

Run after tools/generate_synthetic_dataset.py. Outputs a self-contained artifact
bundle in results/synthetic; it does not replace the existing Elliptic results.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ml"))
import trust  # noqa: E402
from trees import train_tree_student  # noqa: E402

BANKS = ["Aurora Bank", "Borealis Credit", "Cobalt Trust"]
SHARED = 3
DELAYS = [1, 4, 8]
FEATURES = [f"local_{i}" for i in range(1, 94)] + [f"agg_{i}" for i in range(1, 73)]
FIRST_STEP, LAST_STEP = 35, 49


def average_precision(y: np.ndarray, risk: np.ndarray) -> float:
    order = np.argsort(-risk, kind="stable")
    hits = (y[order] == 1).astype(np.float64)
    return float((np.cumsum(hits) / np.arange(1, len(hits) + 1))[hits.astype(bool)].mean()) if hits.any() else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=ROOT / "datasets" / "synthetic" / "finshield_synthetic_transactions.csv")
    parser.add_argument("--out", type=Path, default=ROOT / "results" / "synthetic")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()

    table = pd.read_csv(args.csv)
    required = ["transaction_id", "step", "bank", "fraud", *FEATURES]
    missing = [name for name in required if name not in table.columns]
    if missing:
        raise SystemExit(f"Dataset is missing required columns: {', '.join(missing[:5])}")
    # Match the existing upload/scoring path, which clips numeric model inputs.
    x = np.clip(table[FEATURES].to_numpy(dtype=np.float32), -10, 10)
    y = table["fraud"].to_numpy(dtype=np.int8)
    step = table["step"].to_numpy(dtype=np.int16)
    owner = np.array([SHARED if name == "Shared set" else BANKS.index(name) for name in table["bank"]], dtype=np.int8)
    tx_id = table["transaction_id"].to_numpy(dtype=np.int64)
    args.out.mkdir(parents=True, exist_ok=True)
    model_dir = args.out / "students"
    model_dir.mkdir(parents=True, exist_ok=True)

    # The student and live workflow see only bank labels on private rows.
    visible_y = np.where(owner == SHARED, -1, y).astype(np.int8)
    np.savez_compressed(args.out / "bank_files.npz", x=x.astype(np.float16), y=visible_y,
                        step=step, owner=owner, tx_id=tx_id)
    demo = np.where((owner != SHARED) & (step >= FIRST_STEP) & (step <= LAST_STEP))[0]
    demo_x, demo_y = x[demo], y[demo]
    demo_step, demo_owner, demo_id = step[demo], owner[demo], tx_id[demo]
    # Relationships are derived only from matching generated customer/device IDs.
    # No proximity or random edges are introduced.
    demo_customer = table["customer_id"].to_numpy()[demo]
    demo_device = table["device_id"].to_numpy()[demo]
    edges = set()
    for values in (demo_customer, demo_device):
        groups = {}
        for node, value in enumerate(values):
            groups.setdefault((int(demo_owner[node]), value), []).append(node)
        for nodes in groups.values():
            for pos, a in enumerate(nodes):
                for b in nodes[pos + 1:]:
                    edges.add((a, b))
    links = np.asarray(sorted(edges), dtype=np.int64).T if edges else np.empty((2, 0), dtype=np.int64)
    own_answer = np.full(len(demo), np.nan, dtype=np.float32)
    own_trust = np.zeros(len(demo), dtype=np.float32)
    risk = np.zeros(len(demo), dtype=np.float32)
    limits: dict[str, dict[str, float]] = {}
    metrics_by_step = []
    start = time.time()

    for now in range(FIRST_STEP, LAST_STEP + 1):
        confirmed = np.zeros((len(BANKS), LAST_STEP + 1), dtype=np.float32)
        teachers = []
        known_to = [now - delay for delay in DELAYS]
        for bank, cutoff in enumerate(known_to):
            train_rows = np.where((owner == bank) & (step <= cutoff))[0]
            train_y = y[train_rows]
            if len(np.unique(train_y)) < 2:
                raise RuntimeError(f"Bank {BANKS[bank]} has only one class by step {now}")
            model = xgb.XGBClassifier(
                n_estimators=200, max_depth=6, learning_rate=0.1, subsample=0.8,
                colsample_bytree=0.3, tree_method="hist", n_jobs=args.jobs,
                random_state=20261229 + bank + now,
                scale_pos_weight=float((train_y == 0).sum() / max(1, (train_y == 1).sum())),
                eval_metric="logloss",
            )
            model.fit(x[train_rows], train_y)
            teachers.append(model)
            for s in range(1, min(cutoff, LAST_STEP) + 1):
                confirmed[bank, s] = int(((owner == bank) & (step == s) & (y == 1)).sum())

        bank_trust = trust.bank_trust(confirmed, now)
        shared_rows = np.where((owner == SHARED) & (step <= now))[0]
        shared_answers = np.stack([m.predict_proba(x[shared_rows])[:, 1] for m in teachers])
        shared_weights = trust.transaction_weights(shared_answers, bank_trust)
        blended = trust.blend(shared_answers, shared_weights)
        importance = trust.lesson_importance(shared_answers, blended, step[shared_rows], now)
        student = train_tree_student(x[shared_rows], blended, importance, seed=20261229 + now, jobs=args.jobs)
        student.get_booster().save_model(model_dir / f"step_{now}.ubj")

        rows = np.where(demo_step == now)[0]
        if not len(rows):
            continue
        student_risk = student.predict(demo_x[rows])
        for bank, model in enumerate(teachers):
            bank_rows = rows[demo_owner[rows] == bank]
            if not len(bank_rows):
                continue
            local = model.predict_proba(demo_x[bank_rows])[:, 1]
            own_answer[bank_rows] = local
            own_trust[bank_rows] = bank_trust[bank]
            risk[bank_rows] = bank_trust[bank] * local + (1 - bank_trust[bank]) * student_risk[demo_owner[rows] == bank]
        risk_now = risk[rows]
        limits[str(now)] = {
            "hold": min(0.50, float(np.quantile(risk_now, 0.95))),
            "check": min(0.20, float(np.quantile(risk_now, 0.90))),
        }
        metrics_by_step.append({"step": now, "transactions": int(len(rows)), "frauds": int(demo_y[rows].sum()),
                               "pr_auc": average_precision(demo_y[rows], risk_now),
                               "caught_in_top_5_percent": int(demo_y[rows][np.argsort(-risk_now)[:max(1, round(len(rows) * .05))]].sum())})
        print(f"step {now}: trained 3 teachers + student; PR-AUC {metrics_by_step[-1]['pr_auc']:.3f}", flush=True)

    # Scorer recalculates these cutoffs from model scores when it loads each step.
    np.savez_compressed(args.out / "demo_transactions.npz", own_answer=own_answer, own_trust=own_trust,
                        x=demo_x, y=demo_y, step=demo_step, tx_id=demo_id, owner=demo_owner,
                        links=links)
    summary = {
        "dataset": "FinShield synthetic card and account transactions",
        "rows": int(len(table)), "frauds": int(y.sum()), "fraud_rate": float(y.mean()),
        "scored_rows": int(len(demo)), "training_period": [FIRST_STEP, LAST_STEP],
        "model": "Three delayed bank XGBoost teachers; trust weighted XGBoost student trained on shared teacher predictions",
        "features": len(FEATURES), "features_used": FEATURES,
        "mean_pr_auc": float(np.mean([item["pr_auc"] for item in metrics_by_step])),
        "mean_frauds_caught_top_5_percent": float(np.mean([item["caught_in_top_5_percent"] for item in metrics_by_step])),
        "steps": metrics_by_step, "decision_limits": limits,
        "label_note": "Synthetic labels are generated by the project's designed score; results are synthetic-data results.",
        "seconds": round(time.time() - start, 1),
    }
    (args.out / "synthetic_training.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved deployable artifacts to {args.out}; mean PR-AUC {summary['mean_pr_auc']:.3f}", flush=True)


if __name__ == "__main__":
    main()
