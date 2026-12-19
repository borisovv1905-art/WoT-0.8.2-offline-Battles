"""CUDA population training for the experimental two-tank arena."""
import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import time

import numpy as np
from cuda.bindings import driver as cu, nvrtc
from vehicles import profiles, ROOT

HERE = Path(__file__).resolve().parent
MODEL = HERE / "duelist.json"
if os.name == 'nt':
    folder = Path(sys.prefix) / 'Lib/site-packages/nvidia/cuda_nvrtc/bin'
    dll_dir = os.add_dll_directory(str(folder))
    builtins_dll = ctypes.WinDLL(str(folder / 'nvrtc-builtins64_128.dll'))
    library = ctypes.WinDLL(str(folder / 'nvrtc64_120_0.dll'))


def check(status):
    if status[0].value != 0:
        raise RuntimeError(status[0])
    return status[1] if len(status) > 1 else None


class CudaKernel:
    def __init__(self, source, entry, options=()):
        check(cu.cuInit(0))
        device = check(cu.cuDeviceGet(0))
        print(check(cu.cuDeviceGetName(128, device)).split(b'\0')[0].decode(), flush=True)
        self.ctx = check(cu.cuCtxCreate(0, device))
        src = (HERE / source).read_text(encoding='utf-8-sig').encode()
        program = check(nvrtc.nvrtcCreateProgram(src, source.encode(), 0, [], []))
        opts = [b'--gpu-architecture=compute_86', b'--use_fast_math', *options]
        status = nvrtc.nvrtcCompileProgram(program, len(opts), opts)
        if status[0].value:
            log = bytes(check(nvrtc.nvrtcGetProgramLogSize(program)))
            nvrtc.nvrtcGetProgramLog(program, log)
            raise RuntimeError(log.decode())
        ptx = bytes(check(nvrtc.nvrtcGetPTXSize(program)))
        check(nvrtc.nvrtcGetPTX(program, ptx))
        check(nvrtc.nvrtcDestroyProgram(program))
        self.module = check(cu.cuModuleLoadData(np.frombuffer(ptx, dtype='u1').ctypes.data))
        self.kernel = check(cu.cuModuleGetFunction(self.module, entry.encode()))

    def run(self, arrays, params, threads):
        out = arrays[-1]
        if threads <= 0 or any(not a.flags.c_contiguous for a in arrays):
            raise ValueError("Invalid kernel input")
        buffers = []
        try:
            for a in arrays:
                ptr = check(cu.cuMemAlloc(a.nbytes))
                buffers.append(ptr)
                if a is not out:
                    check(cu.cuMemcpyHtoD(ptr, a.ctypes.data, a.nbytes))
            args = [ctypes.c_uint64(int(p)) for p in buffers]
            args += [ctypes.c_uint32(n) for n in params]
            pointers = np.array([ctypes.addressof(a) for a in args], dtype=np.uintp)
            check(cu.cuLaunchKernel(self.kernel, (threads+127)//128, 1, 1,
                                    128, 1, 1, 0, 0, pointers.ctypes.data, 0))
            check(cu.cuMemcpyDtoH(out.ctypes.data, buffers[-1], out.nbytes))
            if not np.isfinite(out).all():
                raise ValueError("Nonfinite simulation output")
            return out
        finally:
            for ptr in buffers:
                check(cu.cuMemFree(ptr))


class Arena(CudaKernel):
    def __init__(self, root):
        super().__init__('arena.cu', 'duel')
        self.set_tanks(profiles(root))

    def set_tanks(self, rows):
        fields = "hp front side slope pike turn forward reverse reload alpha near far".split()
        self.tanks = np.asarray([[t[k] for k in fields] for t in rows], dtype='f4')
        if len(self.tanks) < 2 or not np.isfinite(self.tanks).all():
            raise ValueError('Bad vehicle data')

    def play(self, weights, modes, batch, seed, rivals=(), details=False):
        count = len(modes)
        ws = np.ascontiguousarray([*weights, *rivals], dtype='f4')
        if ws.shape == (count + len(rivals), 66):
            ws = np.pad(ws, ((0, 0), (0, 18)))
        if ws.shape != (count + len(rivals), 84) or batch < 1:
            raise ValueError("Invalid population dimensions")
        stride = 14 if details else 8
        out = np.empty((count, batch, stride), dtype='f4')
        arrays = (self.tanks, ws, np.array(modes, dtype='i4'), out)
        return self.run(arrays, (batch, count, seed, len(rivals), len(self.tanks), stride), count*batch)


def train(arena, generations):
    # Cross-entropy method. Use paired scenarios and a rolling opponent pool.
    rng = np.random.default_rng(42)
    mean = np.zeros(66)
    # Warm start one hidden unit with the reload/peek heuristic.
    mean[0], mean[2], mean[60] = .45, -3, 2
    std = np.full(66, .4)
    best = -np.inf
    pool = []
    start = time.monotonic()
    for g in range(generations):
        pop = rng.normal(mean, std, (128, 66))
        scores = arena.play(pop, [-1]*128, 1680, 5000+g, pool)[:, :, 0].mean(axis=1)
        elite = pop[scores.argsort()[-16:]]
        mean = .25*mean + .75*elite.mean(axis=0)
        std = np.maximum(.065, .4*std + .6*elite.std(axis=0))
        if (g+1) % 10 == 0 or g+1 == generations:
            pool = (pool+[mean.copy()])[-3:]
            val = arena.play([mean], [-1], 8192, 7654321)[0, :, 0].mean()
            if val > best:
                best = val
                champion = mean.copy()
                selected = g+1
            print(g+1, "mean reward", round(float(scores.mean()), 4),
                  "elapsed", round(time.monotonic()-start, 2), flush=True)
    MODEL.write_text(json.dumps(dict(generations=generations, selected=selected, weights=champion.round(7).tolist()))+'\n')


def evaluate(arena):
    weights = json.loads(MODEL.read_text())['weights']
    scores = arena.play([weights]*6, [0, 1, 2, 3, 4, -1], 12288, 491730528)
    for name, row in zip(['front', 'angle', 'peek', 'fixed19', 'fixed14', 'network'], scores):
        wins, losses, blocks, hits, shots, damage, hidden = row[:, 1:].sum(axis=0)
        print(name, "W/D/L", int(wins), int(len(row)-wins-losses), int(losses),
              "block %.2f%% shots %.2f damage %.1f hidden %.1f%%" %
              (100*blocks/max(hits, 1), shots/len(row), damage/len(row), 100*hidden/len(row)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--train', type=int, default=0)
    args = parser.parse_args()
    arena = Arena(args.root)
    try:
        if args.train > 0:
            train(arena, args.train)
        evaluate(arena)
    finally:
        check(cu.cuCtxDestroy(arena.ctx))
