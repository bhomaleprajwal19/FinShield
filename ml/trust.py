"""Step 3. The central server decides whom to trust. This file holds the four novelties.

Inputs from each bank: its teachers' predictions on the shared transactions, and one small report:
how many frauds it confirmed in each time step so far. No customer data and no individual labels. Only a neutral auditor sees the few cases it opens.
"""
import numpy as np

EXPERIENCE_HALF_LIFE = 2     # a fraud confirmed 2 steps ago counts half as much as one confirmed now
CONFIDENCE_POWER = 1.0
LESSON_HALF_LIFE = 4
CHECKS = 5                   # cases an auditor opens per bank and round


TREE_SHARE = 0.75            # each bank answers with 75% XGBoost teacher + 25% graph teacher


def to_logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def bank_answer(tree, graph):
    """A bank merges its two teachers before it sends one prediction per transaction."""
    return 1 / (1 + np.exp(-(TREE_SHARE * to_logit(tree) + (1 - TREE_SHARE) * to_logit(graph))))


def bank_trust(confirmed_frauds, now, half_life=EXPERIENCE_HALF_LIFE):
    """NOVELTY 3, temporal-aware teacher selection.

    A bank earns trust from the frauds it has confirmed recently. `confirmed_frauds[k][s]` is the number of
    frauds of step s that bank k has confirmed by now. Slow banks have zeros for the newest steps, so their
    trust falls by itself when fraud changes.
    """
    experience = points(confirmed_frauds, now, half_life).sum(1) + 1e-6
    return experience / experience.sum()


def points(confirmed_frauds, now, half_life=EXPERIENCE_HALF_LIFE):
    """The trust points of every bank and step: frauds, each worth 1/2 to the power of (age / half-life)."""
    counts = np.asarray(confirmed_frauds, dtype=float)
    age = now - np.arange(counts.shape[1])
    return counts * np.where(age > 0, 0.5 ** (age / half_life), 0)


def catch_chance(claimed, real, now, checks=CHECKS):
    """NOVELTY 4, audited trust. Can a bank lie about its frauds?

    In every round an auditor opens a few of a bank's reported cases. The cases are not picked evenly: a case that
    brings the bank more trust is picked more often. So the more trust a bank gains by lying, the sooner it is caught:
    chance = 1 - (share of its points that is real) ^ checks. Honest banks lose nothing.
    """
    all_points, real_points = points([claimed], now).sum(), points([np.minimum(claimed, real)], now).sum()
    return 1 - (real_points / all_points) ** checks if all_points > 0 else 0.0


def transaction_weights(predictions, trust):
    """NOVELTY 1, transaction-level adaptive weighting.

    For every single transaction, a bank that is sure of its answer (close to 0% or 100%) gets more say
    than a bank that is guessing (close to 50%). Returns one weight per bank and transaction; each
    transaction's weights add up to 1.
    """
    confidence = np.abs(2 * predictions - 1)
    weight = trust[:, None] * np.exp(CONFIDENCE_POWER * confidence)
    return weight / weight.sum(0)


def fed_et_weights(predictions):
    """A published method, only for comparison: Fed-ET (Cho et al., 2022) gives more say to the model whose class
    probabilities vary more. For two classes that variance is (p - 0.5)^2. It knows nothing about time."""
    variance = (predictions - 0.5) ** 2 + 1e-9
    return variance / variance.sum(0)


def blend(predictions, weights):
    return (weights * predictions).sum(0)


def live_score(own_teacher, student, own_trust):
    """How a bank scores its payments. The same trust number is used once more: an experienced bank listens
    mostly to its own teacher, a bank without recent cases listens mostly to the shared student."""
    return own_trust * own_teacher + (1 - own_trust) * student


def lesson_importance(predictions, answer, step, now, fraud=4.0, dispute=4.0, half_life=LESSON_HALF_LIFE):
    """NOVELTY 2, fraud-aware distillation.

    Not every shared transaction teaches the student equally much. We raise the importance of
    fraud-like ones (rare), ones the banks disagree about (difficult) and recent ones.
    """
    importance = (1 + fraud * answer) * (1 + dispute * 2 * predictions.std(0)) * 0.5 ** ((now - step) / half_life)
    return importance / importance.mean()


def practice_questions(x, importance, amount, rng, mix=0.3):
    """Also NOVELTY 2: extra lessons where they matter most, without touching any customer data.

    We make new practice transactions by mixing two shared ones: 70% of the values from one, 30% from the
    other. Both are picked by importance, so practice concentrates on fraud-like, disputed and recent cases.
    The banks' teachers then answer them just like the real shared transactions.
    """
    chance = importance / importance.sum()
    first, second = rng.choice(len(x), (2, amount), p=chance)
    return np.where(rng.random((amount, x.shape[1])) < mix, x[second], x[first])
