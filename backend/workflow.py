"""The whole workflow, live: three banks upload data and train, the server blends their answers and trains the student.

This is the method of ml/ with one difference: here each bank trains only its XGBoost teacher, which takes seconds.
The second teacher (GraphSAGE + Transformer) needs minutes and is part of the saved results on the Results page.
The formulas are not copied: this file calls the same functions in ml/trust.py and ml/trees.py.
"""
import io
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from scoring import BANKS, FEATURES, RESULTS

sys.path.append(str(Path(__file__).resolve().parent.parent / "ml"))
import trees  # noqa: E402
import trust  # noqa: E402

DELAYS = [1, 4, 8]           # Aurora confirms fraud after 1 time step, Borealis after 4, Cobalt after 8
SHARED, PRACTICE, REVIEW_SHARE, JOBS = 3, 40000, 0.05, 4
COLUMNS = ["transaction_id", "step", "fraud", *FEATURES]


class Problem(Exception):
    """Something the person at the screen can fix. The text is shown to them."""


class Progress(xgb.callback.TrainingCallback):
    def __init__(self, bank):
        self.bank = bank

    def after_iteration(self, model, epoch, evals_log):
        self.bank["trees"] = epoch + 1
        return False


def average_precision(y, risk):
    """PR-AUC, without needing scikit-learn in the service."""
    hit = y[np.argsort(-risk, kind="stable")] == 1
    return float((np.cumsum(hit) / np.arange(1, len(hit) + 1))[hit].mean()) if hit.any() else None


def riskiest(risk, share=REVIEW_SHARE):
    flag = np.zeros(len(risk), dtype=bool)
    flag[np.argsort(-risk, kind="stable")[:max(1, round(len(risk) * share))]] = True
    return flag


def read_csv(raw):
    try:
        return pd.read_csv(io.BytesIO(raw))
    except (ValueError, pd.errors.ParserError):
        raise Problem("This is not a CSV file we can read.") from None


def features_of(table):
    missing = [c for c in FEATURES if c not in table]
    if missing:
        raise Problem(f"{len(missing)} columns are missing, for example {missing[0]}. Download the sample file to see the format.")
    x = table[FEATURES].apply(pd.to_numeric, errors="coerce").to_numpy(np.float32)
    if not np.isfinite(x).all():
        raise Problem("Some values are empty or are not numbers.")
    return x.clip(-10, 10)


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
    def __init__(self):
        with np.load(RESULTS / "bank_files.npz") as f:
            self.data = {k: f[k] for k in f.files}
        # three decimals, exactly like the sample CSV, so uploading that file gives the same model as the button
        self.exact = np.round(self.data["x"].astype(float), 3)
        self.data["x"] = self.exact.astype(np.float32)
        self.data["step"] = self.data["step"].astype(int)
        self.lock = threading.RLock()
        self.start(44)

    # ---- a new round ----
    def start(self, step):
        with self.lock:
            self.step = step
            self.banks = [{"status": "empty", "trees": 0} for _ in BANKS]
            self.secret = [{} for _ in BANKS]       # stays inside each bank: its rows and its model
            self.server = {"status": "waiting", "stage": None, "result": None}

    def state(self):
        with self.lock:
            return {"step": self.step, "banks": [{"name": n, "delay": d, "confirmed_to": self.step - d, **b}
                                                 for n, d, b in zip(BANKS, DELAYS, self.banks)], "server": dict(self.server)}

    # ---- inside a bank ----
    def sample(self, k):
        d = self.data
        return np.where((d["owner"] == k) & (d["step"] <= self.step - DELAYS[k]))[0]

    def sample_csv(self, k):
        d, rows = self.data, self.sample(k)
        table = pd.DataFrame(self.exact[rows], columns=FEATURES)
        for i, (name, values) in enumerate((("transaction_id", d["tx_id"]), ("step", d["step"]), ("fraud", d["y"]))):
            table.insert(i, name, values[rows])
        return table.to_csv(index=False, float_format="%.6g")

    def use_sample(self, k):
        d, rows = self.data, self.sample(k)
        self.put_file(k, "Sample file", d["x"][rows], d["y"][rows].astype(int), d["step"][rows])

    def upload(self, k, name, raw):
        table = read_csv(raw)
        if missing := [c for c in ("step", "fraud") if c not in table]:
            raise Problem(f"The column “{missing[0]}” is missing.")
        x = features_of(table)
        y, step = (pd.to_numeric(table[c], errors="coerce").to_numpy(float) for c in ("fraud", "step"))
        if not np.isin(y, (0, 1)).all():
            raise Problem("The column “fraud” may only hold 1 (fraud) and 0 (normal).")
        if not ((step >= 1) & (step == np.floor(step))).all():
            raise Problem("The column “step” must hold whole numbers from 1.")
        if step.max() >= self.step:
            raise Problem(f"We are living in step {self.step}, so the file cannot hold confirmed cases from step {int(step.max())}.")
        self.put_file(k, name, x, y.astype(int), step.astype(int))

    def put_file(self, k, name, x, y, step):
        if y.sum() < 10 or (y == 0).sum() < 10:
            raise Problem("The file needs at least 10 frauds and 10 normal transactions.")
        with self.lock:
            self.idle(k)
            self.secret[k] = {"x": x, "y": y, "step": step}
            self.banks[k] = {"status": "file", "trees": 0, "file": {
                "name": name[:80], "rows": len(y), "frauds": int(y.sum()), "normal": int((y == 0).sum()),
                "first_step": int(step.min()), "last_step": int(step.max())}}
            self.server = {"status": "waiting", "stage": None, "result": None}

    def idle(self, k=None):
        if self.server["status"] == "working" or any(b["status"] == "training" for i, b in enumerate(self.banks) if k in (None, i)):
            raise Problem("Training is still running. Please wait a moment.")

    def train(self, k, extra=None):
        """`extra`: payments an analyst has already decided on (x, y, step), before the bank's normal confirmation."""
        with self.lock:
            self.idle(k)
            if self.banks[k]["status"] == "empty":
                raise Problem("Add a data file first.")
            if self.banks[k]["status"] == "sent":
                raise Problem("This bank has already sent its answers. Add a file again to retrain.")
            bank, secret, now = self.banks[k], self.secret[k], self.step
            bank |= {"status": "training", "trees": 0, "error": None}
        self.background(self._train, bank, secret, now, extra)

    def background(self, work, holder, *args):
        def run():
            try:
                work(holder, *args)
            except Exception as error:       # never leave the page waiting for ever
                holder.update(status="file" if "file" in holder else "waiting", stage=None, error=f"Training stopped: {error}")
        threading.Thread(target=run, daemon=True).start()

    def _train(self, bank, secret, now, extra=None):
        begin = time.perf_counter()
        x, y, step = secret["x"], secret["y"], secret["step"]
        newest = int(step.max())
        # a small exam: learn without the newest two steps, then try to find the frauds in them
        old, exam = step < newest - 1, None
        if y[old].sum() >= 10 and (y[old] == 0).any() and y[~old].any():
            trial = trees.train_tree_teacher(x[old], y[old], step[old], newest - 2, jobs=JOBS)
            risk = trial.predict_proba(x[~old])[:, 1]
            exam = {"steps": [newest - 1, newest], "payments": int((~old).sum()), "frauds": int(y[~old].sum()),
                    "reviewed": int(riskiest(risk).sum()), "caught": int(y[~old][riskiest(risk)].sum())}
        if extra is not None:
            x, y, step = (np.concatenate([a, b]) for a, b in zip((x, y, step), extra))
            newest = int(step.max())
        model = trees.train_tree_teacher(x, y, step, newest, jobs=JOBS, callbacks=[Progress(bank)])
        model.set_params(callbacks=None)
        d = self.data
        rows = np.where((d["owner"] == SHARED) & (d["step"] <= now))[0]
        answers = model.predict_proba(d["x"][rows])[:, 1]
        report = np.bincount(step[y == 1], minlength=now)[:now]
        show = rows[-5:]
        secret |= {"model": model, "answers": answers, "report": report}
        bank |= {"status": "trained", "exam": exam, "learned_decisions": 0 if extra is None else len(extra[1]), "seconds": round(time.perf_counter() - begin, 1),
                 "model_kb": round(len(model.get_booster().save_raw("ubj")) / 1024), "answers": len(rows),
                 "letter": {"answers": [{"transaction_id": int(d["tx_id"][i]), "risk": round(float(a), 4)} for i, a in zip(show, answers[-5:])],
                            "frauds": [{"step": s, "count": int(report[s])} for s in range(max(1, now - 10), now)]}}

    def model_file(self, k):
        model = self.secret[k].get("model")
        if model is None:
            raise Problem("Train the teacher first.")
        return bytes(model.get_booster().save_raw("json"))

    def send(self, k):
        with self.lock:
            if self.banks[k]["status"] != "trained":
                raise Problem("Train the teacher first.")
            self.banks[k]["status"] = "sent"
            self.server = {"status": "ready" if all(b["status"] == "sent" for b in self.banks) else "waiting", "stage": None, "result": None}

    # ---- on the central server ----
    def blend(self):
        with self.lock:
            self.idle()
            if any(b["status"] != "sent" for b in self.banks):
                raise Problem("The server needs the answers of all three banks first.")
            self.server = {"status": "working", "stage": "Working out whom to trust", "result": None, "error": None}
            server, secret, now = self.server, [dict(s) for s in self.secret], self.step
        self.background(self._blend, server, secret, now)

    def _blend(self, server, secret, now):
        begin, d = time.perf_counter(), self.data
        rows = np.where((d["owner"] == SHARED) & (d["step"] <= now))[0]
        p, reports = np.stack([s["answers"] for s in secret]), np.stack([s["report"] for s in secret])
        shares = trust.bank_trust(reports, now)
        weights = trust.transaction_weights(p, shares)
        answer = trust.blend(p, weights)
        importance = trust.lesson_importance(p, answer, d["step"][rows], now)
        result = {"trust": self.explain_trust(reports, shares, now), "examples": self.explain_rows(rows, p, weights, answer, importance, now),
                  "shared": len(rows), "practice": PRACTICE}

        def student(bank_trust):
            w = trust.transaction_weights(p, bank_trust)
            a = trust.blend(p, w)
            lesson = trust.lesson_importance(p, a, d["step"][rows], now)
            x = d["x"][rows]
            extra = trust.practice_questions(x, lesson, PRACTICE, np.random.default_rng(0))
            server["stage"] = "The banks' teachers answer the practice questions"
            q = np.stack([s["model"].predict_proba(extra)[:, 1] for s in secret])
            server["stage"] = "Training the student"
            return trees.train_tree_student(np.vstack([x, extra]), np.r_[a, trust.blend(q, trust.transaction_weights(q, bank_trust))],
                                            np.r_[lesson, np.ones(PRACTICE)], jobs=JOBS)

        ours = student(shares)
        result["student_kb"] = round(len(ours.get_booster().save_raw("ubj")) / 1024)
        server["stage"] = "Training a second student with equal trust, to compare"
        equal = np.full(len(BANKS), 1 / len(BANKS))
        plain = student(equal)

        # the exam: this step's payments of the banks. Only here do we look at their true labels.
        test = np.where((d["owner"] != SHARED) & (d["step"] == now))[0]
        x, y, bank = d["x"][test], d["y"][test], d["owner"][test].astype(int)
        own = np.stack([s["model"].predict_proba(x)[:, 1] for s in secret])[bank, np.arange(len(test))]
        risks = {"alone": own, "equal": trust.live_score(own, plain.predict(x), equal[bank]),
                 "finshield": trust.live_score(own, ours.predict(x), shares[bank])}
        result["exam"] = {"payments": len(test), "frauds": int(y.sum()), "reviewed": int(riskiest(own).sum()), "methods": {
            name: {"caught": int(y[riskiest(r)].sum()), "pr_auc": average_precision(y, r)} for name, r in risks.items()}}
        result["seconds"] = round(time.perf_counter() - begin, 1)
        server |= {"status": "done", "stage": None, "result": result}

    @staticmethod
    def explain_trust(reports, shares, now):
        """The numbers behind trust.bank_trust, one row per bank."""
        steps = list(range(max(1, now - 8), now))
        half = [0.5 ** ((now - s) / trust.EXPERIENCE_HALF_LIFE) for s in steps]
        age = now - np.arange(reports.shape[1])
        points = (reports * 0.5 ** (age / trust.EXPERIENCE_HALF_LIFE)).sum(1)
        return {"steps": steps, "factors": [round(h, 3) for h in half], "banks": [
            {"frauds": reports[k, steps].tolist(), "points": round(float(points[k]), 1), "trust": round(float(shares[k]), 4)} for k in range(len(BANKS))]}

    def explain_rows(self, rows, p, weights, answer, importance, now):
        """A few real shared transactions with every factor of formulas 2 and 3."""
        step = self.data["step"][rows]
        spread = p.std(0)
        recent = step >= now - 1
        old = (step >= now - 12) & (step <= now - 8)
        picks = [("Calm and normal", np.where(recent, -answer - spread, -9)), ("Banks disagree", np.where(recent, spread, -9)),
                 ("Looks like fraud", np.where(recent, answer - spread, -9)), ("Looks like fraud, but old", np.where(old, answer - spread, -9))]
        out, base = [], None
        for name, wish in picks:
            i = int(np.argmax(wish))
            base = base or float(importance[i])
            out.append({"kind": name, "transaction_id": int(self.data["tx_id"][rows[i]]), "step": int(step[i]),
                        "answers": p[:, i].round(4).tolist(), "confidence": np.abs(2 * p[:, i] - 1).round(3).tolist(),
                        "weights": weights[:, i].round(4).tolist(), "blend": round(float(answer[i]), 4), "equal": round(float(p[:, i].mean()), 4),
                        "spread": round(float(spread[i]), 3), "fraud_factor": round(float(1 + 4 * answer[i]), 2),
                        "dispute_factor": round(float(1 + 8 * spread[i]), 2),
                        "recent_factor": round(float(0.5 ** ((now - step[i]) / trust.LESSON_HALF_LIFE)), 2),
                        "times": round(float(importance[i]) / base, 1)})
        return out
