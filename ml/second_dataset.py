"""Step 8. The same method on real card payments (ULB credit card dataset), with the settings we already had.

The plan was written before the first run: docs/second_dataset_plan.md. The data has no links between payments,
so the banks use only their XGBoost teachers. Everything else comes unchanged from trust.py and trees.py.
"""
import argparse
import json
import time

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import average_precision_score

import trust
from config import BANKS, DATA, RESULTS, SHARED, SHARED_FRACTION, WORK
from evaluate import paired, summary
from simulate import PRACTICE
from trees import train_tree_student, train_tree_teacher

URL = "https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv"
FIRST, LAST, NEW_FRAUD, REVIEW = 12, 23, 16, 0.005
SETUPS = {"1-4-8": (1, 4, 8), "8-1-4": (8, 1, 4), "4-8-1": (4, 8, 1)}
METHODS = {"equal": (False, False, False), "fed_et": (False, "fed_et", False), "finshield": (True, True, True)}


def load_cards():
    file = DATA / "creditcard.csv"
    if not file.exists():
        pd.read_csv(URL).to_csv(file, index=False)
    table = pd.read_csv(file)
    x = table.drop(columns=["Time", "Class"]).to_numpy(np.float32)
    x = ((x - x.mean(0)) / x.std(0)).clip(-10, 10)
    return x, table["Class"].to_numpy(int), (table["Time"] // 7200).to_numpy(int)


def owners(x, seed):
    """The rule of data.py: each bank gets 70% of the payments of its own type."""
    rng, sample = np.random.default_rng(seed), x[::20]
    direction = np.linalg.svd(sample - sample.mean(0), full_matrices=False)[2][0]
    along = x @ direction
    kind = np.digitize(along, np.quantile(along, [1 / 3, 2 / 3]))
    chance = np.where(np.arange(len(BANKS)) == kind[:, None], 0.70, 0.15)
    bank = (rng.random(len(x))[:, None] > chance.cumsum(1)).sum(1).clip(max=len(BANKS) - 1)
    return np.where(rng.random(len(x)) < SHARED_FRACTION, SHARED, bank)


def run(seed, test):
    x, y, step = load_cards()
    if test == "new_fraud":
        kind = KMeans(2, n_init=10, random_state=0).fit_predict(x[y == 1])
        rare = np.zeros(len(y), dtype=bool)
        rare[np.where(y == 1)[0][kind == np.argmin(np.bincount(kind))]] = True
        keep = ~(rare & (step < NEW_FRAUD))
        x, y, step = x[keep], y[keep], step[keep]
    owner = owners(x, seed)
    frauds = np.array([[((owner == k) & (y == 1) & (step == s)).sum() for s in range(LAST + 1)] for k in range(len(BANKS))])
    teachers = {}

    def teacher(k, last):
        if (k, last) not in teachers:
            mine = (owner == k) & (step <= last)
            teachers[k, last] = train_tree_teacher(x[mine], y[mine], step[mine], last, seed)
        return teachers[k, last]

    tested = np.where((owner != SHARED) & (step >= FIRST))[0]
    out = {"y": y[tested], "step": step[tested]}
    for setup, delays in SETUPS.items():
        for name, (temporal, weighting, fraud_aware) in METHODS.items():
            rng, risk, alone = np.random.default_rng(seed), np.zeros(len(y)), np.zeros(len(y))
            for t in range(FIRST, LAST + 1):
                known = [t - d for d in delays]
                reports = np.array([np.where(np.arange(LAST + 1) <= h, frauds[k], 0) for k, h in enumerate(known)])
                share = trust.bank_trust(reports, t) if temporal else np.full(len(BANKS), 1 / len(BANKS))
                ask = lambda q: np.stack([teacher(k, h).predict_proba(q)[:, 1] for k, h in enumerate(known)])
                blend = lambda p: trust.blend(p, trust.fed_et_weights(p) if weighting == "fed_et" else
                                              trust.transaction_weights(p, share) if weighting else np.repeat(share[:, None], p.shape[1], 1))
                rows = np.where((owner == SHARED) & (step <= t))[0]
                p = ask(x[rows])
                answer = blend(p)
                importance = trust.lesson_importance(p, answer, step[rows], t) if fraud_aware else np.ones(len(rows))
                extra = trust.practice_questions(x[rows], importance, PRACTICE, rng)
                student = train_tree_student(np.vstack([x[rows], extra]), np.r_[answer, blend(ask(extra))],
                                             np.r_[importance, np.ones(PRACTICE)], seed)
                now = np.where((owner != SHARED) & (step == t))[0]
                own = ask(x[now])[owner[now], np.arange(len(now))]
                alone[now] = own
                risk[now] = trust.live_score(own, student.predict(x[now]), share[owner[now]])
            out[f"{setup}/{name}"], out[f"{setup}/alone"] = risk[tested], alone[tested]
    np.savez(WORK / f"cards_{test}_{seed}.npz", **out)


def measure(y, risk, step):
    found = 0
    for t in range(FIRST, LAST + 1):
        now = np.where(step == t)[0]
        found += y[now[np.argsort(-risk[now], kind="stable")[:max(1, round(len(now) * REVIEW))]]].sum()
    late = step >= NEW_FRAUD
    return {"pr_auc": average_precision_score(y, risk), "pr_auc_after": average_precision_score(y[late], risk[late]),
            "found": int(found), "frauds": int(y.sum())}


def collect():
    result = {}
    for test in ("as_it_is", "new_fraud"):
        for setup in SETUPS:
            found = {}
            for seed in range(5):
                f = np.load(WORK / f"cards_{test}_{seed}.npz")
                for name in (*METHODS, "alone"):
                    found.setdefault(name, []).append(measure(f["y"], f[f"{setup}/{name}"], f["step"]))
            pairs = {f"against_{other}": ("finshield", other) for other in ("equal", "alone", "fed_et")}
            result.setdefault(test, {})[setup] = {"scores": {n: summary(r) for n, r in found.items()}, "gains": paired(found, pairs)}
    (RESULTS / "second_dataset.json").write_text(json.dumps(result, indent=1))
    for test, setups in result.items():
        for setup, r in setups.items():
            print(test, setup, {n: (round(s["pr_auc"], 3), s["found"], s["frauds"]) for n, s in r["scores"].items()})
            print("   ", {n: (g["mean"], g["low"], g["high"]) for n, g in r["gains"].items()})


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--seed", type=int)
    args.add_argument("--test", default="as_it_is", choices=["as_it_is", "new_fraud"])
    a = args.parse_args()
    if a.seed is None:
        collect()
    else:
        start = time.time()
        run(a.seed, a.test)
        print(f"cards, {a.test}, split {a.seed}: {time.time() - start:.0f} s", flush=True)
