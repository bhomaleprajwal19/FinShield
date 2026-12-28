"""The neural networks: one large teacher and one small student."""
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SEQUENCE = 8  # the transaction itself + up to 7 linked transactions


def neighbour_mean(x, links):
    """Average of the transactions linked to each transaction (links count in both directions)."""
    a = torch.cat([links[0], links[1]])
    b = torch.cat([links[1], links[0]])
    total = torch.zeros_like(x).index_add_(0, b, x[a])
    count = torch.zeros(x.size(0), dtype=x.dtype).index_add_(0, b, torch.ones_like(b, dtype=x.dtype))
    return total / count.clamp(min=1.0).unsqueeze(1)


class GraphLayer(nn.Module):
    """GraphSAGE layer: combine a transaction with the average of its neighbours."""

    def __init__(self, d_in, d_out):
        super().__init__()
        self.own = nn.Linear(d_in, d_out)
        self.near = nn.Linear(d_in, d_out, bias=False)

    def forward(self, x, links):
        return self.own(x) + self.near(neighbour_mean(x, links))


class GraphTransformerTeacher(nn.Module):
    """GraphSAGE learns who is linked to whom; the Transformer reads the linked transactions as a sequence."""

    def __init__(self, d_in, hidden=128, d_model=64, heads=4, layers=2, dropout=0.2):
        super().__init__()
        self.graph1, self.graph2 = GraphLayer(d_in, hidden), GraphLayer(hidden, hidden)
        self.token = nn.Linear(d_in, d_model)
        self.position = nn.Parameter(torch.zeros(SEQUENCE, d_model))
        layer = nn.TransformerEncoderLayer(d_model, heads, d_model * 2, dropout, batch_first=True)
        self.transformer = nn.TransformerEncoder(layer, layers)
        self.head = nn.Sequential(nn.Linear(hidden + d_model, hidden), nn.ReLU(), nn.Dropout(dropout), nn.Linear(hidden, 1))
        self.dropout = dropout

    def forward(self, x, links, sequence, nodes):
        h = F.dropout(F.relu(self.graph1(x, links)), self.dropout, self.training)
        h = F.relu(self.graph2(h, links))[nodes]
        ids = torch.cat([nodes.unsqueeze(1), sequence[nodes]], 1)
        z = self.transformer(self.token(x[ids.clamp(min=0)]) + self.position, src_key_padding_mask=ids < 0)[:, 0]
        return self.head(torch.cat([h, z], 1)).squeeze(1)


class Student(nn.Module):
    """The small model that goes live: one graph layer and a small head."""

    def __init__(self, d_in, hidden=32):
        super().__init__()
        self.graph = GraphLayer(d_in, hidden)
        self.head = nn.Sequential(nn.ReLU(), nn.Linear(hidden, 16), nn.ReLU(), nn.Linear(16, 1))

    def forward(self, x: torch.Tensor, links: torch.Tensor) -> torch.Tensor:
        return self.head(self.graph(x, links)).squeeze(1)


def linked_sequences(links, n, seed=0):
    """For every transaction: up to 7 linked ones, direct links first, then links of links (-1 = empty)."""
    rng = np.random.default_rng(seed)
    a, b = np.r_[links[0], links[1]], np.r_[links[1], links[0]]
    order = np.argsort(a, kind="stable")
    a, b = a[order], b[order]
    start = np.searchsorted(a, np.arange(n + 1))
    out = np.full((n, SEQUENCE - 1), -1, dtype=np.int64)
    for i in range(n):
        direct = b[start[i]:start[i + 1]]
        if len(direct) >= SEQUENCE - 1:
            out[i] = rng.choice(direct, SEQUENCE - 1, replace=False)
            continue
        found = list(dict.fromkeys(direct.tolist()))
        for j in list(found):
            for m in b[start[j]:start[j + 1]].tolist():
                if m != i and m not in found and len(found) < SEQUENCE - 1:
                    found.append(m)
        out[i, :len(found)] = found
    return torch.from_numpy(out)


def parameters(model):
    return sum(p.numel() for p in model.parameters())
