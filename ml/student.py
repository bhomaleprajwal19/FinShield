"""The GraphSAGE student of our first version, kept for comparison. The student we deploy is in trees.py."""
import numpy as np
import torch
import torch.nn.functional as F

from models import Student


class GraphStudent:
    """The GraphSAGE student from our first version, kept for comparison. It keeps learning from step to step."""

    def __init__(self, d_in, seed=0):
        torch.manual_seed(seed)
        self.net = Student(d_in, hidden=64)
        self.opt = torch.optim.Adam(self.net.parameters(), lr=2e-3, weight_decay=1e-5)
        self.started = False

    def fit(self, x, near, answers, importance):
        """`near` is the average of each transaction's links, which is all one GraphSAGE layer needs."""
        x, near, answers, importance = (torch.tensor(np.asarray(a), dtype=torch.float32) for a in (x, near, answers, importance))
        for _ in range(12 if self.started else 30):
            for part in torch.randperm(len(x)).split(512):
                self.opt.zero_grad()
                loss = F.binary_cross_entropy_with_logits(self.forward(x[part], near[part]), answers[part], reduction="none")
                (importance[part] * loss).mean().backward()
                self.opt.step()
        self.started = True
        return self

    def forward(self, x, near):
        return self.net.head(self.net.graph.own(x) + self.net.graph.near(near)).squeeze(1)

    @torch.no_grad()
    def predict(self, x, near):
        return torch.sigmoid(self.forward(torch.from_numpy(x), torch.from_numpy(near))).numpy()
