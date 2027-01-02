"""Scores one transaction the way a bank would: with the shared student and the bank's own teacher.
No other bank is asked, so the transaction never leaves the bank."""
import json
import os
import csv
import threading
import time
from pathlib import Path

import numpy as np
import xgboost as xgb

RESULTS = Path(__file__).resolve().parent.parent / "results"
ARTIFACTS = Path(os.environ.get("FINSHIELD_ARTIFACTS", RESULTS))
BANKS = ["Aurora Bank", "Borealis Credit", "Cobalt Trust"]
FEATURES = [f"local_{i}" for i in range(1, 94)] + [f"agg_{i}" for i in range(1, 73)]
# Hold a payment at 50% risk, or when it is among the riskiest 5% of its step. The second rule matters when fraud
# has just changed: all risks are low then, but the order is still useful. Extra checks work the same way.
HOLD, CHECK = (0.50, 0.05), (0.20, 0.10)


LOCAL_NAMES = [
    "Transaction amount (log scale)", "Amount compared with customer's usual amount",
    "Hour of day", "Hour-of-day cycle (sine)", "Hour-of-day cycle (cosine)",
    "Day of week", "Weekend", "Payment channel", "Merchant category",
    "Card present", "Cross-border", "Account age (log scale)",
    "Account balance (log scale)", "Credit limit (log scale)", "Usual transaction amount (log scale)",
    "Transactions in the last hour", "Transactions in the last 24 hours",
    "Failed attempts in the last 24 hours", "Declines in the last 7 days",
    "Merchant risk score", "Device trust score", "Synthetic distance estimate (log scale)",
    "3-D Secure used", "Payment tokenized", "Credit utilization",
    "Synthetic transaction-behavior anomaly signal A", "Synthetic transaction-behavior anomaly signal B",
    "Account activity pattern", "Remote purchase pattern",
    "Synthetic customer segment code", "Synthetic account code", "Synthetic merchant code", "Synthetic device code",
]
AGGREGATE_NAMES = [
    "Recent transaction count (1 hour)", "Recent transaction count (24 hours)",
    "Synthetic recent activity count (short window)", "Recent failed attempts", "Recent declines",
    "Synthetic activity count (medium window)", "Synthetic activity count (longer window)",
    "Synthetic activity count (daily window)", "Synthetic account amount summary A",
    "Synthetic account amount summary B", "Synthetic account amount summary C",
    "Merchant risk score summary", "Device trust score summary", "Distance from usual location (km)",
    "Credit utilization summary", "Amount compared with usual summary", "Synthetic transaction-behavior anomaly signal A summary",
    "Synthetic transaction-behavior anomaly signal B summary",
    "Account activity summary", "Remote purchase summary", "Synthetic customer segment code summary",
    "Merchant category code summary", "Payment channel code summary", "Cross-border indicator summary",
]


def feature_name(i):
    """Translate the generated feature index into the signal represented by that column."""
    if ARTIFACTS == RESULTS:
        # The Elliptic-based bundle uses a different feature definition.
        return f"Own detail {i + 1}" if i < 93 else f"Linked transactions, summary {i - 92}"
    if i < len(LOCAL_NAMES):
        return LOCAL_NAMES[i]
    if i < 93:
        # These columns are explicitly generated noisy combinations, not independent business fields.
        j = i
        a, b = j % len(LOCAL_NAMES), (j * 7 + 3) % len(LOCAL_NAMES)
        return f"Synthetic local_{i + 1}: {LOCAL_NAMES[a]} + {LOCAL_NAMES[b]}"
    aggregate_index = i - 93
    if aggregate_index < len(AGGREGATE_NAMES):
        return AGGREGATE_NAMES[aggregate_index]
    # As above, aggregate columns after the named core are generated combinations.
    j = len(AGGREGATE_NAMES) + aggregate_index - len(AGGREGATE_NAMES)
    a, b = j % len(AGGREGATE_NAMES), (j * 5 + 1) % len(AGGREGATE_NAMES)
    return f"Synthetic agg_{i - 92}: {AGGREGATE_NAMES[a]} + {AGGREGATE_NAMES[b]}"


def flagged_reasons(x, parts, suspicious):
    """Map positive model contributions to only the concrete signals in the generated CSV."""
    if not suspicious:
        return []
    candidates = {}

    def add(label, contribution):
        if contribution > 0:
            candidates[label] = candidates.get(label, 0.0) + float(contribution)

    # local_1/2: amount and amount relative to the synthetic customer's usual amount
    add("Unusual Transaction Amount", parts[0])
    add("Unusual Spending Pattern", parts[1])
    # Explicit event flags and activity counts. Aggregate duplicates are merged by label.
    if x[10] >= 0.5:
        add("Cross-Border Transaction", parts[10])
    if x[17] >= 1:
        add("Multiple Failed Attempts", parts[17])
    if x[15] >= 3 or x[16] >= 10:
        add("Unusual Transaction Frequency", parts[15] + parts[16])
    if x[22] < 0.5:
        add("Authentication Not Used", parts[22])
    if x[19] >= 0.7:
        add("High Merchant Risk", parts[19])
    if x[20] <= 0.3:
        add("Low Device Trust", parts[20])
    if x[24] >= 0.8:
        add("High Credit Utilization", parts[24])
    # Named aggregate columns that repeat those same concrete behaviors.
    for i, idx in (("Multiple Failed Attempts", 96), ("Recent Payment Declines", 97),
                   ("High Merchant Risk", 104), ("Low Device Trust", 105),
                   ("Unusual Spending Pattern", 108)):
        add(i, parts[idx])

    top = sorted(candidates.items(), key=lambda item: -item[1])[:3]
    return [label for label, _ in top] or ["Unusual Transaction Pattern"]


class Scorer:
    def __init__(self):
        with np.load(ARTIFACTS / "demo_transactions.npz") as f:
            self.x, self.y, self.step, self.tx_id, self.owner, self.links = (f[k] for k in ("x", "y", "step", "tx_id", "owner", "links"))
            # The own teacher's answers were computed in advance (ml/export.py), so this service does not need PyTorch.
            self.own_answer, self.own_trust = f["own_answer"], f["own_trust"]
        self.semantic = {}
        master = RESULTS.parent / "datasets" / "synthetic" / "finshield_synthetic_transactions.csv"
        if master.exists():
            demo_ids = set(map(int, self.tx_id))
            with master.open(newline="", encoding="utf-8") as handle:
                for row in csv.DictReader(handle):
                    tx = int(row["transaction_id"])
                    if tx in demo_ids:
                        self.semantic[tx] = row
        self.row = {int(t): i for i, t in enumerate(self.tx_id)}
        self.payment_ids = {tx_id: f"PAY-{rank:06d}" for rank, tx_id in enumerate(sorted(self.row), 1)}
        self.near = [[] for _ in self.tx_id]
        for a, b in self.links.T:
            self.near[a].append(int(b))
            self.near[b].append(int(a))
        self.models, self.limits = {}, {}
        self.student_risk = np.zeros(len(self.y), dtype=np.float32)
        self.risk = np.zeros(len(self.y), dtype=np.float32)
        self.lock = threading.Lock()
        for t in range(35, 50):
            model = xgb.Booster(params={"nthread": 1})
            model.load_model(ARTIFACTS / "students" / f"step_{t}.ubj")
            self.models[t] = model
            now = self.step == t
            self.student_risk[now] = model.predict(xgb.DMatrix(self.x[now]))
            self.risk[now] = self.mix(self.student_risk[now], now)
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

    def payment_id(self, tx_id):
        tx_id = int(tx_id)
        return self.payment_ids.get(tx_id, f"PAY-{tx_id:06d}")

    def score(self, tx_id=None, features=None, step=None):
        if tx_id is not None:
            i = self.row[tx_id]
            x, step = self.x[i], int(self.step[i])
        else:
            i, x = None, np.array([features[f] for f in FEATURES], dtype=np.float32).clip(-10, 10)
        start = time.perf_counter()
        if i is not None:
            student, risk = float(self.student_risk[i]), float(self.risk[i])
        else:
            with self.lock:
                student = float(self.models[step].predict(xgb.DMatrix(x[None]))[0])
            risk = student
        ms = (time.perf_counter() - start) * 1000
        with self.lock:
            parts = self.models[step].predict(xgb.DMatrix(x[None]), pred_contribs=True)[0][:-1]
        suspicious = self.decision(risk, step) != "approve"
        positive = [j for j in np.argsort(-parts) if parts[j] > 0]
        negative = [j for j in np.argsort(parts) if parts[j] < 0]
        top = (positive[:3] + negative[:2]) if suspicious else (negative[:3] + positive[:2])
        top = top[:5]
        reasons = [] if not suspicious else [
            {"feature": FEATURES[j], "name": feature_name(j), "value": round(float(x[j]), 2),
             "effect": round(float(parts[j]), 3), "explanation": "Raises fraud risk" if parts[j] > 0 else "Lowers fraud risk"}
            for j in top if parts[j] > 0
        ]
        why_flagged = flagged_reasons(x, parts, suspicious)
        own = None if i is None or np.isnan(self.own_answer[i]) else round(float(self.own_answer[i]), 4)
        out = {"risk": round(risk, 4), "student": round(student, 4), "own_teacher": own,
               "own_share": 0 if own is None else round(float(self.own_trust[i]), 4), "decision": self.decision(risk, step), "step": step, "limits": self.limits[step],
               "reasons": reasons, "why_flagged": why_flagged,
               "model": f"student of step {step}", "answer_ms": round(ms, 2), "linked": []}
        if i is not None:
            out["payment_id"] = self.payment_id(tx_id)
            semantic = self.semantic.get(int(tx_id), {})
            distance = semantic.get("distance_from_usual_km")
            out["overview"] = {
                "amount": float(semantic["amount"]) if semantic else None,
                "channel": semantic.get("channel"),
                "location": f"Synthetic estimate: {float(distance):.1f} km from usual" if distance else "Location not recorded",
                "timestamp_utc": semantic.get("timestamp_utc"),
            }
            out |= {"transaction_id": tx_id, "bank": BANKS[self.owner[i]], "links_total": len(self.near[i]), "linked": [
                {"transaction_id": int(self.tx_id[j]), "payment_id": self.payment_id(self.tx_id[j]), "risk": round(float(self.risk[j]), 4),
                 "decision": self.decision(self.risk[j], step)}
                for j in sorted(self.near[i], key=lambda j: -self.risk[j])[:8]]}
        return out

    def samples(self):
        """A short menu for the demo bank: for every bank a few held, checked and approved transactions."""
        rng, menu = np.random.default_rng(3), []
        for k in range(len(BANKS)):
            for want, n in (("hold", 3), ("check", 2), ("approve", 3)):
                pool = [i for i in np.where((self.owner == k) & (self.y >= 0) & (self.step <= 42))[0]
                        if self.decision(self.risk[i], int(self.step[i])) == want]
                for i in rng.choice(pool, min(n, len(pool)), replace=False):
                    tx_id = int(self.tx_id[i])
                    semantic = self.semantic.get(tx_id, {})
                    menu.append({"transaction_id": tx_id, "payment_id": self.payment_id(tx_id), "bank": BANKS[k], "step": int(self.step[i]),
                                 "amount": float(semantic["amount"]) if semantic else None,
                                 "channel": semantic.get("channel", "Not available")})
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
            {"transaction_id": int(self.tx_id[i]), "payment_id": self.payment_id(self.tx_id[i]), "risk": round(float(self.risk[i]), 4), "links": len(self.near[i]),
             "decision": self.decision(self.risk[i], step)} for i in rows]}

    def check(self, names, x, step=49):
        """Scores a whole file with the newest student. New payments have no answer from a bank's own teacher here."""
        with self.lock:
            risk = self.models[step].predict(xgb.DMatrix(x))
        return [{"transaction_id": names[i], "risk": round(float(risk[i]), 4), "decision": self.decision(risk[i], step)}
                for i in np.argsort(-risk, kind="stable")]

    def sample_csv(self, amount=60, step=49, bank=None):
        """A small file for trying the file check: 10 payments from the riskiest 5% and 50 ordinary ones, mixed."""
        mask = (self.step == step) & (self.y >= 0)
        if bank is not None:
            mask &= self.owner == bank
        rng, pool = np.random.default_rng(1), np.where(mask)[0]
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
