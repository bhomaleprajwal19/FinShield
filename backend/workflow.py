"""The whole workflow, live: three banks upload data and train, the server blends their answers and trains the student.

This is the method of ml/ with one difference: here each bank trains only its XGBoost teacher, which takes seconds.
The second teacher (GraphSAGE + Transformer) needs minutes and is part of the saved results on the Results page.
The formulas are not copied: this file calls the same functions in ml/trust.py and ml/trees.py.

This file is the central server's side. The banks' side is bank.py. Normally both run in one program. When
BANK_URLS names three addresses, each bank runs as its own program (banknode.py) and this file only reaches it
over the network.
"""
import threading
import time

import numpy as np

from bank import (DELAYS, SHARED, SPLIT, Bank, Problem, background, features_of, load, read_csv, riskiest,  # noqa: F401
                  rows_of, trees, trust)
from remote import RemoteBank
from scoring import ARTIFACTS, BANKS

PRACTICE = 40000


def average_precision(y, risk):
    """PR-AUC, without needing scikit-learn in the service."""
    hit = y[np.argsort(-risk, kind="stable")] == 1
    return float((np.cumsum(hit) / np.arange(1, len(hit) + 1))[hit].mean()) if hit.any() else None


def play(frauds, delays, answers, age):
    """All formulas for made-up numbers, with the same functions the real system uses."""
    now = 40
    counts = np.array([[f if s <= now - d else 0 for s in range(now)] for f, d in zip(frauds, delays)])
    shares = trust.bank_trust(counts, now)
    p = np.array(answers)[:, None]
    weights = trust.transaction_weights(p, shares)
    answer = trust.blend(p, weights)
    spread = float(p.std(0)[0])
    # lesson_importance scales the average to 1, so we ask for this payment next to a calm, brand-new normal one
    both = np.hstack([p, np.zeros_like(p)])
    lesson = trust.lesson_importance(both, np.r_[answer, 0.0], np.array([now - age, now]), now)
    return {"trust": shares.tolist(), "confidence": np.abs(2 * p[:, 0] - 1).tolist(), "weights": weights[:, 0].tolist(),
            "blend": float(answer[0]), "equal": float(p.mean()), "spread": spread, "fraud_factor": float(1 + 4 * answer[0]),
            "dispute_factor": 1 + 8 * spread, "recent_factor": 0.5 ** (age / trust.LESSON_HALF_LIFE), "times": float(lesson[0] / lesson[1])}


class Workflow:
    def __init__(self, urls=None):
        """`urls`: the addresses of the three bank programs, or nothing to keep the banks inside this program."""
        self.lock = threading.RLock()
        self.traffic = [] if urls else None
        if urls:
            if len(urls) != len(BANKS):
                raise ValueError("BANK_URLS needs one address per bank, in the order " + ", ".join(BANKS))
            # this program never opens a bank's file
            self.data, self.shared = None, load(SPLIT / "shared.npz")
            self.banks = [RemoteBank(k, url, self.log) for k, url in enumerate(urls)]
        else:
            self.data = load(ARTIFACTS / "bank_files.npz")
            self.shared = rows_of(self.data, SHARED)
            self.banks = [Bank(k, rows_of(self.data, k), self.shared) for k in range(len(BANKS))]
        self.start(44)

    def log(self, sender, receiver, what, size):
        with self.lock:
            self.traffic.append({"from": sender, "to": receiver, "what": what, "kb": round(size / 1024, 1)})

    # ---- a new round ----
    def start(self, step):
        with self.lock:
            self.step = step
            self.inbox = {}                       # what the banks have sent: answers and fraud counts
            self.server = {"status": "waiting", "stage": None, "result": None}
            if self.traffic is not None:
                self.traffic.clear()
        for bank in self.banks:
            bank.reset(step)

    @staticmethod
    def ready(banks):
        online = [b for b in banks if b["status"] != "offline"]
        return len(online) >= 2 and all(b["status"] == "sent" for b in online)

    def state(self):
        banks = [b.state() for b in self.banks]
        with self.lock:
            server = dict(self.server)
            if server["status"] in ("waiting", "ready"):
                server["status"] = "ready" if self.ready(banks) else "waiting"
            return {"step": self.step, "banks": [{"name": n, "delay": d, "confirmed_to": self.step - d, **b}
                                                 for n, d, b in zip(BANKS, DELAYS, banks)],
                    "server": server, "traffic": None if self.traffic is None else self.traffic[-60:]}

    # ---- asking a bank to do something ----
    def idle(self, k=None):
        chosen = self.banks if k is None else [self.banks[k]]
        if self.server["status"] == "working" or any(b.state()["status"] == "training" for b in chosen):
            raise Problem("Training is still running. Please wait a moment.")

    def new_file(self, k):
        with self.lock:
            self.inbox.pop(k, None)
            self.server = {"status": "waiting", "stage": None, "result": None}

    def sample_csv(self, k):
        return self.banks[k].sample_csv()

    def use_sample(self, k, excluded_ids=()):
        self.idle(k)
        self.banks[k].use_sample(excluded_ids)
        self.new_file(k)

    def upload(self, k, name, raw):
        self.idle(k)
        self.banks[k].upload(name, raw)
        self.new_file(k)

    def train(self, k, extra=None):
        self.idle(k)
        self.banks[k].train(extra)

    def model_file(self, k):
        return self.banks[k].model_file()

    def send(self, k):
        sent = self.banks[k].send()
        with self.lock:
            self.inbox[k] = sent
            self.server = {"status": "waiting", "stage": None, "result": None}

    # ---- on the central server ----
    def blend(self):
        states = [b.state()["status"] for b in self.banks]
        with self.lock:
            if self.server["status"] == "working":
                raise Problem("Training is still running. Please wait a moment.")
            present = [k for k, s in enumerate(states) if s == "sent" and k in self.inbox]
            if len(present) < 2 or any(s != "offline" and k not in present for k, s in enumerate(states)):
                raise Problem("The server needs the answers of all three banks first." if "offline" not in states
                              else "The server needs the answers of every bank that is online, and at least two banks.")
            self.server = {"status": "working", "stage": "Working out whom to trust", "result": None, "error": None}
            server, inbox, now = self.server, dict(self.inbox), self.step
        background(self._blend, server, present, inbox, now)

    def _blend(self, server, present, inbox, now):
        begin, d = time.perf_counter(), self.shared
        rows = np.where(d["step"] <= now)[0]
        p, reports = (np.stack([inbox[k][i] for k in present]) for i in (0, 1))
        shares = trust.bank_trust(reports, now)
        weights = trust.transaction_weights(p, shares)
        answer = trust.blend(p, weights)
        importance = trust.lesson_importance(p, answer, d["step"][rows], now)
        result = {"trust": self.explain_trust(reports, shares, now, present),
                  "examples": self.explain_rows(rows, p, weights, answer, importance, now, present),
                  "shared": len(rows), "practice": PRACTICE, "offline": [n for k, n in enumerate(BANKS) if k not in present]}

        def student(bank_trust):
            w = trust.transaction_weights(p, bank_trust)
            a = trust.blend(p, w)
            lesson = trust.lesson_importance(p, a, d["step"][rows], now)
            x = d["x"][rows]
            extra = trust.practice_questions(x, lesson, PRACTICE, np.random.default_rng(0))
            server["stage"] = "The banks' teachers answer the practice questions"
            q = np.stack([self.banks[k].answer(extra) for k in present])
            server["stage"] = "Training the student"
            model = trees.train_tree_student(np.vstack([x, extra]), np.r_[a, trust.blend(q, trust.transaction_weights(q, bank_trust))],
                                             np.r_[lesson, np.ones(PRACTICE)], jobs=4)
            return bytes(model.get_booster().save_raw("ubj"))

        ours = student(shares)
        result["student_kb"] = round(len(ours) / 1024)
        server["stage"] = "Training a second student with equal trust, to compare"
        equal = 1 / len(present)
        plain = student(np.full(len(present), equal))

        # the exam: every bank scores this step's payments itself. Only here do we look at true labels.
        server["stage"] = "The banks try the students on this step's payments"
        marks = [self.banks[k].exam([ours, plain], [float(shares[i]), equal]) for i, k in enumerate(present)]
        y = np.concatenate([m["y"] for m in marks])
        risks = {name: np.concatenate([m[name] for m in marks]) for name in ("alone", "equal", "finshield")}
        result["exam"] = {"payments": len(y), "frauds": int(y.sum()), "reviewed": int(riskiest(risks["alone"]).sum()), "methods": {
            name: {"caught": int(y[riskiest(r)].sum()), "pr_auc": average_precision(y, r)} for name, r in risks.items()}}
        result["seconds"] = round(time.perf_counter() - begin, 1)
        server |= {"status": "done", "stage": None, "result": result}

    @staticmethod
    def explain_trust(reports, shares, now, present):
        """The numbers behind trust.bank_trust, one row per bank. An offline bank has trust 0."""
        steps = list(range(max(1, now - 8), now))
        half = [0.5 ** ((now - s) / trust.EXPERIENCE_HALF_LIFE) for s in steps]
        age = now - np.arange(reports.shape[1])
        points = (reports * 0.5 ** (age / trust.EXPERIENCE_HALF_LIFE)).sum(1)
        banks = [{"offline": True, "frauds": [0] * len(steps), "points": 0.0, "trust": 0.0} for _ in BANKS]
        for i, k in enumerate(present):
            banks[k] = {"offline": False, "frauds": reports[i, steps].tolist(), "points": round(float(points[i]), 1),
                        "trust": round(float(shares[i]), 4)}
        return {"steps": steps, "factors": [round(h, 3) for h in half], "banks": banks}

    def explain_rows(self, rows, p, weights, answer, importance, now, present):
        """A few real shared transactions with every factor of formulas 2 and 3."""
        def per_bank(values):
            out = [None] * len(BANKS)
            for k, v in zip(present, values.tolist()):
                out[k] = v
            return out

        step = self.shared["step"][rows]
        spread = p.std(0)
        recent = step >= now - 1
        old = (step >= now - 12) & (step <= now - 8)
        picks = [("Calm and normal", np.where(recent, -answer - spread, -9)), ("Banks disagree", np.where(recent, spread, -9)),
                 ("Looks like fraud", np.where(recent, answer - spread, -9)), ("Looks like fraud, but old", np.where(old, answer - spread, -9))]
        out, base = [], None
        for name, wish in picks:
            i = int(np.argmax(wish))
            base = base or float(importance[i])
            out.append({"kind": name, "transaction_id": int(self.shared["tx_id"][rows[i]]), "step": int(step[i]),
                        "answers": per_bank(p[:, i].round(4)), "confidence": per_bank(np.abs(2 * p[:, i] - 1).round(3)),
                        "weights": per_bank(weights[:, i].round(4)), "blend": round(float(answer[i]), 4), "equal": round(float(p[:, i].mean()), 4),
                        "spread": round(float(spread[i]), 3), "fraud_factor": round(float(1 + 4 * answer[i]), 2),
                        "dispute_factor": round(float(1 + 8 * spread[i]), 2),
                        "recent_factor": round(float(0.5 ** ((now - step[i]) / trust.LESSON_HALF_LIFE)), 2),
                        "times": round(float(importance[i]) / base, 1)})
        return out
