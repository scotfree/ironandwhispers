"""Flat-weight helpers for models built on the scalar `karpathy.py`.

The Empire experiment (`empire.py`, `notebooks/gpt_empire.ipynb`) still runs on
the original scalar GPT; these used to live in `policy.py`, which the rebel side
has since moved onto `karpathy_numpy`.
"""

from __future__ import annotations


def params(config) -> list:
    return [p for mat in config['state_dict'].values() for row in mat for p in row]


def get_weights(config) -> list[float]:
    return [p.data for p in params(config)]


def set_weights(config, weights: list[float]) -> None:
    for p, w in zip(params(config), weights):
        p.data = w


def take_grads(config) -> list[float]:
    """Read the accumulated gradients and clear them."""
    out = []
    for p in params(config):
        out.append(p.grad)
        p.grad = 0
    return out
