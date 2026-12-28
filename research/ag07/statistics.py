"""Matched, family-aware summaries. Never count slots or repeats as independent cases."""

import random
from collections import Counter
from math import ceil

DRAWS = 2000
SEED = 707


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def interval(rows):
    """Percentile interval for a ratio, resampling whole contributing families."""
    grouped = Counter()
    weights = Counter()
    for family, n, d in rows:
        if d:
            grouped[family] += n
            weights[family] += d
    if len(grouped) < 2:
        return None
    values = [(grouped[k], weights[k]) for k in sorted(grouped)]
    if len({n / d for n, d in values}) == 1:
        value = values[0][0] / values[0][1]
        return [value, value]
    rng = random.Random(SEED)
    draws = []
    for _ in range(DRAWS):
        n, d = 0, 0
        for dn, dd in rng.choices(values, k=len(values)):
            n += dn
            d += dd
        draws.append(n / d)
    draws.sort()
    return [draws[ceil(0.025 * DRAWS) - 1], draws[ceil(0.975 * DRAWS) - 1]]


def mcnemar(wins, losses):
    """Two-sided exact conditional binomial test on discordant independent pairs."""
    n = wins + losses
    if not n:
        return 1.0
    term = total = 1
    for j in range(1, min(wins, losses) + 1):
        term = term * (n - j + 1) // j
        total += term
    return min(1.0, 2 * total / (1 << n))


def paired(observations):
    """One comparison per case with a common denominator. Retain incomplete-case failures."""
    wins = sum(a and not b for _, a, b in observations)
    losses = sum(b and not a for _, a, b in observations)
    families = len({family for family, _, _ in observations})
    n = len(observations)
    return dict(
        cases=n,
        families=families,
        wins=wins,
        losses=losses,
        delta=ratio(wins - losses, n),
        ci95=interval((family, int(a) - int(b), 1) for family, a, b in observations),
        exact_mcnemar_p=mcnemar(wins, losses) if n and n == families else None,
    )


def kappa(votes):
    if not votes:
        return None
    observed = sum(a == b for a, b in votes) / len(votes)
    a = sum(a for a, _ in votes) / len(votes)
    b = sum(b for _, b in votes) / len(votes)
    chance = a * b + (1 - a) * (1 - b)
    return ratio(observed - chance, 1 - chance)


def percentiles(values):
    values = sorted(v for v in values if v is not None)
    return {str(p): values[ceil(len(values) * p / 100) - 1] if values else None for p in (50, 95)}
