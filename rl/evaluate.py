"""Paired duels on held-out seeds against uniformly sampled fixed stances."""
import json
from pathlib import Path
from duel import ANGLES, RATIOS, Duel, resistance

policy = json.loads((Path(__file__).resolve().parents[1] /
                     "server/armor_policy.json").read_text())["angles"]
oracle = [max(ANGLES, key=lambda a: resistance(RATIOS[i % 5], i >= 5, a))
          for i in range(10)]
for name, angles in [("front", [0]*10), ("fixed25", [25]*10),
                     ("PPO", policy), ("geometry", oracle)]:
    wins = losses = blocks = hits = 0
    for i in range(10000):
        game = Duel(100000 + i)
        k = game.reset(i % 10)
        done = False
        while not done:
            _, done, outcome = game.step(angles[k])
        wins += outcome > 0
        losses += outcome < 0
        blocks += game.blocks
        hits += game.hits
    print(name, "W/D/L", wins, 10000-wins-losses, losses,
          "blocked %.2f%%" % (100*blocks/hits), angles)
