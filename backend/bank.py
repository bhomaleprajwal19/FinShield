"""Everything that happens inside one bank: its confirmed cases, its teacher, and the little it sends out.

The website can hold three of these itself (one program), or each one can run alone (banknode.py) and be
reached over the network. Both ways use this same code, so they give the same results.
"""
import io
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from scoring import ARTIFACTS, BANKS, FEATURES

sys.path.append(str(Path(__file__).resolve().parent.parent / "ml"))
import trees  # noqa: E402
import trust  # noqa: E402

DELAYS = [1, 4, 8]           # Aurora confirms fraud after 1 time step, Borealis after 4, Cobalt after 8
SHARED, REVIEW_SHARE, JOBS = 3, 0.05, 4
SPLIT = ARTIFACTS / "banks"    # one file per bank, written by ml/split_banks.py


def short_name(k):
    return BANKS[k].split()[0].lower()


class Problem(Exception):
    """Something the person at the screen can fix. The text is shown to them."""


# ---- reading data ----
def load(path):
    with np.load(path) as f:
        data = {k: f[k] for k in f.files}
    # three decimals, exactly like the sample CSV, so uploading that file gives the same model as the button
    data["exact"] = np.round(data["x"].astype(float), 3)
    data["x"] = data["exact"].astype(np.float32)
    data["step"] = data["step"].astype(int)
    return data


def rows_of(data, owner):
    mine = data["owner"] == owner
    return {k: v[mine] for k, v in data.items()}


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


def riskiest(risk, share=REVIEW_SHARE):
    flag = np.zeros(len(risk), dtype=bool)
    flag[np.argsort(-risk, kind="stable")[:max(1, round(len(risk) * share))]] = True
    return flag


class Progress(xgb.callback.TrainingCallback):
    def __init__(self, info):
        self.info = info

    def after_iteration(self, model, epoch, evals_log):
        self.info["trees"] = epoch + 1
        return False


def background(work, holder, *args):
    def run():
        try:
            work(holder, *args)
        except Exception as error:       # never leave the page waiting for ever
            holder.update(status="file" if "file" in holder else "waiting", stage=None, error=f"Training stopped: {error}")
    threading.Thread(target=run, daemon=True).start()


class Bank:
    """`own` are this bank's rows with labels; `shared` are the rows every participant has, without labels."""

    def __init__(self, k, own, shared):
        self.k, self.own, self.shared = k, own, shared
        self.lock = threading.RLock()
        self.reset(44)

    def reset(self, step):
        with self.lock:
            self.step = step
            self.info = {"status": "empty", "trees": 0}
            self.secret = {}                        # never leaves the bank: its rows and its model

    def state(self):
        with self.lock:
            return dict(self.info)

    def shared_rows(self):
        return np.where(self.shared["step"] <= self.step)[0]

    # ---- the confirmed cases ----
    def sample(self):
        return np.where(self.own["step"] <= self.step - DELAYS[self.k])[0]

    def sample_csv(self):
        d, rows = self.own, self.sample()
        table = pd.DataFrame(d["exact"][rows], columns=FEATURES)
        for i, (name, values) in enumerate((("transaction_id", d["tx_id"]), ("step", d["step"]), ("fraud", d["y"]))):
            table.insert(i, name, values[rows])
        return table.to_csv(index=False, float_format="%.6g")

    def use_sample(self, excluded_ids=()):
        d, rows = self.own, self.sample()
        excluded = set(map(int, excluded_ids))
        if excluded:
            rows = rows[~np.isin(d["tx_id"][rows], np.fromiter(excluded, dtype=np.int64))]
        self.put_file("Sample file", d["x"][rows], d["y"][rows].astype(int), d["step"][rows])

    def upload(self, name, raw):
        table = read_csv(raw)
        if missing := [c for c in ("transaction_id", "step", "fraud") if c not in table]:
            raise Problem(f"The column “{missing[0]}” is missing.")
        x = features_of(table)
        ids = pd.to_numeric(table["transaction_id"], errors="coerce").to_numpy(float)
        y, step = (pd.to_numeric(table[c], errors="coerce").to_numpy(float) for c in ("fraud", "step"))
        if not np.isfinite(ids).all() or not np.equal(ids, np.floor(ids)).all():
            raise Problem("The transaction_id column must contain whole numeric payment IDs.")
        if len(np.unique(ids)) != len(ids):
            raise Problem("Each transaction_id may appear only once in the training file.")
        if not np.isin(y, (0, 1)).all():
            raise Problem("The column “fraud” may only hold 1 (fraud) and 0 (normal).")
        if not np.isfinite(step).all() or not ((step >= 1) & (step == np.floor(step))).all():
            raise Problem("The column “step” must hold whole numbers from 1.")
        confirmed_through = self.step - DELAYS[self.k]
        if step.max() > confirmed_through:
            raise Problem(f"This bank has confirmed cases only through step {confirmed_through}. The file includes step {int(step.max())}; pending cases cannot be used for training.")
        self.put_file(name, x, y.astype(int), step.astype(int))

    def put_file(self, name, x, y, step):
        if y.sum() < 10 or (y == 0).sum() < 10:
            raise Problem("The file needs at least 10 frauds and 10 normal transactions.")
        with self.lock:
            self.idle()
            self.secret = {"x": x, "y": y, "step": step}
            self.info = {"status": "file", "trees": 0, "file": {
                "name": name[:80], "rows": len(y), "frauds": int(y.sum()), "normal": int((y == 0).sum()),
                "first_step": int(step.min()), "last_step": int(step.max())}}

    def idle(self):
        if self.info["status"] == "training":
            raise Problem("Training is still running. Please wait a moment.")

    # ---- the teacher ----
    def train(self, extra=None):
        """Resolve verified analyst feedback against this bank's local rows before training."""
        if extra is not None:
            ids = np.asarray(extra["transaction_ids"], dtype=np.int64)
            labels = np.asarray(extra["y"], dtype=np.int8)
            steps = np.asarray(extra["step"], dtype=np.int64)
            local = {int(tx_id): i for i, tx_id in enumerate(self.own["tx_id"])}
            if not (len(ids) == len(labels) == len(steps)):
                raise Problem("The verified feedback record is incomplete.")
            try:
                rows = np.asarray([local[int(tx_id)] for tx_id in ids], dtype=np.int64)
            except KeyError:
                raise Problem("A verified payment is not present in this bank's local data.") from None
            local_steps = self.own["step"][rows]
            if not np.array_equal(local_steps, steps):
                raise Problem("The verified payment stage does not match this bank's local record.")
            extra = (self.own["x"][rows], labels, local_steps)
        with self.lock:
            self.idle()
            if self.info["status"] == "empty":
                raise Problem("Add a data file first.")
            if self.info["status"] == "sent":
                raise Problem("This bank has already sent its answers. Add a file again to retrain.")
            self.info |= {"status": "training", "trees": 0, "error": None}
            info, secret, now = self.info, self.secret, self.step
        background(self._train, info, secret, now, extra)

    def _train(self, info, secret, now, extra):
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
        model = trees.train_tree_teacher(x, y, step, newest, jobs=JOBS, callbacks=[Progress(info)])
        model.set_params(callbacks=None)
        rows = self.shared_rows() if now == self.step else np.where(self.shared["step"] <= now)[0]
        answers = model.predict_proba(self.shared["x"][rows])[:, 1]
        report = np.bincount(step[y == 1], minlength=now)[:now]
        show = rows[-5:]
        secret |= {"model": model, "answers": answers, "report": report}
        info |= {"status": "trained", "exam": exam, "learned_decisions": 0 if extra is None else len(extra[1]), "seconds": round(time.perf_counter() - begin, 1),
                 "model_kb": round(len(model.get_booster().save_raw("ubj")) / 1024), "answers": len(rows),
                 "letter": {"answers": [{"transaction_id": int(self.shared["tx_id"][i]), "risk": round(float(a), 4)} for i, a in zip(show, answers[-5:])],
                            "frauds": [{"step": s, "count": int(report[s])} for s in range(max(1, now - 10), now)]}}

    def model_file(self):
        with self.lock:
            model = self.secret.get("model")
        if model is None:
            raise Problem("Train the teacher first.")
        return bytes(model.get_booster().save_raw("json"))

    # ---- what leaves the bank ----
    def send(self):
        """Its answers on the shared payments, and how many frauds it confirmed per step. Nothing else."""
        with self.lock:
            if self.info["status"] != "trained":
                raise Problem("Train the teacher first.")
            self.info["status"] = "sent"
            return self.secret["answers"], self.secret["report"]

    def answer(self, x):
        """The teacher answers the server's practice payments."""
        with self.lock:
            model = self.secret.get("model")
        if model is None:
            raise Problem(f"{BANKS[self.k]} has no teacher. Train it again.")
        return model.predict_proba(x)[:, 1]

    def exam(self, students, own_trust):
        """Scores this step's own payments. `students` are the server's two students, ours and the equal-trust one.

        The true labels in the answer are used for the comparison table of the demonstration only. They are
        never used for training or for trust.
        """
        test = np.where(self.own["step"] == self.step)[0]
        x = self.own["x"][test]
        own = self.answer(x)
        risks = [own]
        for raw, share in zip(students[::-1], own_trust[::-1]):
            booster = xgb.Booster(params={"nthread": JOBS})
            booster.load_model(bytearray(raw))
            risks.append(trust.live_score(own, booster.predict(xgb.DMatrix(x)), share))
        return {"alone": risks[0], "equal": risks[1], "finshield": risks[2], "y": self.own["y"][test]}
