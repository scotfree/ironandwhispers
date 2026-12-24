"""The GPTs' view of the board when resolved towns can be retaken."""

from __future__ import annotations

import random

from sim.bots import EMPIRE_BOTS, INSURGENCY_BOTS
from sim.config import load_scenario
from sim.engine import (Card, Side, apply_empire_turn, apply_insurgency_turn, new_game,
                        play_game, prepare_turn)

from . import corpus, empire_t3_corpus
from .empire_t3_encoding import vocabulary as empire_vocabulary
from .empire_t3_policy import GptEmpireT3Policy
from .encoding import vocabulary as rebel_vocabulary
from .policy import GptPolicy

RULES = load_scenario("baseline", counterforce=True, location_value=True)


def test_a_resolved_town_still_shows_who_holds_it_and_what_stands_there():
    st = new_game(RULES, random.Random(0))
    town = st.towns["everlan"]
    for vocab in (rebel_vocabulary(RULES), empire_vocabulary(RULES)):
        seen = set()
        for holder in (None, Side.EMPIRE, Side.INSURGENCY):
            for cards in range(6):
                for troops in range(4):
                    town.winner, town.resolved = holder, holder is not None
                    town.troops = troops
                    town.pile = [Card(i, "influence1", 1) for i in range(cards)]
                    seen.add(vocab.town_token(st, "everlan"))
        assert len(seen) == 72
        assert max(seen) < vocab.action_base


def test_the_empires_token_cannot_tell_an_agent_from_a_decoy():
    st = new_game(RULES, random.Random(0))
    vocab = empire_vocabulary(RULES)
    st.towns["everlan"].pile = [Card(1, "influence1", 1)]
    real = vocab.town_token(st, "everlan")
    st.towns["everlan"].pile = [Card(1, "influence0", 0)]
    assert vocab.town_token(st, "everlan") == real


def test_the_old_vocabularies_are_unchanged_without_the_rule():
    plain = load_scenario("baseline", location_value=True)
    assert (rebel_vocabulary(plain).size, empire_vocabulary(plain).size) == (37, 32)


def test_the_policies_play_whole_games_legally():
    for seed in range(5):
        rng = random.Random(seed)
        state = play_game(RULES, GptEmpireT3Policy.build(RULES, rng=rng),
                          GptPolicy.build(RULES, rng=rng), rng)
        assert state.game_over


def test_every_teacher_choice_is_one_the_policy_could_have_made():
    docs = corpus.collect(RULES, 20, 0, "mistforce", ("monoforce", "monoloc"))
    docs += empire_t3_corpus.collect(RULES, 20, 0, "monoforce", ("mistforce", "mist2"))
    for doc in docs:
        for step in doc["steps"]:
            assert step["target"] in step["legal"]
