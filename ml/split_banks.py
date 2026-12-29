"""Gives every bank its own file, for running the banks as separate programs (backend/banknode.py).

Reads results/bank_files.npz and writes results/banks/: one file per bank with its labelled transactions,
and shared.npz without any label.
"""
import numpy as np

from config import BANKS, RESULTS, SHARED


def main():
    with np.load(RESULTS / "bank_files.npz") as f:
        data = {k: f[k] for k in f.files}
    out = RESULTS / "banks"
    out.mkdir(exist_ok=True)
    for owner, name in enumerate([*(b.split()[0].lower() for b in BANKS), "shared"]):
        mine = data["owner"] == owner
        keep = ("x", "step", "tx_id") if owner == SHARED else ("x", "y", "step", "tx_id")
        np.savez_compressed(out / f"{name}.npz", **{k: data[k][mine] for k in keep})
        print(f"{name:9s} {mine.sum():6d} transactions")


if __name__ == "__main__":
    main()
