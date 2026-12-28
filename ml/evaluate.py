"""Step 6. Turn the replays into the numbers shown on the website, averaged over five data splits.

PR-AUC is the main score: how well the model puts real frauds at the top of its list (1.0 is perfect).
We do not use plain accuracy, because a model that never finds any fraud would still be about 93% accurate.
"""
import json

import numpy as np
import xgboost as xgb
from scipy.stats import t as t_table
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score

import trust
from config import BANKS, FIRST_LIVE_STEP, LAST_STEP, RESULTS, SHARED, SHIFT_STEP, WORK
from simulate import CONDITIONS, out_file
from teachers import load
from trees import age_weight

SEEDS = range(5)
SETUPS = {"1-4-8": "Aurora Bank confirms fraud first", "8-1-4": "Borealis Credit confirms fraud first",
          "4-8-1": "Cobalt Trust confirms fraud first", "1-1-1": "All banks confirm quickly"}
MAIN = "1-4-8"
REVIEW_SHARE = 0.05       # analysts can check 5% of each step's transactions
STEPS = range(FIRST_LIVE_STEP, LAST_STEP + 1)


def pooled_reference(g, rows, delays, seed):
    """Not allowed in real life: one model trained on all banks' raw data. It shows what privacy costs us."""
    cache = WORK / f"pooled_{seed}_{'-'.join(map(str, delays))}.npy"
    if cache.exists():
        return np.load(cache)
    risk = np.zeros(len(rows))
    for t in STEPS:
        known = np.zeros(len(g["y"]), dtype=bool)
        for k, d in enumerate(delays):
            known |= (g["owner"] == k) & (g["y"] >= 0) & (g["step"] <= t - d)
        model = xgb.XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.1, subsample=0.8, colsample_bytree=0.3,
                                  tree_method="hist", n_jobs=1, random_state=seed)
        model.fit(g["x"][known], g["y"][known], sample_weight=age_weight(g["step"][known], t))
        now = g["step"][rows] == t
        risk[now] = model.predict_proba(g["x"][rows[now]])[:, 1]
    np.save(cache, risk)
    return risk


def top_share(risk, step, share=REVIEW_SHARE):
    """Marks the riskiest payments of every time step, 5% if nothing else is asked."""
    flag = np.zeros(len(risk), dtype=bool)
    for t in STEPS:
        now = np.where(step == t)[0]
        flag[now[np.argsort(-risk[now], kind="stable")[:max(1, round(len(now) * share))]]] = True
    return flag


def measure(y, risk, step):
    late, held, listed = step >= SHIFT_STEP, risk >= 0.5, top_share(risk, step)
    return {
        "pr_auc": average_precision_score(y, risk), "pr_auc_before": average_precision_score(y[~late], risk[~late]),
        "pr_auc_after": average_precision_score(y[late], risk[late]), "roc_auc": roc_auc_score(y, risk),
        "f1": f1_score(y, held), "precision": precision_score(y, held, zero_division=0), "recall": recall_score(y, held),
        "frauds": int(y.sum()), "frauds_after": int(y[late].sum()),
        "caught": int((y[listed] == 1).sum()), "caught_after": int((y[listed & late] == 1).sum()),
    }


def by_step(y, risk, step):
    listed = top_share(risk, step)
    return [{"step": t, "frauds": int(y[step == t].sum()), "caught": int(y[(step == t) & listed].sum()),
             "reviewed": int((listed & (step == t)).sum())} for t in STEPS]


PAIRS = {          # what we compare, always on the same split and the same transactions
    "alone": ("finshield", "alone"), "temporal": ("temporal", "equal"),
    "per_transaction": ("temporal_tx", "temporal"), "fraud_aware": ("finshield", "temporal_tx"), "practice": ("finshield", "no_practice"),
    "published": ("finshield", "fed_et"), "audit": ("liar_audited", "liar"),
    **{name: (name, "finshield") for name in CONDITIONS},
}
WORKLOADS = [0.01, 0.02, 0.03, 0.05, 0.07, 0.10, 0.15, 0.20]      # share of payments that analysts can check


def paired(found, pairs=None):
    """The gain of every part in each data split, with a 95% interval for the average gain (paired t, 5 splits)."""
    out = {}
    for name, (a, b) in (pairs or PAIRS).items():
        if a in found and b in found:
            gain = np.array([x["pr_auc"] - y["pr_auc"] for x, y in zip(found[a], found[b])])
            half = t_table.ppf(0.975, len(gain) - 1) * gain.std(ddof=1) / len(gain) ** 0.5
            out[name] = {"gains": gain.round(4).tolist(), "mean": round(float(gain.mean()), 4),
                         "low": round(float(gain.mean() - half), 4), "high": round(float(gain.mean() + half), 4)}
    return out


def fraud_watch(y, own, step, bank, delays):
    """Fraud change warning. When a bank confirms the frauds of a step, it looks back: how many of them had its own
    teacher given at least 50% risk? If that is fewer than half (of at least 5 frauds), fraud has probably changed."""
    out = []
    for now in STEPS:
        row = []
        for k, d in enumerate(delays):
            then = (step == now - d) & (bank == k) & (y == 1)
            frauds, seen = int(then.sum()), int((own[then] >= 0.5).sum())
            row.append({"of_step": now - d, "frauds": frauds, "seen": seen, "warning": frauds >= 5 and seen < frauds / 2})
        out.append({"step": now, "banks": row})
    return out


def data_shift(g):
    """The usual drift score (PSI) of the inputs: each step against the five steps before it, median of all features."""
    out = []
    for now in STEPS:
        old, new = g["x"][(g["step"] < now) & (g["step"] >= now - 5)], g["x"][g["step"] == now]
        scores = []
        for j in range(old.shape[1]):
            edge = np.unique(np.quantile(old[:, j], np.linspace(0, 1, 11)))
            edge[0], edge[-1] = -np.inf, np.inf
            a, b = (np.histogram(v[:, j], edge)[0] / len(v) + 1e-4 for v in (old, new))
            scores.append(((b - a) * np.log(b / a)).sum())
        out.append({"step": now, "psi": round(float(np.median(scores)), 3)})
    return out


def own_trust(run, step, bank):
    """How much each transaction's own bank was trusted in that step."""
    table = {h["step"]: h["trust"] for h in json.loads(str(run["history"]))}
    return np.array([table[t][k] for t, k in zip(step, bank)])


def summary(rows):
    out = {}
    for key in rows[0]:
        values = [r[key] for r in rows]
        out[key] = round(float(np.mean(values)), 4)
        out[key + "_sd"] = round(float(np.std(values, ddof=1)), 4)
    return out


def main():
    scores, steps, trust_history, gains, watch, alarms, workload, caught = {}, {}, {}, {}, {}, {}, {}, {}
    for setup in SETUPS:
        delays = [int(d) for d in setup.split("-")]
        found = {}
        for seed in SEEDS:
            g = load(seed)
            runs = {m: np.load(out_file(seed, delays, m)) for m in ("equal", "temporal", "temporal_tx", "finshield", "no_practice", "graph", "fed_et", *CONDITIONS)
                    if out_file(seed, delays, m).exists()}
            full = runs["finshield"]
            rows = np.load(WORK / f"teachers_{seed}_0.npz")["nodes"][full["rows"]]
            y, step = g["y"][rows], g["step"][rows]
            assert (g["owner"][rows] != SHARED).all() and (y >= 0).all()
            bank = g["owner"][rows]
            # every method is scored the way a bank would use it: its own teacher + the student, mixed by trust
            answers = {m: trust.live_score(r["alone"], r["risk"], own_trust(r, step, bank)) for m, r in runs.items()}
            answers |= {"student_only": full["risk"],
                        "never_retrained": runs["equal"]["never_retrained"], "alone": full["alone"],
                        "teachers": full["teachers"], "teachers_equal": runs["equal"]["teachers"],
                        "pooled": pooled_reference(g, rows, delays, seed)}
            look = fraud_watch(y, full["alone"], step, bank, delays)
            flat = [b for row in look for b in row["banks"] if b["warning"]]
            before, after = (sum((b["of_step"] >= SHIFT_STEP) == late for b in flat) for late in (False, True))
            alarms.setdefault(setup, []).append({"before": before, "after": after,
                "first": min((row["step"] for row in look if any(b["warning"] and b["of_step"] >= SHIFT_STEP for b in row["banks"])), default=None)})
            if seed == 0:
                watch[setup] = look
            for name in ("never_retrained", "alone", "equal", "finshield"):
                workload.setdefault(setup, {}).setdefault(name, []).append(
                    [int(y[top_share(answers[name], step, w) & (step >= SHIFT_STEP)].sum()) for w in WORKLOADS])
            for name in ("liar_audited", "small_audited"):
                if name in runs:
                    caught.setdefault(name, []).append(json.loads(str(runs[name]["history"]))[-1]["caught"])
            for name, risk in answers.items():
                m = measure(y, risk, step)
                for k in range(len(BANKS)):
                    m[f"pr_auc_bank_{k}"] = average_precision_score(y[bank == k], risk[bank == k])
                found.setdefault(name, []).append(m)
            if seed == 0:
                steps[setup] = {m: by_step(y, answers[m], step) for m in ("never_retrained", "alone", "equal", "finshield")}
                trust_history[setup] = json.loads(str(full["history"]))
        scores[setup] = {name: summary(r) for name, r in found.items()}
        gains[setup] = paired(found)
        scores[setup]["finshield"]["wins_vs_equal"] = sum(a["pr_auc"] > b["pr_auc"] for a, b in zip(found["finshield"], found["equal"]))
        scores[setup]["finshield"]["wins_vs_alone"] = sum(a["pr_auc"] > b["pr_auc"] for a, b in zip(found["finshield"], found["alone"]))
        print("\n", setup, SETUPS[setup])
        for name, s in scores[setup].items():
            print(f"  {name:16s} PR-AUC {s['pr_auc']:.3f} ±{s['pr_auc_sd']:.3f}  before {s['pr_auc_before']:.3f}  after {s['pr_auc_after']:.3f} ±{s['pr_auc_after_sd']:.3f}"
                  f"  ROC {s['roc_auc']:.3f} F1 {s['f1']:.3f}  caught in top 5%: {s['caught']:.0f}/{s['frauds']:.0f}, after shift {s['caught_after']:.0f}/{s['frauds_after']:.0f}")
        print("  FinShield wins against equal / alone in", scores[setup]["finshield"]["wins_vs_equal"], "/",
              scores[setup]["finshield"]["wins_vs_alone"], "of 5 splits")
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "results.json").write_text(json.dumps({
        "banks": BANKS, "setups": SETUPS, "main_setup": MAIN, "splits": len(SEEDS), "shift_step": SHIFT_STEP,
        "review_share": REVIEW_SHARE, "scores": scores, "steps": steps, "trust": trust_history,
        "gains": gains, "watch": watch, "alarms": alarms, "data_shift": data_shift(load(0)), "caught_in": caught,
        "workload": {"shares": WORKLOADS, "found": {s: {n: np.mean(v, 0).round(1).tolist() for n, v in w.items()} for s, w in workload.items()}}}, indent=1))


if __name__ == "__main__":
    main()
