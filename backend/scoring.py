"""Scores one transaction the way a bank would: with the shared student and the bank's own teacher.
No other bank is asked, so the transaction never leaves the bank."""
import json
import threading
import time
from pathlib import Path

import numpy as np
import xgboost as xgb

RESULTS = Path(__file__).resolve().parent.parent / "results"
BANKS = ["Aurora Bank", "Borealis Credit", "Cobalt Trust"]
FEATURES = [f"local_{i}" for i in range(1, 94)] + [f"agg_{i}" for i in range(1, 73)]
# Hold a payment at 50% risk, or when it is among the riskiest 5% of its step. The second rule matters when fraud
# has just changed: all risks are low then, but the order is still useful. Extra checks work the same way.
HOLD, CHECK = (0.50, 0.05), (0.20, 0.10)


def feature_name(i):
    return f"Own detail {i + 1}" if i < 93 else f"Linked transactions, summary {i - 92}"


class Scorer:
    def __init__(self):
        with np.load(RESULTS / "demo_transactions.npz") as f:
            self.x, self.y, self.step, self.tx_id, self.owner, self.links = (f[k] for k in ("x", "y", "step", "tx_id", "owner", "links"))
            # The own teacher's answers were computed in advance (ml/export.py), so this service does not need PyTorch.
            self.own_answer, self.own_trust = f["own_answer"], f["own_trust"]
        self.row = {int(t): i for i, t in enumerate(self.tx_id)}
        self.near = [[] for _ in self.tx_id]
        for a, b in self.links.T:
            self.near[a].append(int(b))
            self.near[b].append(int(a))
        self.models, self.limits, self.risk = {}, {}, np.zeros(len(self.y), dtype=np.float32)
        self.lock = threading.Lock()
        for t in range(35, 50):
            model = xgb.Booster(params={"nthread": 1})
            model.load_model(RESULTS / "students" / f"step_{t}.ubj")
            self.models[t] = model
            now = self.step == t
            self.risk[now] = self.mix(model.predict(xgb.DMatrix(self.x[now])), now)
            # limits use risk scores only, never the true labels
            scores = self.risk[now & (self.y >= 0)]
            self.limits[t] = {name: min(risk, float(np.quantile(scores, 1 - share)))
                              for name, (risk, share) in (("hold", HOLD), ("check", CHECK))}

    def mix(self, student, rows):
        """trust x own teacher + (1 - trust) x student; the student alone where the own teacher gave no answer."""
        own, share = self.own_answer[rows], self.own_trust[rows]
        return np.where(np.isnan(own), student, share * own + (1 - share) * student)

    def decision(self, risk, step):
        limit = self.limits[step]
        return "hold" if risk >= limit["hold"] else "check" if risk >= limit["check"] else "approve"

    def score(self, tx_id=None, features=None, step=None):
        if tx_id is not None:
            i = self.row[tx_id]
            x, step = self.x[i], int(self.step[i])
        else:
            i, x = None, np.array([features[f] for f in FEATURES], dtype=np.float32).clip(-10, 10)
        start = time.perf_counter()
        with self.lock:
            student = float(self.models[step].predict(xgb.DMatrix(x[None]))[0])
        risk = student if i is None else float(self.mix(student, i))
        ms = (time.perf_counter() - start) * 1000
        with self.lock:
            parts = self.models[step].predict(xgb.DMatrix(x[None]), pred_contribs=True)[0][:-1]
        top = [j for j in np.argsort(-np.abs(parts))[:5] if parts[j] != 0]
        reasons = [{"feature": FEATURES[j], "name": feature_name(j), "value": round(float(x[j]), 2),
                    "effect": round(float(parts[j]), 3)} for j in top]
        own = None if i is None or np.isnan(self.own_answer[i]) else round(float(self.own_answer[i]), 4)
        out = {"risk": round(risk, 4), "student": round(student, 4), "own_teacher": own,
               "own_share": 0 if own is None else round(float(self.own_trust[i]), 4), "decision": self.decision(risk, step), "step": step, "limits": self.limits[step],
               "reasons": reasons, "model": f"student of step {step}", "answer_ms": round(ms, 2), "linked": []}
        if i is not None:
            out |= {"transaction_id": tx_id, "bank": BANKS[self.owner[i]], "links_total": len(self.near[i]), "linked": [
                {"transaction_id": int(self.tx_id[j]), "risk": round(float(self.risk[j]), 4),
                 "decision": self.decision(self.risk[j], step)}
                for j in sorted(self.near[i], key=lambda j: -self.risk[j])[:8]]}
        return out

    def samples(self):
        """A short menu for the demo bank: for every bank a few held, checked and approved transactions."""
        rng, menu = np.random.default_rng(3), []
        for k in range(len(BANKS)):
            for want, n in (("hold", 3), ("check", 2), ("approve", 3)):
                pool = [i for i in np.where((self.owner == k) & (self.y >= 0) & (self.step <= 42))[0]
                        if self.decision(self.risk[i], int(self.step[i])) == want and 2 <= len(self.near[i]) <= 12]
                for i in rng.choice(pool, min(n, len(pool)), replace=False):
                    menu.append({"transaction_id": int(self.tx_id[i]), "bank": BANKS[k], "step": int(self.step[i])})
        return menu

    def payments(self, bank, step):
        """A bank's payments of one step, riskiest first, and what every level of strictness would have meant."""
        rows = np.where((self.owner == bank) & (self.step == step) & (self.y >= 0))[0]
        rows = rows[np.argsort(-self.risk[rows], kind="stable")]
        fraud = np.cumsum(self.y[rows] == 1)
        levels = []
        for share in range(1, 31):
            n = max(1, round(len(rows) * share / 100)) if len(rows) else 0
            caught = int(fraud[n - 1]) if n else 0
            levels.append({"share": share, "reviewed": n, "caught": caught, "false_alarms": n - caught})
        return {"bank": BANKS[bank], "step": step, "limits": self.limits[step], "frauds": int(fraud[-1]) if len(rows) else 0, "levels": levels, "payments": [
            {"transaction_id": int(self.tx_id[i]), "risk": round(float(self.risk[i]), 4), "links": len(self.near[i]),
             "decision": self.decision(self.risk[i], step)} for i in rows]}

    def check(self, names, x, step=49):
        """Scores a whole file with the newest student. New payments have no answer from a bank's own teacher here."""
        with self.lock:
            risk = self.models[step].predict(xgb.DMatrix(x))
        return [{"transaction_id": names[i], "risk": round(float(risk[i]), 4), "decision": self.decision(risk[i], step)}
                for i in np.argsort(-risk, kind="stable")]

    def sample_csv(self, amount=60, step=49):
        """A small file for trying the file check: 10 payments from the riskiest 5% and 50 ordinary ones, mixed."""
        rng, pool = np.random.default_rng(1), np.where((self.step == step) & (self.y >= 0))[0]
        pool = pool[np.argsort(-self.risk[pool], kind="stable")]
        top = len(pool) // 20
        rows = rng.permutation(np.r_[rng.choice(pool[:top], 10, replace=False), rng.choice(pool[top:], amount - 10, replace=False)])
        lines = [",".join(["transaction_id", *FEATURES])]
        lines += [",".join([str(self.tx_id[i]), *(f"{v:.5g}" for v in self.x[i])]) for i in rows]
        return "\n".join(lines) + "\n"

    def truth(self, tx_id):
        i = self.row.get(tx_id)
        return None if i is None else {1: "fraud", 0: "normal"}.get(int(self.y[i]), "unknown")


def read_json(name):
    return json.loads((RESULTS / name).read_text())
