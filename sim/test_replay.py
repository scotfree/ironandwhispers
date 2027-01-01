"""Tests for replaying real games from their BGA logs.

Every log in logs/ must replay: the simulator has to reach the same
resolutions, the same troops after every Empire turn, the same starvation marks
and the same final score as the server did. And on every turn a bot played, the
simulator's copy of that bot has to choose exactly what the PHP one chose —
parity on positions people actually reached, rather than on generated boards.

A new log that fails here is a finding, not a flaky test: the parser, the engine
or the port disagrees with the game that was played.

Run with:  sim/.venv/bin/python -m pytest sim -q
"""

from __future__ import annotations

import copy
import itertools
import json
from pathlib import Path

import pytest

from .engine import Side
from .replay import GPTS, ReplayMismatch, bot_turn, load, replay, same, shipped_weights

LOGS = sorted((Path(__file__).resolve().parent.parent / 'logs').glob('*.json'))


@pytest.mark.parametrize('path', LOGS, ids=lambda p: p.stem)
def test_every_log_replays_to_the_score_the_server_gave(path):
    result = load(path)
    assert result.final.game_over
    assert result.final.scores == result.logged_scores


# Which bot played, where it was not the default Glob2 / Mist2, for logs before
# 2026-12-28. Later ones say so themselves (`Decision.bot`) and need no entry.
BOTS = {
    # The rebel GPT with the weights of 882d0df. `gpt` means the weights in gpt/weights/ now, so
    # exporting new ones fails this entry: set it to None then, as the game was not played with them.
    '1014378': {'insurgency': 'gpt'},
    # Counterforce, against the `cf3` rebel GPT, which `cf8` replaced on 2026-12-28.
    '1026027': None,
    # The same table rules against `cf8`, the day it shipped: None once other weights do.
    '1025648': {'insurgency': 'gpt'},
    # A person's rebels against `cf7-empire-best`, the same day and the same warning.
    '1020258': {'empire': 'gpt'},
    '1027768': {'empire': 'gpt'},
}


def plays_like(decision, bots) -> bool:
    """Whether the named bot makes this turn, from the hand in some order.

    The rebel GPT reads its hand in order, and an Empire player's log never
    shows that order, only which cards went where.
    """
    names = bots.get('empire', 'glob2'), bots.get('insurgency', 'mist2')
    if decision.side is Side.EMPIRE or names[1] not in GPTS:
        return same(decision, decision.turn, bot_turn(decision, *names))

    def values(turn, hand):
        return {town: sorted(hand[i].presence for i in ids) for town, ids in turn.placements.items() if ids}

    logged = values(decision.turn, decision.before.hand)
    for hand in itertools.permutations(decision.before.hand):
        asked = copy.deepcopy(decision)
        asked.before.hand = list(hand)
        turn = bot_turn(asked, *names)
        if turn.resolve == decision.turn.resolve and values(turn, hand) == logged:
            return True
    return False


@pytest.mark.parametrize('path', LOGS, ids=lambda p: p.stem)
def test_a_bot_turn_in_a_real_game_is_what_the_simulator_bot_would_play(path):
    result = load(path)
    bot_turns = [d for d in result.decisions if d.by_bot]
    if not bot_turns:
        pytest.skip('two people played this one: no bot turn to compare')
    bots = BOTS.get(path.stem, {})
    if bots is None:
        pytest.skip('played against GPT weights that no longer ship')
    for decision in bot_turns:
        if decision.bot:
            bots = {decision.side.value: decision.bot['name']}
            if (decision.bot['name'] in GPTS and decision.bot['weights']
                    != shipped_weights(decision.side, decision.before.scenario, decision.bot['name'])):
                pytest.skip('played against GPT weights that no longer ship')
        assert plays_like(decision, bots), (
            f'R{decision.round} {decision.side.value}: the PHP bot and the simulator bot disagree')


def test_the_replay_still_recognises_a_bot():
    # Games between two people skip the comparison above, so a parser that
    # stopped recognising bot turns would skip every game rather than fail one.
    # Tables 974986 to 976296 were all played against a bot.
    assert any(d.by_bot for path in LOGS for d in load(path).decisions)


def test_a_log_that_disagrees_with_the_rules_is_caught():
    # Hand the first contested resolution to the other side. The replay has to
    # notice rather than quietly carry on with its own version of events.
    log = json.loads(LOGS[0].read_text())
    for packet in log['data']['logs']:
        for note in packet['data']:
            if note['type'] == 'townResolved' and note['args'].get('declaredBy'):
                note['args']['winner'] = Side(note['args']['winner']).other.value
                break
        else:
            continue
        break

    with pytest.raises(ReplayMismatch):
        replay(log)


def test_a_log_with_another_deck_is_replayed_with_that_deck():
    """`php tests/dump_log.php agpt agpt 2 counterforce mixed`; regenerate it with new GPT weights."""
    result = load(LOGS[0].parent.parent / 'tests' / 'fixtures' / 'mixed_deck_log.json')
    assert result.final.scenario.deck['influence3'] == 1
    placed = [d.before.hand[i].presence for d in result.decisions if d.side is Side.INSURGENCY
              for ids in d.turn.placements.values() for i in ids]
    assert max(placed) > 1
    for decision in result.decisions:
        assert decision.bot['weights'] == shipped_weights(decision.side, decision.before.scenario, 'agpt')
        assert plays_like(decision, {'empire': 'agpt', 'insurgency': 'agpt'}), f'R{decision.round} {decision.side.value}'


def test_both_sides_of_a_game_are_labelled_by_who_played_them():
    # 975612: a person played the rebels against the Empire bot.
    result = load(next(p for p in LOGS if p.stem == '975612'))
    sides = {(d.side, d.by_bot) for d in result.decisions}
    assert sides == {(Side.INSURGENCY, False), (Side.EMPIRE, True)}


@pytest.mark.parametrize('path', LOGS, ids=lambda p: p.stem)
def test_monolith_leaves_no_garrison_where_a_visible_pile_could_beat_it(path):
    """Every Empire position people reached, put to the Monolith.

    Glob2 fails this in 7 of the 17 positions in the first two logs, and four
    of those are the garrisons it actually lost in table 975612.
    """
    from .bots import GlobEmpire
    from .engine import apply_empire_turn

    for decision in load(path).decisions:
        if decision.side is not Side.EMPIRE:
            continue
        state = copy.deepcopy(decision.before)
        state.to_move = Side.EMPIRE
        apply_empire_turn(state, bot_turn(decision, empire='monolith'))
        exposed = [town.id for town in state.unresolved
                   if town.troops > 0
                   and town.troops * state.scenario.unit.presence
                   < GlobEmpire.worst_case(state, town)]
        assert not exposed, f'R{decision.round}: exposed {exposed}'


def test_a_whole_counterforce_game_from_the_php_replays():
    """tests/dump_log.php wrote it: MonoForce against the rebel GPT, seed 3, option 107 on.
    Regenerate it when the rules or either bot change on purpose."""
    result = load(LOGS[0].parent.parent / 'tests' / 'fixtures' / 'counterforce_log.json')
    assert result.final.scenario.counterforce and not result.final.scenario.final_settling
    assert result.final.stats["locations_retaken"] > 0
    assert result.final.scores == result.logged_scores


def test_a_php_game_between_the_shipped_gpts_replays_turn_for_turn():
    """`php tests/dump_log.php gpt gpt 8 counterforce`; regenerate it with new GPT weights.

    Seed 8 because an army starves in it and is still short afterwards, where the
    replay once took "no losses named" for "losses not recorded".
    """
    result = load(LOGS[0].parent.parent / 'tests' / 'fixtures' / 'counterforce_gpt_log.json')
    assert result.final.stats['troops_starved'] > 0
    for decision in result.decisions:
        assert decision.bot['name'] == 'gpt'
        assert decision.bot['weights'] == shipped_weights(decision.side, decision.before.scenario)
        assert plays_like(decision, {'empire': 'gpt', 'insurgency': 'gpt'}), f'R{decision.round} {decision.side.value}'
