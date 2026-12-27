"""The Empire chooser on karpathy_numpy, and self-play's two-sided episodes."""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np
import pytest

from sim.bots import Mist2Insurgency, MonoLocEmpire
from sim.config import load_scenario
from sim.engine import Side, play_game

from . import karpathy_numpy as KN
from . import selfplay
from .empire import SteeredMonoLoc, vocabulary
from .empire_policy import EmpireChooser, new_config
from .policy import new_config as rebel_new_config
from .train import document_logp, reinforce_loss

SC = load_scenario("baseline", location_value=True)


@pytest.fixture(scope="module")
def worker():
    """The self-play worker state, built in-process."""
    selfplay.worker_init("baseline", {"location_value": True},
                         dict(n_embd=8, n_head=2, n_layer=1, seed=0),
                         dict(n_embd=8, n_head=2, n_layer=1, seed=0))
    return selfplay._W


def gpt_empire_game(seed, config, greedy=False):
    rng = random.Random(seed)
    chooser = EmpireChooser(config, vocabulary(SC), rng=random.Random(seed + 1),
                            greedy=greedy, record=True)
    state = play_game(SC, SteeredMonoLoc(chooser, rng), Mist2Insurgency(rng), rng)
    return state, chooser


def test_teacher_chooser_plays_exactly_monoloc():
    for seed in range(5):
        plain = play_game(SC, MonoLocEmpire(random.Random(seed)), Mist2Insurgency(random.Random(seed)),
                          random.Random(seed))
        rng = random.Random(seed)
        chooser = EmpireChooser(None, vocabulary(SC), record=True, teacher=True)
        steered = play_game(SC, SteeredMonoLoc(chooser, rng), Mist2Insurgency(rng), rng)
        assert steered.log == plain.log
        assert chooser.documents


class Counting(SteeredMonoLoc):
    turns = 0

    def choose(self, state):
        self.turns += 1
        return super().choose(state)


def test_one_document_per_empire_turn_and_each_fits_the_block():
    vocab = vocabulary(SC)
    for seed in range(5):
        rng = random.Random(seed)
        chooser = EmpireChooser(new_config(SC), vocab, rng=random.Random(seed), record=True)
        bot = Counting(chooser, rng)
        play_game(SC, bot, Mist2Insurgency(rng), rng)
        assert len(chooser.documents) == bot.turns
        for doc in chooser.documents:
            assert len(doc["prompt"]) + len(doc["steps"]) - 1 <= vocab.block_size
            for step in doc["steps"]:
                assert step["target"] in step["legal"]


def test_recomputed_logp_matches_what_was_sampled():
    config = new_config(SC, seed=7)
    _, chooser = gpt_empire_game(11, config)
    docs = [d for d in chooser.documents if d["steps"]]
    logp, _, owner, _ = document_logp(config, docs)

    # the same numbers, one decision at a time through the incremental pass
    expected = []
    for doc in docs:
        keys, values = [[]], [[]]
        for pos, token in enumerate(doc["prompt"]):
            logits = KN.gpt(config, token, pos, keys, values)
        pos = len(doc["prompt"])
        for i, step in enumerate(doc["steps"]):
            if i:
                logits = KN.gpt(config, doc["steps"][i - 1]["target"], pos, keys, values)
                pos += 1
            probs = KN.softmax(logits[step["legal"]])
            expected.append(np.log(probs[step["legal"].index(step["target"])]))
    assert np.allclose(logp.data, expected, atol=1e-9)


def test_rewards_are_zero_sum_and_add_up_to_the_final_margin(worker):
    rebel_w = KN.get_weights(rebel_new_config(SC, seed=1))
    empire_w = KN.get_weights(new_config(SC, seed=2))
    for seed in range(6):
        game = selfplay.play_match(rebel_w, empire_w, random.Random(seed), record=True)
        r, e = game["rebel"]["rewards"], game["empire"]["rewards"]
        assert len(r) == len(game["rebel"]["documents"])
        assert len(e) == len(game["empire"]["documents"])
        assert sum(r) == pytest.approx(game["final"])
        assert sum(e) == pytest.approx(-game["final"])


def test_self_play_games_are_legal_for_both_sides_and_every_mix(worker):
    rebel_w = KN.get_weights(rebel_new_config(SC, seed=1))
    empire_w = KN.get_weights(new_config(SC, seed=2))
    for spec in [(rebel_w, empire_w), (rebel_w, "monoloc"), ("mist2", empire_w)]:
        for greedy in (False, True):
            game = selfplay.play_match(*spec, random.Random(5), greedy=greedy, record=True)
            assert game["rounds"] > 0


def test_both_sides_train_from_one_batch(worker):
    rebel_w = KN.get_weights(rebel_new_config(SC, seed=1))
    empire_w = KN.get_weights(new_config(SC, seed=2))
    games = selfplay.play_task((0, [("R~E", rebel_w, empire_w, True, True)] * 3))
    for side, config in (("rebel", rebel_new_config(SC, seed=1)), ("empire", new_config(SC, seed=2))):
        KN.zero_grads(config)
        loss, _ = reinforce_loss(config, [g[side] for g in games], 0.0, 1.0, 1.0, 0.01)
        loss.backward()
        assert np.abs(KN.get_grads(config)).sum() > 0


def test_cloning_the_empire_lowers_the_loss():
    from .train import clone_loss
    vocab = vocabulary(SC)
    docs = []
    for seed in range(20):
        rng = random.Random(seed)
        chooser = EmpireChooser(None, vocab, record=True, teacher=True)
        play_game(SC, SteeredMonoLoc(chooser, rng), Mist2Insurgency(rng), rng)
        docs += [d for d in chooser.documents if any(len(s["legal"]) > 1 for s in d["steps"])]
    config = new_config(SC)
    adam = KN.Adam(KN.get_weights(config).size, learning_rate=0.01)
    first = None
    for _ in range(30):
        KN.zero_grads(config)
        loss, _, _ = clone_loss(config, docs)
        loss.backward()
        first = first if first is not None else float(loss.data)
        KN.set_weights(config, adam.step(KN.get_weights(config), KN.get_grads(config)))
    assert float(loss.data) < first


# -- the claiming Empire --------------------------------------------------------

from .empire_policy import MAX_CLAIMS, ClaimingMonoLoc
from .empire_policy import vocabulary as claim_vocabulary


class Scripted:
    """Always the first real option: gambles where it can, claims until it cannot."""

    def __init__(self):
        self.gambles = self.claims = self.repeats = 0

    def begin(self, state):
        self.board, self.claimed = state, []

    def resolve(self, options, default):
        pick = options[-1] if len(options) > 1 else None
        if pick is not None and not ClaimingMonoLoc._certain(self.board, self.board.towns[pick]):
            self.gambles += 1
        return pick

    def claim(self, options, default):
        pick = options[1] if len(options) > 1 else None
        if pick is not None:
            self.claims += 1
            self.repeats += pick in self.claimed
            self.claimed.append(pick)
        return pick

    def army(self, options, default):
        return default


def test_claiming_teacher_plays_like_monoloc():
    same = 0
    for seed in range(20):
        plain = play_game(SC, MonoLocEmpire(random.Random(seed)), Mist2Insurgency(random.Random(seed)),
                          random.Random(seed))
        rng = random.Random(seed)
        chooser = EmpireChooser(None, claim_vocabulary(SC), record=True, teacher=True)
        steered = play_game(SC, ClaimingMonoLoc(chooser, rng), Mist2Insurgency(rng), rng)
        same += steered.log == plain.log
    # only the cap of MAX_CLAIMS claims a turn may tell them apart
    assert same >= 18


def test_gambles_and_uncertain_and_repeated_claims_play_legally():
    totals = Scripted()
    for seed in range(30):
        rng = random.Random(seed)
        scripted = Scripted()
        play_game(SC, ClaimingMonoLoc(scripted, rng), Mist2Insurgency(rng), rng)  # raises if illegal
        totals.gambles += scripted.gambles
        totals.claims += scripted.claims
        totals.repeats += scripted.repeats
    assert totals.gambles > 0 and totals.claims > 0 and totals.repeats > 0


def test_claiming_documents_fit_the_block_and_line_up_with_turns():
    vocab = claim_vocabulary(SC)
    for seed in range(5):
        rng = random.Random(seed)
        chooser = EmpireChooser(new_config(SC), vocab, rng=random.Random(seed), record=True)

        class CountingClaims(ClaimingMonoLoc):
            turns = 0

            def choose(self, state):
                self.turns += 1
                return super().choose(state)

        bot = CountingClaims(chooser, rng)
        play_game(SC, bot, Mist2Insurgency(rng), rng)
        assert len(chooser.documents) == bot.turns
        for doc in chooser.documents:
            assert len(doc["prompt"]) + len(doc["steps"]) - 1 <= vocab.block_size
            claims = len(doc["steps"]) - 2
            assert claims <= MAX_CLAIMS


def test_the_exploration_bonus_is_counted_from_the_start_of_the_run():
    """A resumed side used to be past its 400 steps already, and got none."""
    from types import SimpleNamespace
    from .selfplay import exploration
    args = SimpleNamespace(entropy=0.02, entropy_floor=0.003, entropy_until=0.5)
    assert exploration(args, 0.0) == 0.02
    assert abs(exploration(args, 0.25) - 0.0115) < 1e-12
    assert exploration(args, 0.5) == exploration(args, 1.0) == 0.003


def test_older_gpts_play_as_themselves_and_are_never_trained(monkeypatch):
    """An opponent from an earlier run has its own size and encoding, not the learner's."""
    from .empire_t3_encoding import vocabulary as t3_vocabulary
    from .empire_t3_policy import GptEmpireT3Policy, new_config as t3_config
    from .encoding import vocabulary as rebel_vocabulary
    from .policy import GptPolicy, load_checkpoint
    monkeypatch.setattr(selfplay, "_W", {})
    saved = Path(selfplay.__file__).parent / "checkpoints"
    rules = {"location_value": True, "counterforce": True, "final_settling": False}
    scenario = load_scenario("baseline", **rules)
    now, before = load_checkpoint(saved / "cf6-rebel.json"), load_checkpoint(saved / "cf4-rebel.json")
    empire = load_checkpoint(saved / "cf4-empire.json")
    assert now["model"] != before["model"]
    selfplay.worker_init("baseline", rules, now["model"], empire["model"], "t3fit")
    old_rebel, old_empire = f"@{saved / 'cf4-rebel.json'}", f"@{saved / 'cf4-empire.json'}"

    r_config, e_config = rebel_new_config(scenario, **before["model"]), t3_config(scenario, **empire["model"])
    KN.set_weights(r_config, np.array(before["weights"])); KN.set_weights(e_config, np.array(empire["weights"]))
    for seed in range(4):
        direct = play_game(scenario,
                           GptEmpireT3Policy(config=e_config, vocab=t3_vocabulary(scenario), greedy=True, fit_builds=True),
                           GptPolicy(config=r_config, vocab=rebel_vocabulary(scenario), hand_size=3, greedy=True),
                           random.Random(seed))
        game = selfplay.play_match(old_rebel, old_empire, random.Random(seed), greedy=True, record=True)
        assert game["final"] == direct.scores[Side.INSURGENCY] - direct.scores[Side.EMPIRE]
        assert game["rounds"] == direct.round_number
        assert "rebel" not in game and "empire" not in game

    class Learner:
        def __init__(self, checkpoint):
            self.weights = np.array(checkpoint["weights"]); self.snapshots = [self.weights]
    matches = selfplay.schedule(Learner(now), Learner(empire), 32, random.Random(0),
                                old_empires=[old_empire], old_rebels=[old_rebel])
    ours = [m for m in matches if ".old" in m[0]]
    assert len(ours) == 8
    for game in selfplay.play_task((0, ours[:2])):
        assert ("rebel" in game) == (game["label"] == "R~E.old")
        assert ("empire" in game) == (game["label"] == "R.old~E")


def test_the_best_version_is_judged_on_its_worse_result():
    from gpt.selfplay import standing
    at = lambda **m: {k.replace("_", " "): {"margin": v} for k, v in m.items()}
    slid = at(**{"mistforce_vs_E": -0.9, "R.old_vs_E": -4.3})
    sound = at(**{"mistforce_vs_E": -2.6, "R.old_vs_E": -3.0})
    lopsided = at(**{"mistforce_vs_E": -3.4, "R.old_vs_E": -0.1})
    assert max((slid, sound, lopsided), key=lambda s: standing(s, "empire", "mistforce")) is sound
    assert standing(at(R_vs_monoforce=5.0, **{"R_vs_E.old": 2.0}), "rebel", "monoforce") == 2.0
    assert standing(at(R_vs_monoforce=5.0), "rebel", "monoforce") == 5.0
