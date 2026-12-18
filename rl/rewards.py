"""Per-tank normalization for duels. No live-service tank data required."""
import numpy as np


def calibrate(arena, reference):
    """Fixed reference sample independent of the evolving opponent pool."""
    n = len(arena.tanks)
    totals = np.zeros(n)
    counts = np.zeros(n)
    for seed in (830921, 3105527, 7900458, 9245511):
        row = arena.play([reference], [-1], 65536, seed, [reference], details=True)[0]
        ids = row[:, 8].astype(np.intp)
        counts += np.bincount(ids, minlength=n)
        totals += np.bincount(ids, weights=row[:, 6], minlength=n)
    if np.any(counts < 100) or np.any(totals <= 0):
        raise ValueError("Insufficient calibration data for a tank")
    return (totals / counts).astype(np.float32)


def duel_rewards(out, expected):
    """Score realized damage, tactical trade and outcomes, not trigger pulls."""
    win, loss, damage = out[..., 1], out[..., 2], out[..., 6]
    vehicle = out[..., 8].astype(np.intp)
    taken, dealt, idle, blocked, seconds = np.moveaxis(out[..., 9:14], -1, 0)
    # WN8's corrected damage ratio with a duel-specific cap for outliers.
    relative = np.clip((damage/expected[vehicle] - .22)/.78, 0, 2)
    progress = .55*relative + .30*(dealt-taken)
    # Tanking is useful only in a productive exchange. Never pay for misses.
    trade = .08*np.minimum(blocked/780, 1)*np.minimum(dealt*2, 1)
    missed = .18*np.clip((idle-3)/12, 0, 1)
    draw = 1-win-loss
    return (2*win - 1.65*loss - 1.05*draw + progress + trade - missed
            - .25*(damage == 0) - .08*seconds/120)
