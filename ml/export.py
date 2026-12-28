"""Step 7. Pack what the website needs: the student of every step, demo transactions and worked examples."""
import json
import shutil

import numpy as np

import trust
from config import BANKS, FIRST_LIVE_STEP, LAST_STEP, RESULTS, SHARED, WORK
from evaluate import MAIN
from simulate import Replay


def demo_transactions(replay):
    """Every labelled bank transaction of the live period, plus the ones directly linked to them."""
    g = replay.g
    keep = (g["owner"] != SHARED) & (g["y"] >= 0) & (g["step"] >= FIRST_LIVE_STEP)
    a, b = g["links"]
    wanted = keep.copy()
    wanted[b[keep[a]]] = wanted[a[keep[b]]] = True
    ids = np.where(wanted)[0]
    renumber = np.full(len(wanted), -1)
    renumber[ids] = np.arange(len(ids))
    links = renumber[g["links"]]
    links = links[:, (links >= 0).all(0)]
    # what each bank's own teacher said when the transaction arrived, and how much the bank was trusted then
    delays = [int(d) for d in MAIN.split("-")]
    own_answer, own_trust = np.full(len(keep), np.nan, dtype=np.float32), np.zeros(len(keep), dtype=np.float32)
    for t in range(FIRST_LIVE_STEP, LAST_STEP + 1):
        rows = np.where((replay.owner != SHARED) & (replay.step == t))[0]
        bank = replay.owner[rows]
        own_answer[replay.nodes[rows]] = replay.bank_answers([t - d for d in delays], rows)[bank, np.arange(len(rows))]
        now = (g["step"] == t) & (g["owner"] != SHARED)
        own_trust[now] = replay.trust_at(t, delays)[g["owner"][now]]
    np.savez_compressed(RESULTS / "demo_transactions.npz", own_answer=own_answer[ids], own_trust=own_trust[ids], x=g["x"][ids].astype(np.float32), y=g["y"][ids], step=g["step"][ids],
                        tx_id=g["tx_id"][ids], owner=g["owner"][ids], links=links)


def bank_files(replay):
    """The rows behind the live training pages: every bank's labelled transactions, and the shared ones without labels."""
    g = replay.g
    ids = np.where((g["owner"] == SHARED) | (g["y"] >= 0))[0]
    y = np.where(g["owner"][ids] == SHARED, -1, g["y"][ids])
    np.savez_compressed(RESULTS / "bank_files.npz", x=g["x"][ids].astype(np.float16), y=y.astype(np.int8),
                        step=g["step"][ids].astype(np.int8), owner=g["owner"][ids].astype(np.int8), tx_id=g["tx_id"][ids])


def worked_examples(replay, per_step=2):
    """Real shared transactions where the banks disagree, with the full calculation."""
    delays = [int(d) for d in MAIN.split("-")]
    out = []
    for t in range(FIRST_LIVE_STEP, LAST_STEP + 1):
        rows = np.where((replay.owner == SHARED) & (replay.step == t) & (replay.y >= 0))[0]
        if not len(rows):
            continue
        p = replay.bank_answers([t - d for d in delays], rows)
        bank_trust = replay.trust_at(t, delays)
        w = trust.transaction_weights(p, bank_trust)
        answer = trust.blend(p, w)
        # half frauds, half normal ones, the most disputed first
        for label in (1, 0):
            mine = np.where(replay.y[rows] == label)[0]
            for i in mine[np.argsort(-p[:, mine].std(0))][:per_step]:
                out.append({"tx_id": int(replay.g["tx_id"][replay.nodes[rows[i]]]), "step": t, "fraud": bool(label),
                            "answers": [round(float(v), 4) for v in p[:, i]], "trust": bank_trust.round(4).tolist(),
                            "weights": w[:, i].round(4).tolist(), "equal": round(float(p[:, i].mean()), 4),
                            "finshield": round(float(answer[i]), 4),
                            "frauds_confirmed": [int(replay.frauds[k, max(0, t - 6):t - d + 1].sum()) for k, d in enumerate(delays)]})
    (RESULTS / "examples.json").write_text(json.dumps({"banks": BANKS, "items": out}, indent=1))
    return out


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    replay = Replay(0)
    demo_transactions(replay)
    bank_files(replay)
    ex = worked_examples(replay)
    shutil.copytree(WORK / "students" / MAIN, RESULTS / "students", dirs_exist_ok=True)
    print(len(ex), "worked examples and the students are ready in results/")
