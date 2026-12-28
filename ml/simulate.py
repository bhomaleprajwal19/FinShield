"""Step 5. Replay time steps 35 to 49 exactly as they would happen, and write down every answer.

At each step:
  1. every bank uses the teachers trained on the labels it has confirmed so far (see teachers.py)
  2. the teachers answer the shared transactions, which carry no labels
  3. the server blends the answers (trust.py) and trains a new student (trees.py)
  4. the student scores the banks' transactions of this step; only now do we compare with the true labels
"""
import argparse
import json
import time

import numpy as np
import torch
import xgboost as xgb

import trust
from config import BANKS, FIRST_LIVE_STEP, LAST_STEP, SHARED, WORK
from models import neighbour_mean
from student import GraphStudent
from teachers import HORIZONS, load, tree_file
from trees import train_tree_student

PRACTICE = 40000
# method: (trust banks by recent experience, weight per transaction, fraud-aware lessons, practice, student)
METHODS = {
    "equal":       (False, False, False, True, "tree"),
    "temporal":    (True, False, False, True, "tree"),
    "temporal_tx": (True, True, False, True, "tree"),
    "finshield":   (True, True, True, True, "tree"),
    "no_practice": (True, True, True, False, "tree"),
    "graph":       (True, True, True, True, "graph"),
    "fed_et":      (False, "fed_et", False, True, "tree"),       # published method, see trust.fed_et_weights
}
# the complete FinShield under difficult conditions, or with one setting changed
CONDITIONS = {
    "liar":           {"lie": 200},               # Cobalt claims this many frauds in each of the newest three steps
    "liar_audited":   {"lie": 200, "audit": True},
    "small_liar":     {"lie": 10},
    "small_audited":  {"lie": 10, "audit": True},
    "counts_eps_1":   {"epsilon": 1.0},           # fraud counts with noise (differential privacy)
    "counts_eps_01":  {"epsilon": 0.1},
    "answers_tenths": {"rounding": 10},           # banks send 0%, 10%, 20% ... only
    "answers_yes_no": {"rounding": 1},            # banks send only "fraud" or "normal"
    "half_life_1":    {"half_life": 1},
    "half_life_4":    {"half_life": 4},
    "half_life_8":    {"half_life": 8},
}
METHODS |= {name: METHODS["finshield"] for name in CONDITIONS}
LIAR = 2


class Replay:
    def __init__(self, seed):
        self.seed, self.g = seed, load(seed)
        files = [np.load(WORK / f"teachers_{seed}_{k}.npz") for k in range(len(BANKS))]
        self.nodes = files[0]["nodes"]
        self.tree = np.stack([f["tree"].astype(np.float32) for f in files])      # bank, horizon, transaction
        self.graph = np.stack([f["graph"].astype(np.float32) for f in files])
        g, n = self.g, self.nodes
        self.y, self.step, self.owner = g["y"][n], g["step"][n], g["owner"][n]
        self.near = neighbour_mean(torch.from_numpy(g["x"]), torch.from_numpy(g["links"])).numpy()
        self.frauds = np.array([[((g["owner"] == k) & (g["y"] == 1) & (g["step"] == s)).sum() for s in range(LAST_STEP + 1)]
                                for k in range(len(BANKS))])
        self._trees = {}

    def tree_teacher(self, k, h):
        if (k, h) not in self._trees:
            model = xgb.XGBClassifier(n_jobs=1)
            model.load_model(tree_file(self.seed, k, h))
            self._trees[k, h] = model
        return self._trees[k, h]

    def bank_answers(self, known, rows):
        return np.stack([trust.bank_answer(self.tree[k, h - HORIZONS[0]][rows], self.graph[k, h - HORIZONS[0]][rows])
                         for k, h in enumerate(known)])

    def trust_at(self, t, delays, temporal=True, condition=None):
        if not temporal:
            return np.full(len(BANKS), 1 / len(BANKS))
        confirmed = self.frauds.copy()
        for k, d in enumerate(delays):
            confirmed[k, t - d + 1:] = 0          # not confirmed yet, so the bank cannot report them
        c = condition or {}
        if "epsilon" in c:            # every count gets its noise once, so repeating the report reveals nothing new
            noise = np.random.default_rng(self.seed + 100).laplace(0, 1 / c["epsilon"], confirmed.shape)
            for k, d in enumerate(delays):
                confirmed[k, 1:t - d + 1] = np.maximum(0, np.round(confirmed[k, 1:t - d + 1] + noise[k, 1:t - d + 1]))
        if "lie" in c:
            real = confirmed[LIAR].copy()
            confirmed[LIAR, t - 3:t] = np.maximum(confirmed[LIAR, t - 3:t], c["lie"])
            if c.get("audit") and self.caught_in is None:
                if self.auditor.random() < trust.catch_chance(confirmed[LIAR], real, t):
                    self.caught_in = t
            if self.caught_in is not None:
                confirmed[LIAR] = 0          # a caught bank loses all trust from this round on
        return trust.bank_trust(confirmed, t, c.get("half_life", trust.EXPERIENCE_HALF_LIFE))

    def run(self, delays, method, keep_models=None):
        temporal, per_tx, fraud_aware, practice, kind = METHODS[method]
        g, rng = self.g, np.random.default_rng(self.seed)
        test_rows = np.where((self.owner != SHARED) & (self.y >= 0) & (self.step >= FIRST_LIVE_STEP))[0]
        risk = np.zeros(len(self.nodes), dtype=np.float32)
        teachers_blend, first = np.zeros_like(risk), np.zeros_like(risk)
        condition = CONDITIONS.get(method, {})
        self.caught_in, self.auditor = None, np.random.default_rng(self.seed + 200)
        history, net = [], GraphStudent(g["x"].shape[1], self.seed) if kind == "graph" else None

        def merge(p, bank_trust):
            if "rounding" in condition:
                p = np.round(p * condition["rounding"]) / condition["rounding"]
            if per_tx == "fed_et":
                return trust.blend(p, trust.fed_et_weights(p))
            w = trust.transaction_weights(p, bank_trust) if per_tx else np.repeat(bank_trust[:, None], p.shape[1], 1)
            return trust.blend(p, w)

        for t in range(FIRST_LIVE_STEP, LAST_STEP + 1):
            known = [t - d for d in delays]
            bank_trust = self.trust_at(t, delays, temporal, condition)
            rows = np.where((self.owner == SHARED) & (self.step <= t))[0]
            p = self.bank_answers(known, rows)
            answer = merge(p, bank_trust)
            importance = trust.lesson_importance(p, answer, self.step[rows], t)
            weight = importance if fraud_aware else np.ones(len(rows))
            x, near = g["x"][self.nodes[rows]], self.near[self.nodes[rows]]
            if practice:
                pick = importance if fraud_aware else np.ones(len(rows))
                extra = trust.practice_questions(x, pick, PRACTICE, rng)
                # made-up transactions have no links, so only the XGBoost teachers can answer them
                p2 = np.stack([self.tree_teacher(k, h).predict_proba(extra)[:, 1] for k, h in enumerate(known)])
                x, answer = np.vstack([x, extra]), np.r_[answer, merge(p2, bank_trust)]
                near, weight = np.vstack([near, np.zeros_like(extra)]), np.r_[weight, np.ones(PRACTICE)]
            now = test_rows[self.step[test_rows] == t]
            now_x, now_near = g["x"][self.nodes[now]], self.near[self.nodes[now]]
            if kind == "graph":
                risk[now] = net.fit(x, near, answer, weight).predict(now_x, now_near)
            else:
                model = train_tree_student(x, answer, weight, self.seed)
                risk[now] = model.predict(now_x)
                if t == FIRST_LIVE_STEP:
                    first[test_rows] = model.predict(g["x"][self.nodes[test_rows]])   # what if we never retrained?
                if keep_models:
                    model.save_model(keep_models / f"step_{t}.ubj")
            teachers_blend[now] = merge(self.bank_answers(known, now), bank_trust)
            history.append({"step": t, "trust": bank_trust.round(4).tolist(), "confirmed_to": known, "caught": self.caught_in})
        alone = np.zeros_like(risk)
        for r in test_rows:
            k = self.owner[r]
            alone[r] = trust.bank_answer(self.tree[k, self.step[r] - delays[k] - HORIZONS[0], r],
                                         self.graph[k, self.step[r] - delays[k] - HORIZONS[0], r])
        return {"rows": test_rows, "risk": risk[test_rows], "teachers": teachers_blend[test_rows],
                "never_retrained": first[test_rows], "alone": alone[test_rows], "history": json.dumps(history)}


def out_file(seed, delays, method):
    return WORK / f"run_{seed}_{'-'.join(map(str, delays))}_{method}.npz"


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--seed", type=int, default=0)
    args.add_argument("--delays", default="1,4,8", help="label delay of Aurora, Borealis, Cobalt in time steps")
    args.add_argument("--methods", default="equal,finshield")
    a = args.parse_args()
    torch.set_num_threads(1)
    replay, delays = Replay(a.seed), [int(d) for d in a.delays.split(",")]
    for m in a.methods.split(","):
        start = time.time()
        folder = None
        if a.seed == 0 and m == "finshield":        # the website scores live with these students
            folder = WORK / "students" / a.delays.replace(",", "-")
            folder.mkdir(parents=True, exist_ok=True)
        np.savez(out_file(a.seed, delays, m), **replay.run(delays, m, folder))
        print(f"split {a.seed}, delays {a.delays}, {m}: {time.time() - start:.0f} s", flush=True)
