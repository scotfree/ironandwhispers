"""What the notebook draws has to be what the network does."""

import random

import numpy as np

from sim.config import load_scenario
from sim.engine import new_game

from . import inside, karpathy_numpy as KN
from .encoding import vocabulary
from .policy import new_config

RULES = load_scenario("baseline", counterforce=True, location_value=True)


def test_the_trace_gives_the_networks_own_logits_and_real_attention():
    config = new_config(RULES, n_embd=16, n_head=4, n_layer=2, seed=2, encoding="pair")
    tokens = vocabulary(RULES, "pair").prompt(new_game(RULES, random.Random(0)), 3)
    seen = inside.trace(config, inside.weights_of(config, KN.get_weights(config)), tokens)
    assert np.allclose(seen["logits"], KN.gpt_sequence(config, tokens).data)
    assert np.allclose(seen["attention"].sum(axis=-1), 1)
    assert np.allclose(inside.lens(inside.weights_of(config, KN.get_weights(config)), seen["stream"])[-1],
                       seen["logits"])


def test_the_map_has_seventeen_roads():
    assert inside.adjacency(RULES).sum() == 34
