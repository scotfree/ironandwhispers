"""The rebel GPT on karpathy_numpy: legal play, and training that computes what play sampled."""

import random
from pathlib import Path

import numpy as np
import pytest

from sim.config import load_scenario
from sim.engine import Card, Side, new_game, play_game
from sim.bots import MonoLocEmpire

from gpt import karpathy_numpy as KN
from gpt.corpus import collect
from gpt.encoding import vocabulary
from gpt.policy import GptPolicy, load_checkpoint, new_config
from gpt.train import clone_loss, document_logp, play_episode, reinforce_loss

RUNS = Path(__file__).resolve().parent / "runs"


@pytest.fixture(scope="module")
def scenario():
    return load_scenario("baseline", location_value=True)


def test_a_pile_of_decoys_is_never_offered_as_a_resolution(scenario):
    state = new_game(scenario, random.Random(0))
    vocab = vocabulary(scenario)
    decoys, real = state.towns[vocab.town_ids[5]], state.towns[vocab.town_ids[6]]
    decoys.pile = [Card(uid=900, type_id="influence0", presence=0)] * 2
    real.pile = [Card(uid=901, type_id="influence0", presence=0),
                 Card(uid=902, type_id="influence1", presence=1)]
    legal = vocab.legal_resolutions(state)
    assert vocab.action_id(decoys.id) not in legal
    assert vocab.action_id(real.id) in legal
    assert vocab.skip in legal


@pytest.mark.parametrize("greedy", [False, True])
def test_an_untrained_policy_plays_whole_legal_games(scenario, greedy):
    """apply_insurgency_turn raises on anything illegal, so finishing is the test."""
    for seed in range(5):
        rng = random.Random(seed)
        policy = GptPolicy.build(scenario, rng=rng, greedy=greedy)
        state = play_game(scenario, MonoLocEmpire(rng), policy, rng)
        assert state.game_over


def test_recomputed_logp_is_what_play_sampled_from(scenario):
    """Training scores documents in one batched pass; it must agree with the
    incremental forward the policy sampled from, decision by decision."""
    config = new_config(scenario, seed=3)
    rng = random.Random(1)
    policy = GptPolicy.build(scenario, config=config, rng=rng, record=True)
    seen = []
    act = policy._act
    def spy(logits, legal):
        token = act(logits, legal)
        seen.append(np.log(KN.softmax(logits[legal])[legal.index(token)]))
        return token
    policy._act = spy
    play_game(scenario, MonoLocEmpire(rng), policy, rng)

    logp, _, _, _ = document_logp(config, policy.documents)
    np.testing.assert_allclose(logp.data, seen, rtol=1e-9, atol=1e-12)


def test_cloning_lowers_the_loss(scenario):
    documents = collect(scenario, games=20, seed=0)
    config = new_config(scenario, seed=0)
    adam = KN.Adam(KN.get_weights(config).size, learning_rate=0.01)
    first = None
    for _ in range(30):
        KN.zero_grads(config)
        loss, _, _ = clone_loss(config, documents)
        loss.backward()
        first = first if first is not None else float(loss.data)
        KN.set_weights(config, adam.step(KN.get_weights(config), KN.get_grads(config)))
    assert float(clone_loss(config, documents)[0].data) < first - 0.1


def test_no_advantage_means_no_policy_gradient(scenario):
    config = new_config(scenario, seed=0)
    rng = random.Random(2)
    episode = play_episode(config, scenario, vocabulary(scenario), MonoLocEmpire, rng)
    episode["rewards"] = [0.0] * len(episode["rewards"])
    KN.zero_grads(config)
    loss, _ = reinforce_loss(config, [episode], baseline=0.0, scale=1.0, gamma=1.0, entropy_beta=0.0)
    loss.backward()
    assert np.allclose(KN.get_grads(config), 0.0)


def test_a_positive_advantage_makes_the_chosen_moves_likelier(scenario):
    config = new_config(scenario, seed=0)
    rng = random.Random(4)
    episode = play_episode(config, scenario, vocabulary(scenario), MonoLocEmpire, rng)
    episode["rewards"] = [1.0] * len(episode["rewards"])
    before = document_logp(config, episode["documents"])[0].data.sum()
    KN.zero_grads(config)
    loss, _ = reinforce_loss(config, [episode], baseline=0.0, scale=1.0, gamma=1.0, entropy_beta=0.0)
    loss.backward()
    KN.set_weights(config, KN.get_weights(config) - 0.05 * KN.get_grads(config))
    assert document_logp(config, episode["documents"])[0].data.sum() > before


@pytest.mark.skipif(not (RUNS / "lowlr" / "best.json").exists(),
                    reason="September's weights are local-only")
def test_septembers_weights_load_and_play_under_todays_rules(scenario):
    ck = load_checkpoint(RUNS / "lowlr" / "best.json")
    config = new_config(scenario, **ck["model"])
    KN.set_weights(config, ck["weights"])
    for seed in range(5):
        rng = random.Random(seed)
        policy = GptPolicy.build(scenario, config=config, rng=rng, greedy=True)
        assert play_game(scenario, MonoLocEmpire(rng), policy, rng).game_over
