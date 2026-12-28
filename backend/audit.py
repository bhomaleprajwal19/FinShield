"""Novelty 4, live: a bank may lie about its frauds, an auditor opens a few cases, and a log keeps everybody honest.

1. Every bank writes its report into the log: how many frauds it confirmed per step, plus one fingerprint (SHA-256)
   of its list of cases. The fingerprint reveals nothing, but the list can no longer be changed.
2. The auditor opens a few cases per bank. Cases that bring more trust are picked more often.
3. A bank with an invented case loses all trust in this round.

Every log entry holds the fingerprint of the entry before it, so a later change breaks the chain.
The frauds are the real ones of the demo banks. The formulas come from ml/trust.py.
"""
import hashlib
import json
import secrets
import threading

import numpy as np

from scoring import BANKS
from workflow import DELAYS, trust

NEWEST = 3        # a lying bank adds frauds in the newest three steps, where they bring most trust


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Log:
    """A chain of entries. Changing one entry breaks the chain from that entry on."""

    def __init__(self):
        self.entries = []

    def add(self, who, what, content):
        entry = {"number": len(self.entries) + 1, "who": who, "what": what, "content": content,
                 "before": self.entries[-1]["hash"] if self.entries else "0" * 64}
        self.entries.append(entry | {"hash": fingerprint(entry)})

    def first_broken(self):
        before = "0" * 64
        for entry in self.entries:
            body = {k: v for k, v in entry.items() if k != "hash"}
            if entry["before"] != before or fingerprint(body) != entry["hash"]:
                return entry["number"]
            before = entry["hash"]
        return None


class Audit:
    def __init__(self, data):
        self.data, self.lock = data, threading.Lock()
        self.run(44, 2, 20, trust.CHECKS)

    def real_cases(self, bank, now):
        """The frauds this bank has really confirmed by now: (transaction, step)."""
        d = self.data
        rows = np.where((d["owner"] == bank) & (d["y"] == 1) & (d["step"] <= now - DELAYS[bank]))[0]
        return [(int(d["tx_id"][i]), int(d["step"][i])) for i in rows]

    def run(self, step, liar, lie, checks, seed=None):
        """One round. `liar`: the lying bank or None; `lie`: frauds it claims in each of the newest three steps."""
        rng, log = np.random.default_rng(seed), Log()
        real, cases = [self.real_cases(k, step) for k in range(len(BANKS))], []
        for k in range(len(BANKS)):
            mine = [{"case": tx, "step": s, "real": True} for tx, s in real[k]]
            if k == liar:
                for s in range(step - NEWEST, step):
                    there = sum(c["step"] == s for c in mine)
                    mine += [{"case": int(rng.integers(10**8, 10**9)), "step": s, "real": False} for _ in range(max(0, lie - there))]
            for c in mine:
                c["seal"] = fingerprint([c["case"], c["step"], secrets.token_hex(8)])
            cases.append(mine)
        count = lambda lists: np.array([np.bincount([c["step"] for c in m], minlength=step)[:step] for m in lists])
        claimed, true = count(cases), count([[c for c in m if c["real"]] for m in cases])
        steps = list(range(step - 8, step))
        for k, name in enumerate(BANKS):
            log.add(name, "Report", {"frauds": {str(s): int(claimed[k, s]) for s in steps if claimed[k, s]},
                                     "cases": len(cases[k]), "seal": fingerprint([c["seal"] for c in cases[k]])})
        banks, after = [], claimed.copy()
        for k, name in enumerate(BANKS):
            worth = 0.5 ** ((step - np.array([c["step"] for c in cases[k]])) / trust.EXPERIENCE_HALF_LIFE)
            opened = [cases[k][i] for i in rng.choice(len(worth), checks, p=worth / worth.sum())] if checks else []
            caught = any(not c["real"] for c in opened)
            if caught:
                after[k] = 0
            if checks:
                log.add("Auditor", f"Check of {name}", {"opened": [c["seal"][:12] for c in opened], "invented": sum(not c["real"] for c in opened)})
            banks.append({"name": name, "claimed": claimed[k, steps].tolist(), "real": true[k, steps].tolist(), "caught": caught,
                          "opened": [{"case": c["case"], "step": c["step"], "real": c["real"]} for c in opened],
                          "chance": trust.catch_chance(claimed[k], true[k], step, checks)})
        shares = {name: trust.bank_trust(c, step) for name, c in (("trust_honest", true), ("trust_claimed", claimed), ("trust_audited", after))}
        for k, bank in enumerate(banks):
            bank |= {name: round(float(s[k]), 4) for name, s in shares.items()}
        log.add("Server", "Trust", {b["name"]: b["trust_audited"] for b in banks})
        k = 0 if liar is None else liar
        curve = [round(float(trust.catch_chance(claimed[k], true[k], step, q)), 4) for q in range(16)]
        with self.lock:
            self.log, self.changed = log, None
            self.round = {"step": step, "liar": liar, "lie": lie, "checks": checks, "steps": steps, "banks": banks, "curve": curve}
        return self.state()

    def state(self):
        with self.lock:
            return self.round | {"log": self.log.entries, "broken": self.log.first_broken(), "changed": self.changed}

    def tamper(self, number):
        """Somebody changes an old entry in secret: one digit of the first number in it."""
        with self.lock:
            entry = self.log.entries[number - 1]
            content = json.loads(json.dumps(entry["content"]))
            place = content.get("frauds") or content
            key = next(k for k, v in place.items() if isinstance(v, (int, float)))
            self.changed = {"number": number, "field": key, "old": place[key], "new": place[key] + 1}
            place[key] += 1
            self.log.entries[number - 1] = entry | {"content": content}
        return self.state()

    def noise(self, step, epsilon, seed=None):
        """Privacy: every bank adds random noise to its counts before it sends them (Laplace, differential privacy)."""
        rng = np.random.default_rng(seed)
        true = np.array([np.bincount([s for _, s in self.real_cases(k, step)], minlength=step)[:step] for k in range(len(BANKS))])
        sent = true.copy()
        for k, delay in enumerate(DELAYS):
            known = slice(1, step - delay + 1)
            sent[k, known] = np.maximum(0, np.round(true[k, known] + rng.laplace(0, 1 / epsilon, true[k, known].shape)))
        steps = list(range(step - 8, step))
        return {"steps": steps, "banks": [{"name": n, "known_to": step - DELAYS[k], "real": true[k, steps].tolist(), "sent": sent[k, steps].tolist(),
                                          "trust": round(float(trust.bank_trust(true, step)[k]), 4), "trust_sent": round(float(trust.bank_trust(sent, step)[k]), 4)}
                                         for k, n in enumerate(BANKS)]}
