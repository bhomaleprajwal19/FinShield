"""Step 2. Every bank trains two teachers on its own transactions, again and again as labels arrive.

"Horizon h" means: the bank knows the true labels of its transactions up to time step h, and nothing later.
We train a teacher for every horizon once and store its predictions. A bank with a label delay of 4 that is
living in step 40 then simply uses its horizon-36 teachers, so no label is ever used before it arrives.

What leaves the bank: predictions on the shared transactions. Not its data, not its labels, not its models.
"""
import argparse
import time

import numpy as np
import scipy.sparse as sp
import torch
import torch.nn.functional as F

from config import BANKS, FIRST_LIVE_STEP, LAST_STEP, MAX_DELAY, SHARED, WORK
from models import GraphTransformerTeacher, linked_sequences
from trees import age_weight, train_tree_teacher

HORIZONS = list(range(FIRST_LIVE_STEP - MAX_DELAY - 1, LAST_STEP))   # 26 .. 48


def load(seed):
    with np.load(WORK / f"graph_{seed}.npz") as f:
        return {k: f[k] for k in f.files}


def scored_nodes(g):
    """Transactions we need predictions for: the shared set, and the banks' labelled recent ones."""
    return np.where((g["owner"] == SHARED) | ((g["y"] >= 0) & (g["step"] >= HORIZONS[0])))[0]


def tree_file(seed, bank, horizon):
    return WORK / f"tree_{seed}_{bank}_{horizon}.ubj"


def neighbourhood(adjacency, batch):
    """The batch, its links and its links' links: all a two-layer graph model needs to look at."""
    keep = np.zeros(adjacency.shape[0], dtype=bool)
    keep[batch] = True
    ring = batch
    for _ in range(2):
        ring = np.unique(adjacency[ring].indices)
        ring = ring[~keep[ring]]
        keep[ring] = True
    ids = np.where(keep)[0]
    small = adjacency[ids][:, ids].tocoo()
    one_way = small.row < small.col
    return ids, np.stack([small.row[one_way], small.col[one_way]]).astype(np.int64)


def train_graph_teacher(model, opt, x, adjacency, seq, y, weight, known, rounds, rng):
    """Continues training the same network, so each new horizon only needs a few extra rounds."""
    model.train()
    fraud, normal = known[y[known] == 1], known[y[known] == 0]
    for _ in range(rounds):
        # fraud is rare, so every batch holds one fraud for every three normal transactions
        batch = np.unique(np.r_[rng.choice(fraud, 192, p=weight[fraud] / weight[fraud].sum()),
                                rng.choice(normal, 576, p=weight[normal] / weight[normal].sum())])
        ids, links = neighbourhood(adjacency, batch)
        position = torch.full((len(x) + 1,), -1, dtype=torch.long)      # last slot keeps "-1 = empty" working
        position[ids] = torch.arange(len(ids))
        nodes = position[batch]
        opt.zero_grad()
        z = model(x[ids], torch.from_numpy(links), position[seq[ids]], nodes)
        F.binary_cross_entropy_with_logits(z, torch.from_numpy(y[batch]).float()).backward()
        opt.step()


@torch.no_grad()
def graph_predictions(model, x, links, seq, nodes, true_rate, batch_rate=0.25):
    model.eval()
    z = model(x, links, seq, nodes)
    # undo the 1-in-4 fraud batches so that 20% really means about 20%
    shift = np.log(true_rate / (1 - true_rate)) - np.log(batch_rate / (1 - batch_rate))
    return torch.sigmoid(z + shift).numpy()


def main(seed=0, bank=None):
    torch.set_num_threads(1)
    g = load(seed)
    nodes = scored_nodes(g)
    for k in range(len(BANKS)) if bank is None else [bank]:
        start = time.time()
        torch.manual_seed(seed * 10 + k)
        rng = np.random.default_rng(seed * 10 + k)
        mine = g["owner"] == k
        x = torch.from_numpy(g["x"])
        seq = linked_sequences(g["links"], len(mine))
        # links between owners were removed in step 1, so a bank's batch can only reach the bank's own transactions
        both = np.concatenate([g["links"], g["links"][::-1]], axis=1)
        adjacency = sp.csr_matrix((np.ones(both.shape[1], dtype=np.int8), both), shape=(len(mine), len(mine)))
        ids, near_links = neighbourhood(adjacency, nodes)      # everything needed to score `nodes`
        position = torch.full((len(x) + 1,), -1, dtype=torch.long)
        position[ids] = torch.arange(len(ids))
        view = (x[ids], torch.from_numpy(near_links), position[seq[ids]], position[nodes])
        model = GraphTransformerTeacher(x.shape[1])
        opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-3)
        tree = np.zeros((len(HORIZONS), len(nodes)), dtype=np.float16)
        graph = np.zeros_like(tree)
        for i, h in enumerate(HORIZONS):
            known = np.where(mine & (g["y"] >= 0) & (g["step"] <= h))[0]
            tree_teacher = train_tree_teacher(g["x"][known], g["y"][known], g["step"][known], h, seed)
            tree_teacher.save_model(tree_file(seed, k, h))
            tree[i] = tree_teacher.predict_proba(g["x"][nodes])[:, 1]
            w = age_weight(g["step"], h)
            train_graph_teacher(model, opt, x, adjacency, seq, g["y"], w, known, 300 if i == 0 else 40, rng)
            rate = (w[known] * g["y"][known]).sum() / w[known].sum()
            graph[i] = graph_predictions(model, *view, rate)
        np.savez(WORK / f"teachers_{seed}_{k}.npz", tree=tree, graph=graph, nodes=nodes)
        torch.save(model.state_dict(), WORK / f"graph_teacher_{seed}_{k}.pt")
        print(f"split {seed}, {BANKS[k]}: {len(HORIZONS)} training rounds in {time.time() - start:.0f} s", flush=True)


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--seed", type=int, default=0)
    args.add_argument("--bank", type=int, default=None)
    a = args.parse_args()
    main(a.seed, a.bank)
