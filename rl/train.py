"""Train offline, export deterministic policy for dependency-free LAN inference."""
import json
from pathlib import Path
import gymnasium as gym
import torch
from stable_baselines3 import PPO
from duel import ANGLES, RATIOS, Duel


class Arena(gym.Env):
    observation_space = gym.spaces.Discrete(10)
    action_space = gym.spaces.Discrete(len(ANGLES))

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        if seed is not None or not hasattr(self, "game"):
            self.game = Duel(seed)
        return self.game.reset(), {}

    def step(self, action):
        score, done, _ = self.game.step(ANGLES[int(action)])
        return self.game.index, score, done, False, {}


if __name__ == "__main__":
    torch.set_num_threads(1)
    model = PPO("MlpPolicy", Arena(), seed=42, device="cpu", n_steps=512,
                batch_size=128, n_epochs=5, learning_rate=0.003,
                policy_kwargs=dict(net_arch=[32, 32]), ent_coef=0.005)
    model.learn(total_timesteps=32768)
    angles = [ANGLES[int(model.predict(i, deterministic=True)[0])] for i in range(10)]
    print(angles)
    path = Path(__file__).resolve().parents[1] / "server" / "armor_policy.json"
    path.write_text(json.dumps(dict(ratios=RATIOS, angles=angles)) + "\n", encoding="ascii")
