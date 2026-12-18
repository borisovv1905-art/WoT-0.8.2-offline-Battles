"""Adapt the original 66 weights on a mixed fleet. CUDA runs all duels."""
import argparse
import json
from pathlib import Path
import numpy as np
from gpu import Arena, MODEL, ROOT, cu, check
from vehicles import fleet
from rewards import calibrate, duel_rewards

OUTPUT = Path(__file__).with_name("fleet.json")
CANDIDATE = OUTPUT.with_name("fleet_v2.json")


def split(root):
    rows = sorted(fleet(root), key=lambda row: row[2]['hp'])
    if len(rows) < 20:
        raise ValueError("Expected the complete 0.8.2 vehicle directory")
    # Keep the historical holdout unchanged. The secret T23 has only a
    # 12.7 mm placeholder gun and no measurable expected damage in 0.8.2.
    return ([r for i, r in enumerate(rows) if i % 5 and r[0] != "usa:T23"], rows[::5])


def previous():
    return np.pad(json.loads(MODEL.read_text())['weights'], (0, 18))


def score(arena, population, size, seed, rivals, expected):
    out = arena.play(population, [-1]*len(population), size, seed, rivals, details=True)
    return duel_rewards(out, expected).mean(axis=1)


def train(arena, steps):
    old = np.asarray(json.loads(OUTPUT.read_text())["weights"])
    expected = calibrate(arena, old)
    print("Damage reference range", expected.min(), expected.max(), flush=True)
    best = 0.0
    saved = None
    for run, seed in enumerate((42, 384, 1853)):
        rng = np.random.default_rng(seed)
        mean = old.copy()
        std = np.full(84, (.012, .04, .09)[run])
        pool = []
        for g in range(1, steps+1):
            # Paired perturbations, common random numbers within a generation.
            delta = rng.normal(size=(64, 84))*std
            candidates = np.concatenate((mean+delta, mean-delta))
            fitness = score(arena, candidates, 4096, int(rng.integers(1, 2**31)),
                            [old, *pool], expected)
            top = candidates[np.argsort(fitness)[-16:]]
            mean = .3*mean + .7*top.mean(axis=0)
            std = np.maximum(.006, .5*std + .5*top.std(axis=0))
            if g % 10 == 0 or g == steps:
                pool = (pool+[mean.copy()])[-4:]
                # Averaging two good policies can erase their action thresholds.
                finalists = [old, mean, *top[-4:]]
                paired = arena.play(finalists, [-1]*len(finalists), 65536, 584332,
                                    [old], details=True)
                scores = duel_rewards(paired, expected).mean(axis=1, dtype=np.float64)
                for i, weights in enumerate(finalists[1:], 1):
                    gains = (paired[i] - paired[0]).mean(axis=0, dtype=np.float64)
                    val = scores[i] - scores[0]
                    if gains[1] > 0 and gains[2] <= 0 and gains[6] >= 0 and val > best:
                        best = val
                        saved = dict(seed=seed, generation=g, weights=weights.round(7).tolist())
                if g % 50 == 0 or g == steps:
                    print(seed, g, "best validation gain", round(float(best), 6), flush=True)
    if saved is None:
        print("No validation gain, keeping prior weights")
        return False
    saved["steps_per_run"] = steps
    CANDIDATE.write_text(json.dumps(saved)+'\n', encoding='ascii')
    return True


def audit_reward(arena, rows):
    """Fixed old policy versus candidate, with equal-weight stats per vehicle."""
    arena.set_tanks([r[2] for r in rows])
    old = json.loads(OUTPUT.read_text())["weights"]
    new = json.loads(CANDIDATE.read_text())["weights"]
    expected = calibrate(arena, old)
    totals = np.zeros((2, 2, 7))
    by_tank = np.zeros((2, len(rows)))
    counts = np.zeros(len(rows))
    for seed in np.random.default_rng(90714).integers(1, 2**31, 16):
        out = arena.play([old, new], [-1, -1], 65536, int(seed), [old], details=True)
        reward = duel_rewards(out, expected)
        ids = out[0, :, 8].astype(int)
        counts += np.bincount(ids, minlength=len(rows))
        for i in range(2):
            by_tank[i] += np.bincount(ids, weights=reward[i], minlength=len(rows))
        measures = np.stack((out[..., 1], out[..., 2], out[..., 6],
                             out[..., 6] == 0, out[..., 11], reward, out[..., 7]), axis=-1)
        totals += measures.reshape(2, -1, 2, 2, 7).sum(axis=(1, 3), dtype=np.float64)
    print("Vehicles with higher reward", int((by_tank[1] > by_tank[0]).sum()), len(rows))
    print("Macro reward", (by_tank/counts).mean(axis=1))
    for label, results in (("all", totals.mean(axis=1)), ("open", totals[:, 0]),
                           ("cover", totals[:, 1])):
        for name, row in zip(("fleet", "v2"), results/524288):
            print(label, name, "win %.4f loss %.4f dmg %.3f zero %.4f idle %.3f score %.5f hidden %.4f"
                  % tuple(row))


def compare(arena, name, rows):
    arena.set_tanks([r[2] for r in rows])
    old = previous()
    new = json.loads(OUTPUT.read_text())["weights"]
    print(name, len(rows), "vehicles", flush=True)
    for label, seed in (("all", 51820715), ("open", 12500281), ("cover", 87120009)):
        out = arena.play([old, new, old], [-1, -1, 4], 65536, seed, [old])
        if label != "all":
            out = out[:, np.arange(65536)//2 % 2 == int(label == "cover")]
        for policy, a in zip(("old", "new", "14deg"), out):
            reward, win, loss, blocks, hits, shots, dmg, hidden = a.mean(axis=0, dtype=np.float64)
            print(label, policy, "base_reward %.4f win %.2f loss %.2f block %.2f damage %.1f hidden %.2f"
                  % (reward, win*100, loss*100, 100*blocks/hits, dmg, 100*hidden))


def audit(arena, rows):
    """Repeat the final paired comparison on 16 disjoint seed batches."""
    arena.set_tanks([row[2] for row in rows])
    old = previous()
    new = json.loads(OUTPUT.read_text())["weights"]
    totals = np.zeros((2, 2, 8))
    for seed in np.random.default_rng(7441).integers(1, 2**31, 16):
        data = arena.play([old, new], [-1, -1], 65536, int(seed), [old])
        # CUDA groups adjacent pairs by cover availability.
        totals += data.reshape(2, -1, 2, 2, 8).sum(axis=(1, 3), dtype=np.float64)
    for label, totals_by_policy, n in (
            ("all", totals.sum(axis=1), 1048576),
            ("open", totals[:, 0], 524288), ("cover", totals[:, 1], 524288)):
        for policy, a in zip(("old", "new"), totals_by_policy):
            print(label, policy, "win %.3f loss %.3f block %.3f damage %.2f hidden %.2f"
                  % (100*a[1]/n, 100*a[2]/n, 100*a[3]/a[4], a[6]/n, 100*a[7]/n))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--train", type=int, default=0)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    training, unseen = split(args.root)
    arena = Arena(args.root)
    try:
        arena.set_tanks([row[2] for row in training])
        accepted = train(arena, args.train) if args.train else CANDIDATE.exists()
        if accepted:
            audit_reward(arena, unseen)
        else:
            audit(arena, unseen)
            compare(arena, "held out", unseen)
            compare(arena, "training fleet, fresh scenarios", training)
    finally:
        check(cu.cuCtxDestroy(arena.ctx))
