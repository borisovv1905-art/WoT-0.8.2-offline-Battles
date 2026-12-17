"""Toy AP duels. Both tanks shoot simultaneously once per reload."""
import math
import random

ANGLES = (0, 15, 25, 35)
RATIOS = (0.25, 0.4, 0.55, 0.7, 0.85)
ALPHA = 390
HP = 1500


def resistance(ratio, pike, angle):
    # Units of effective frontal thickness. Aim at the weaker exposed plate.
    rad = math.radians(angle)
    slope = math.radians(30 if pike else 0)
    front = math.cos(slope) / math.cos(rad - slope)
    side = ratio / max(0.001, math.sin(rad))
    return min(front, side)


def shot(hp, armor, penetration, hit):
    if not hit or hp <= 0:
        return 0, 0
    if penetration <= armor:
        return 0, ALPHA
    return min(ALPHA, hp), 0


def reward(dealt, taken, blocked, previous_blocks, result):
    # Only two blocked shells earn a bonus. A draw should beat a loss.
    bonus = 0.06 * blocked / ALPHA if previous_blocks < 2 else 0
    return result + 0.35 * (dealt - taken) / HP + bonus - 0.004


class Duel:
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def reset(self, index=None, enemy_angle=None):
        r = self.rng
        self.index = r.randrange(10) if index is None else index
        self.ratio = RATIOS[self.index % 5]
        self.pike = self.index >= 5
        self.enemy_angle = r.choice(ANGLES) if enemy_angle is None else enemy_angle
        self.hp = self.enemy = HP
        self.round = self.blocks = self.hits = 0
        return self.index

    def step(self, angle):
        r = self.rng
        def fire(hp, facing):
            return shot(hp, resistance(self.ratio, self.pike, facing),
                        r.uniform(0.78, 1.34), r.random() < 0.88)
        dealt, _ = fire(self.enemy, self.enemy_angle)
        taken, blocked = fire(self.hp, angle)
        self.hp -= taken
        self.enemy -= dealt
        self.round += 1
        done = min(self.hp, self.enemy) == 0 or self.round >= 18
        result = int(self.enemy == 0) - int(self.hp == 0)
        score = reward(dealt, taken, blocked, self.blocks, result)
        self.blocks += int(blocked > 0)
        self.hits += int(blocked + taken > 0)
        return score, done, result
