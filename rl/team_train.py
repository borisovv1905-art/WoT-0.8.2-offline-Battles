"""Train team tactics on sampled Himmelsdorf roads."""
import argparse
import json
from pathlib import Path
import numpy as np
from gpu import CudaKernel, HERE, check, cu
from vehicles import ROOT, fleet

MODEL = HERE / 'team.json'
RUSH = json.loads((HERE / 'team_rush.json').read_text())['weights']
LANES = ('rail_west', 'station_street', 'center_square', 'banana', 'hill')
N = 96
TRAIN = ('ussr:IS-3', 'usa:T32', 'ussr:T-44', 'usa:Pershing',
         'france:AMX_13_90', 'usa:T71')
TEST = ('germany:PzVIB_Tiger_II', 'germany:Lowe', 'germany:Panther_II',
        'china:Ch01_Type59', 'usa:M24_Chaffee', 'france:AMX_13_75')


def roads():
    graph = json.loads((HERE.parent/'offhangar/navgraphs/04_himmelsdorf.json').read_text())
    lengths, paths = [], []
    for side in ('1', '2'):
        routes = {route['id']: route for route in graph['routes'][side]}
        for lane in LANES:
            xy = np.array(routes[lane]['waypoints'])[:, :2]
            steps = np.linalg.norm(np.diff(xy, axis=0), axis=1)
            arc = np.r_[0, steps.cumsum()]
            lengths.append(arc[-1])
            paths.append(np.stack([np.interp(np.linspace(0, arc[-1], N), arc, col)
                                   for col in xy.T], axis=1))
    # Approximate LOS. A cell with no links is treated as solid, not a
    # substitute for the engine's ray test. Only opposing roads are queried.
    points = np.concatenate(paths)
    width = graph['width']
    heights = np.array(graph['heights_mm'], dtype=float)/1000
    blocked = (np.array(graph['links']) == 0) | ~np.isfinite(heights)
    def cell(xy):
        ij = np.rint((xy-graph['origin'])/graph['cell_size']).astype(int)
        return ij[..., 1]*width + ij[..., 0]
    h = np.nan_to_num(heights[cell(points)]) + 1.8
    half = len(points)//2
    table = np.full((2*half, 2*half), -1, dtype='f4')
    for start in range(0, half, 16):
        rows = np.arange(start, start+16)
        dist = np.linalg.norm(points[rows, None]-points[None, half:], axis=-1)
        a, b = np.where(dist <= 400)
        left, right = rows[a], b+half
        u = np.linspace(.01, .99, 96)[None, :]
        idx = cell(points[left, None]*(1-u[..., None])+points[right, None]*u[..., None])
        line = h[left, None]*(1-u)+h[right, None]*u
        clear = ~np.any(blocked[idx] | (heights[idx] > line), axis=1)
        ok = clear | (dist[a,b] <= 12)
        table[left[ok], right[ok]] = dist[a[ok], b[ok]]
    table[half:, :half] = table[:half, half:].T
    return np.array(lengths, dtype='f4'), table


class Team(CudaKernel):
    def __init__(self, root, size=3):
        if size not in (3, 15):
            raise ValueError('Expected 3 or 15 tanks per side')
        self.size = size
        self.stats = {name: t for name, _, t in fleet(root)}
        self.lengths, self.los = roads()
        super().__init__('team.cu', 'team', [f'-DTEAM_SIZE={size}'.encode()])

    def play(self, population, batch, seed, pool=(), fixed=4, test=False, modes=None, capture=2):
        names = TEST if test else TRAIN
        vehicles = np.array([[self.stats[name][k] for k in
                              ('hp', 'forward', 'reload', 'alpha', 'front', 'near')]
                             for name in names], dtype='f4')
        n = len(population)
        weights = np.array([*population, *pool], dtype='f4')
        if weights.shape != (n+len(pool), 24) or fixed not in (0,1,2,3,4) or (fixed == 3 and not pool):
            raise ValueError('Bad team input')
        modes = np.array([-1]*n if modes is None else modes, dtype='i4')
        if modes.shape != (n,) or not n or batch <= 0 or batch % 2:
            raise ValueError('Expected paired scenarios')
        out = np.empty((n, batch, 9), dtype='f4')
        return self.run((vehicles, self.lengths, self.los, weights, modes, out),
                        (n, batch, seed, len(pool), fixed, capture), batch*n)


LARGE = HERE / 'team15.json'
CONTINUED = HERE / 'team_continued.json'


def continuation(seed, size=3):
    if size == 15:
        return HERE / f'team15_continued_{seed}.json'
    return CONTINUED if seed == 20261220 else HERE / f'team_continued_{seed}.json'


def train(sim, generations, resume=False, seed=20261220):
    rng = np.random.default_rng(20261219)
    mean, std = np.zeros(24), np.ones(24)
    rivals = [RUSH]
    if resume:
        parent = json.loads((LARGE if sim.size == 15 else MODEL).read_text())
        mean = np.array(parent['weights'])
        std.fill(.35)
        rng = np.random.default_rng(seed)
        rivals.append(mean.copy())
    if sim.size == 15:
        rivals.append(json.loads(MODEL.read_text())['weights'])
    snapshots = []
    best = -np.inf
    for g in range(1, generations+1):
        pop = rng.normal(mean, std, (64, 24))
        scores = sim.play(pop, 256 if sim.size == 15 else 1024, int(rng.integers(1, 2**31)), [*rivals, *snapshots])
        elite = pop[scores[:, :, 0].mean(axis=1).argsort()[-10:]]
        mean = .25*mean+.75*elite.mean(axis=0)
        std = np.maximum(.09, .4*std+.6*elite.std(axis=0))
        if g%10 == 0 or g == generations:
            snapshots = (snapshots+[mean.copy()])[-3:]
            val = sim.play([mean], 4096, 9485732, rivals)[0].mean(axis=0)
            if val[0] > best:
                best = val[0]
                champion = dict(generation=g, weights=mean.round(7).tolist(), steps=generations)
            print(g, 'validation', val[:5], flush=True)
    if resume:
        champion.update(seed=seed, parent_generation=parent['generation'], parent_steps=parent['steps'])
    output = continuation(seed, sim.size) if resume else (LARGE if sim.size == 15 else MODEL)
    champion.update(team_size=sim.size)
    output.write_text(json.dumps(champion)+'\n', encoding='ascii')


def compare(sim, run_seed=20261220):
    source = LARGE if sim.size == 15 else MODEL
    old, new = [json.loads(p.read_text())['weights']
                for p in (source, continuation(run_seed, sim.size))]
    for seed in (7149301, 42051873):
        rows = np.concatenate([sim.play([old, new], 8192, seed+i, [RUSH],
                                        fixed=i, test=True) for i in range(4)], axis=1)
        for label, results in zip(('parent', 'continued'), rows):
            print(seed, label, outcomes(results), results.mean(axis=0, dtype=float).round(5),
                  'silent', int((results[:, 4]==0).sum()))
    print('continued vs parent', outcomes(sim.play([new], 32768, 294273, [old],
                                                  fixed=3, test=True)[0]))


def evaluate(sim):
    policy = json.loads(MODEL.read_text())['weights']
    runs = []
    for fixed, opponent in enumerate(('spread','banana','random','rush')):
        result = sim.play([policy,policy,policy,RUSH,policy], 8192, 7149301+fixed, [RUSH], fixed=fixed, test=True,
                          modes=[0,1,2,-1,-1])
        runs.append(result)
        print(opponent, "team W/D/L", outcomes(result[-1]))
    combined = np.concatenate(runs, axis=1)
    print("policy W/D/L | mean damage, shooters, capture wins, first shot*, progress, focus shots")
    for name, matches in zip(('spread','banana','random','rush','team'), combined):
        print(name, outcomes(matches), np.round(matches[:, 3:].mean(axis=0, dtype=float), 3))
    for i, label in enumerate(("capture", "elimination")):
        subset = combined[-1].reshape(-1, 2, 2, 9)[:, i].reshape(-1, 9)
        print(label, outcomes(subset), "no shots", int((subset[:, 4]==0).sum()))
    return combined


def outcomes(matches):
    wins, losses = matches[:, 1:3].sum(axis=0).astype(int)
    return int(wins), int(len(matches)-wins-losses), int(losses)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--size', type=int, choices=(3, 15), default=3)
    parser.add_argument('--train', type=int, default=0)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--resume', action='store_true',
                        help='Start from the selected team size weights and save separately')
    parser.add_argument('--resume-seed', type=int, default=20261220)
    args = parser.parse_args()
    sim = Team(args.root, args.size)
    try:
        if args.train > 0:
            train(sim, args.train, args.resume, args.resume_seed)
        if args.resume:
            compare(sim, args.resume_seed)
        elif args.size == 15:
            parent, new = [json.loads(p.read_text())['weights'] for p in (MODEL, LARGE)]
            matches = np.concatenate([sim.play([parent, new], 4096, 851923+i, [RUSH],
                                      fixed=i, test=True) for i in range(4)], axis=1)
            for label, rows in zip(('3v3', '15v15'), matches):
                print(label, outcomes(rows), rows.mean(axis=0, dtype=float).round(4),
                      'silent', int((rows[:, 4]==0).sum()))
            print('15 vs 3', outcomes(sim.play([new], 16384, 922713, [parent], fixed=3, test=True)[0]))
        else:
            evaluate(sim)
    finally:
        check(cu.cuCtxDestroy(sim.ctx))
