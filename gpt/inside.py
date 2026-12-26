"""Looking inside the GPTs: attention, embeddings and what a change of the board does to them.

Used by `notebooks/gpt_inside.ipynb`. `trace` is `karpathy_numpy.gpt_sequence` for one
sequence on plain arrays, keeping what the original throws away: every head's attention, and
the running vector at each position after each layer. `test_inside.py` holds the two to the
same logits, so what is drawn is what plays.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np

from sim.engine import (Card, Side, apply_empire_turn, apply_insurgency_turn, new_game,
                        prepare_turn)

from . import karpathy_numpy as KN


def weights_of(config, vector) -> dict:
    """A flat weight vector as named matrices, without touching `config`'s own weights."""
    out, offset = {}, 0
    for name, p in config["state_dict"].items():
        n = p.data.size
        out[name] = np.asarray(vector[offset:offset + n], dtype=float).reshape(p.data.shape)
        offset += n
    return out


def trace(config, matrices: dict, tokens) -> dict:
    """One sequence through the network. attention: (layer, head, T, T); stream: (layer + 1, T, C)."""
    heads, size = config["n_head"], config["n_embd"] // config["n_head"]
    T = len(tokens)
    x = KN.rmsnorm(matrices["wte"][list(tokens)] + matrices["wpe"][:T])
    hidden = np.triu(np.full((T, T), KN.NEG), k=1)
    stream, attention = [x], []
    for li in range(config["n_layer"]):
        m = lambda name: matrices[f"layer{li}.{name}"].T
        h = KN.rmsnorm(x)
        split = lambda v: v.reshape(T, heads, size).transpose(1, 0, 2)
        q, k, v = (split(h @ m(f"attn_w{c}")) for c in "qkv")
        weights = KN.softmax(q @ k.transpose(0, 2, 1) / size ** 0.5 + hidden)
        attention.append(weights)
        x = x + (weights @ v).transpose(1, 0, 2).reshape(T, -1) @ m("attn_wo")
        x = x + np.maximum(KN.rmsnorm(x) @ m("mlp_fc1"), 0) @ m("mlp_fc2")
        stream.append(x)
    return {"attention": np.array(attention), "stream": np.array(stream),
            "logits": x @ matrices["lm_head"].T}


def lens(matrices: dict, stream: np.ndarray) -> np.ndarray:
    """The scores the network would give if it stopped after each layer."""
    return stream @ matrices["lm_head"].T


def positions(scenario, empire, rebels, games: int, seed: int = 0, keep: float = 0.4) -> dict:
    """Boards sampled from games, each with its own side to move: {"rebel": [...], "empire": [...]}."""
    out = {"rebel": [], "empire": []}
    pick = random.Random(seed)
    for g in range(games):
        state = new_game(scenario, random.Random(seed * 1009 + g))
        while True:
            prepare_turn(state)
            if state.game_over:
                break
            mine = state.to_move is Side.INSURGENCY
            if pick.random() < keep:
                out["rebel" if mine else "empire"].append(state.clone())
            if mine:
                apply_insurgency_turn(state, rebels.choose(state))
            else:
                apply_empire_turn(state, empire.choose(state))
    return out


def town_positions(vocab) -> list[list[int]]:
    """The sequence positions that describe each town, in map order."""
    n = len(vocab.town_ids)
    width = 2 if hasattr(vocab, "COUNT_BINS") else 1
    return [[1 + i * width + j for j in range(width)] for i in range(n)]


def adjacency(scenario) -> np.ndarray:
    ids = [t.id for t in scenario.map.towns]
    out = np.zeros((len(ids), len(ids)))
    for a, near in scenario.map.neighbors.items():
        for b in near:
            out[ids.index(a), ids.index(b)] = 1
    return out


def influence(choice, ids, states) -> np.ndarray:
    """[X, Y]: how much the choice at Y changes when one troop is added at X.

    `choice(state)` gives one number per location: a model's probabilities, or
    how many cards a bot put there. The size of each change is averaged, not the
    change itself: a troop next door is a threat on one board and a target on
    another, and signed changes cancel until the map disappears.
    """
    total = np.zeros((len(ids), len(ids)))
    for state in states:
        before = choice(state)
        for i, town_id in enumerate(ids):
            state.towns[town_id].troops += 1
            total[i] += np.abs(choice(state) - before)
            state.towns[town_id].troops -= 1
    return total / len(states)


def near_over_far(matrix: np.ndarray, near: np.ndarray) -> float:
    """The mean between neighbours over the mean between the rest: 1 is no map at all."""
    off = ~np.eye(len(near), dtype=bool)
    return float(matrix[(near == 1) & off].mean() / matrix[(near == 0) & off].mean())


def load_history(path) -> dict:
    with np.load(Path(path), allow_pickle=False) as data:
        return {k: data[k] for k in data.files}


def evaluations(path) -> list[dict]:
    rows = [json.loads(line) for line in Path(path).read_text().splitlines()]
    return [r for r in rows if r["phase"] == "eval"]
