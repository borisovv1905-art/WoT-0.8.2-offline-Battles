"""Classic WN8 for *aggregated* records, separate from the duel reward."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Stats:
    damage: float
    frags: float
    spots: float
    defense: float
    wins: float

    def __post_init__(self):
        if not all(math.isfinite(x) and x >= 0 for x in vars(self).values()):
            raise ValueError("Expected finite nonnegative statistics")


def wn8(records):
    """Each record is (battles, actual totals, expected per battle).
    Wins are actual wins and expected probability (0..1), respectively.
    Convert XVM percentage win rates to probabilities before calling.
    """
    actual = [0.] * 5
    expected = [0.] * 5
    for battles, stats, norms in records:
        if not isinstance(battles, int) or battles <= 0 or stats.wins > battles or norms.wins > 1:
            raise ValueError("Invalid battle count, wins or expected probability")
        for i, field in enumerate(Stats.__annotations__):
            actual[i] += getattr(stats, field)
            expected[i] += battles * getattr(norms, field)
    if min(expected) <= 0:
        raise ValueError("All five expected totals must be positive")
    dmg, kills, spots, defense, wins = [a/e for a, e in zip(actual, expected)]
    d = max(0., (dmg-.22)/.78)
    f = max(0., min(d+.2, (kills-.12)/.88))
    s = max(0., min(d+.1, (spots-.38)/.62))
    b = max(0., min(d+.1, (defense-.1)/.9))
    w = max(0., min(1.8, (wins-.71)/.29))
    return 980*d + 210*d*f + 155*f*s + 75*b*f + 145*w
