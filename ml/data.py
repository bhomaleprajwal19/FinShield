"""Step 1. Split the Elliptic Bitcoin graph into three private banks and one shared set.

Every time step of the dataset is a separate transaction graph. We cut each one into small clusters,
then hand the clusters out:
    15%  go to the shared set. Everyone can see these transactions, but nobody has labels for them.
    85%  go to the banks. Each bank prefers one kind of cluster, so the banks differ from each other.
Links between different owners are removed, because a bank cannot see another bank's customers.
"""
import argparse

import numpy as np
import pandas as pd
import pymetis
import torch

from config import BANKS, DATA, LAST_STEP, SHARED, SHARED_FRACTION, WORK

CLUSTERS_PER_STEP = 25


def load_elliptic():
    """Returns features, labels (1 fraud, 0 normal, -1 unknown), time steps, ids and links."""
    from torch_geometric.datasets import EllipticBitcoinDataset
    raw = DATA / "elliptic" / "raw"
    processed = DATA / "elliptic" / "processed" / "data.pt"
    if processed.exists():
        saved = torch.load(processed, weights_only=False)
        graph = saved[0]
        x, y, links = (graph[k] for k in ("x", "y", "edge_index")) if isinstance(graph, dict) else (graph.x, graph.y, graph.edge_index)
    else:
        graph = EllipticBitcoinDataset(str(DATA / "elliptic"))[0]  # downloads about 700 MB once
        x, y, links = graph.x, graph.y, graph.edge_index
    step_file = DATA / "time_step.npy"
    if not step_file.exists():
        steps = pd.read_csv(raw / "elliptic_txs_features.csv", header=None, usecols=[1])[1].values
        np.save(step_file, steps.astype(np.int64))
    tx_id = pd.read_csv(raw / "elliptic_txs_classes.csv")["txId"].values.astype(np.int64)
    y = y.numpy().astype(np.int64)
    y[y == 2] = -1
    return x.clamp(-10, 10).numpy().astype(np.float32), y, np.load(step_file).astype(np.int64), tx_id, links.numpy()


def make_clusters(step, links):
    cluster = np.empty(len(step), dtype=np.int64)
    for t in range(1, LAST_STEP + 1):
        nodes = np.where(step == t)[0]
        local = np.full(len(step), -1)
        local[nodes] = np.arange(len(nodes))
        inside = local[links[0]] >= 0
        neighbours = [[] for _ in nodes]
        for a, b in zip(local[links[0][inside]], local[links[1][inside]]):
            neighbours[a].append(int(b))
            neighbours[b].append(int(a))
        _, part = pymetis.part_graph(CLUSTERS_PER_STEP, adjacency=neighbours)
        cluster[nodes] = (t - 1) * CLUSTERS_PER_STEP + np.asarray(part)
    return cluster


def assign_owners(x, cluster, seed):
    """Banks are made different on purpose: each one gets 70% of the clusters of 'its' type."""
    n = cluster.max() + 1
    mean = np.zeros((n, x.shape[1]))
    np.add.at(mean, cluster, x)
    mean /= np.bincount(cluster, minlength=n).clip(min=1)[:, None]
    centred = mean - mean.mean(0)
    main_direction = centred @ np.linalg.svd(centred, full_matrices=False)[2][0]
    kind = np.digitize(main_direction, np.quantile(main_direction, [1 / 3, 2 / 3]))
    rng = np.random.default_rng(seed)
    owner = np.empty(n, dtype=np.int64)
    for c in range(n):
        chance = np.full(len(BANKS), 0.15)
        chance[kind[c]] = 0.70
        owner[c] = SHARED if rng.random() < SHARED_FRACTION else rng.choice(len(BANKS), p=chance)
    return owner[cluster]


def main(seed=0):
    x, y, step, tx_id, links = load_elliptic()
    owner = assign_owners(x, make_clusters(step, links), seed)
    links = links[:, owner[links[0]] == owner[links[1]]]
    WORK.mkdir(exist_ok=True)
    np.savez(WORK / f"graph_{seed}.npz", x=x, y=y, step=step, tx_id=tx_id, links=links, owner=owner)
    for k, name in enumerate([*BANKS, "Shared set"]):
        mine = owner == k
        late = mine & (step >= 43)
        print(f"{name:16s} {mine.sum():6d} transactions, {(y[mine] == 1).sum():4d} known frauds, {(y[late] == 1).sum():3d} after the shift")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--seed", type=int, default=0)
    main(args.parse_args().seed)
