"""Record the shipped GPT bots' decisions, for the PHP port to match exactly.

    sim/.venv/bin/python -m gpt.parity      # rewrites both fixtures from gpt/weights/

The same idea as `sim/parity.py`: the Python is the specification and the PHP
must make the same decision on every position — the rebels' resolution and
every card's placement in order, the Empire's resolution, produce, moves and
disband. Both bots play greedily, as they do on BGA.

Positions come from two places. Random boards (`sim.parity.positions`) reach
corners a game rarely does. Positions sampled from GPT-against-GPT games are
the ones the bots actually meet, with piles and garrisons of realistic sizes.
The rebels' fixture also records the logits of the resolve decision, so a
drift in the forward pass shows up as a number before it shows up as a move.

The Counterforce weights have a fixture each of their own, played and recorded
under the rules game option 107 plays: `*_counterforce_parity.jsonl`. That
Empire is GPT Empire-T3 with `fitting_builds` (`t3fit`), a different policy from the ordinary one.

Regenerate after exporting new weights; it is the PHP that must move.
"""

from __future__ import annotations

import json
import random
from pathlib import Path

import numpy as np

from sim.config import load_scenario
from sim.engine import Card, Side, apply_empire_turn, apply_insurgency_turn, new_game, prepare_turn
from sim.parity import FIXTURES, HAND_UID, deal, fought_over, positions

from . import karpathy_numpy as KN
from .empire_policy import ClaimingMonoLoc, EmpireChooser
from .empire_policy import new_config as empire_config
from .empire_policy import vocabulary as empire_vocabulary
from .empire_t3_encoding import vocabulary as t3_vocabulary
from .empire_t3_policy import GptEmpireT3Policy
from .empire_t3_policy import new_config as t3_config
from .encoding import vocabulary as rebel_vocabulary
from .export_weights import WEIGHTS
from .policy import GptPolicy
from .policy import new_config as rebel_config

REBEL_FIXTURE = FIXTURES / "gpt_rebel_parity.jsonl"
EMPIRE_FIXTURE = FIXTURES / "gpt_empire_parity.jsonl"
COUNTERFORCE = dict(counterforce=True, final_settling=False, location_value=True)


def shipped_record(side: str, scenario, advanced: bool = False) -> dict:
    """What `gpt/weights/` ships for `side` ("rebel" or "empire") under this scenario's rules.

    `advanced` is the Advanced GPT, a second pair for Counterforce, trained on the mixed deck.
    """
    rules = "" if not scenario.counterforce else "_advanced" if advanced else "_counterforce"
    return json.loads((WEIGHTS / f"{side}{rules}.json").read_text())


def load(side: str, scenario, advanced: bool = False):
    """The shipped weights for `side` under this scenario's rules."""
    record = shipped_record(side, scenario, advanced)
    m = record["model"]
    if side == "rebel":
        config = rebel_config(scenario, n_embd=m["n_embd"], n_head=m["n_head"], n_layer=m["n_layer"],
                              encoding=m.get("encoding", "town"))
    elif scenario.counterforce:
        config = t3_config(scenario, n_embd=m["n_embd"], n_head=m["n_head"], n_layer=m["n_layer"])
    else:
        config = empire_config(scenario, n_embd=m["n_embd"], n_head=m["n_head"], n_layer=m["n_layer"])
    for name, matrix in record["state_dict"].items():
        config["state_dict"][name].data = np.array(matrix, dtype=np.float64)
    return config


def shipped_vocabulary(scenario, config, advanced: bool = False):
    """The rebels' vocabulary, reading a card stronger than any the model trained with as its best."""
    vocab = rebel_vocabulary(scenario, config["encoding"])
    vocab.max_card = shipped_record("rebel", scenario, advanced)["max_card"]
    return vocab


def shipped_bot(side: str, scenario, rng: random.Random | None = None, advanced: bool = False):
    """The bot BGA runs for `side` ("rebel" or "empire"): the shipped weights, greedy."""
    rng = rng or random.Random(0)
    config = load(side, scenario, advanced)
    if side == "rebel":
        return GptPolicy(config=config, vocab=shipped_vocabulary(scenario, config, advanced), hand_size=scenario.hand_size,
                         rng=rng, greedy=True)
    if scenario.counterforce:
        return GptEmpireT3Policy(config=config, vocab=t3_vocabulary(scenario), rng=rng, greedy=True, fit_builds=True)
    return ClaimingMonoLoc(EmpireChooser(config, empire_vocabulary(scenario), rng=rng, greedy=True), rng)


def describe(state) -> dict:
    return {
        town_id: {
            "troops": town.troops,
            "resolved": town.resolved,
            "winner": None if town.winner is None else town.winner.value,
            "pile": [c.presence for c in town.pile],
            "revealed": [c.presence for c in town.revealed],
        }
        for town_id, town in state.towns.items()
    }


def played_positions(scenario, rebel_cfg, empire_cfg, games: int, seed: int = 5, advanced: bool = False):
    """Positions from greedy GPT-against-GPT games, each side's at its own turn."""
    rv = shipped_vocabulary(scenario, rebel_cfg, advanced)
    for g in range(games):
        rng = random.Random(seed + g)
        rebel = GptPolicy(config=rebel_cfg, vocab=rv, hand_size=scenario.hand_size, rng=rng)
        empire = (GptEmpireT3Policy(config=empire_cfg, vocab=t3_vocabulary(scenario), rng=rng, fit_builds=True)
                  if scenario.counterforce else
                  ClaimingMonoLoc(EmpireChooser(empire_cfg, empire_vocabulary(scenario), rng=rng), rng))
        state = new_game(scenario, rng)
        for _ in range(200):
            prepare_turn(state)
            if state.game_over:
                break
            if state.to_move is Side.INSURGENCY:
                yield "rebel", state
                apply_insurgency_turn(state, rebel.choose(state))
            else:
                yield "empire", state
                apply_empire_turn(state, empire.choose(state))


def rebel_decision(config, scenario, state, advanced: bool = False) -> dict:
    vocab = shipped_vocabulary(scenario, config, advanced)
    # number the hand the way the PHP reader does, so a placement maps back to an index
    state.hand = [Card(uid=HAND_UID + i, type_id=c.type_id, presence=c.presence)
                  for i, c in enumerate(state.hand)]
    policy = GptPolicy(config=config, vocab=vocab, hand_size=scenario.hand_size, greedy=True)
    turn = policy.choose(state)

    keys, values = [[] for _ in range(config["n_layer"])], [[] for _ in range(config["n_layer"])]
    for pos, token in enumerate(vocab.prompt(state, scenario.hand_size)):
        logits = KN.gpt(config, token, pos, keys, values)
    return {
        "hand": [c.presence for c in state.hand],
        "resolve": turn.resolve,
        "placements": {tid: list(ix) for tid, ix in sorted(turn.placements.items())},
        "logits": [float(x) for x in logits],
    }


def empire_decision(config, scenario, state) -> dict:
    if scenario.counterforce:
        policy = GptEmpireT3Policy(config=config, vocab=t3_vocabulary(scenario), greedy=True, fit_builds=True)
        plan = policy.choose(state)
        # one troop a slot here; the PHP sends the same road once, with a count
        roads: dict[tuple[str, str], int] = {}
        for src, dst, n in plan.moves:
            roads[src, dst] = roads.get((src, dst), 0) + n
        plan.moves = [(src, dst, n) for (src, dst), n in roads.items()]
        return {
            "resolve": plan.resolve,
            "produce": dict(sorted(plan.produce.items())),
            "moves": [list(move) for move in plan.moves],
            "disband": {},
        }
    chooser = EmpireChooser(config, empire_vocabulary(scenario), greedy=True)
    plan = ClaimingMonoLoc(chooser, random.Random(0)).choose(state)
    return {
        "resolve": plan.resolve,
        "produce": dict(sorted(plan.produce.items())),
        "moves": [list(move) for move in plan.moves],
        "disband": dict(sorted(plan.disband.items())),
    }


def main() -> None:
    record(load_scenario("baseline", location_value=True), REBEL_FIXTURE, EMPIRE_FIXTURE)
    record(load_scenario("baseline", **COUNTERFORCE),
           FIXTURES / "gpt_rebel_counterforce_parity.jsonl",
           FIXTURES / "gpt_empire_counterforce_parity.jsonl")
    record(load_scenario("baseline", deck="mixed", **COUNTERFORCE),
           FIXTURES / "gpt_rebel_advanced_parity.jsonl",
           FIXTURES / "gpt_empire_advanced_parity.jsonl", advanced=True)


def record(scenario, rebel_fixture: Path, empire_fixture: Path, advanced: bool = False) -> None:
    rebel_cfg, empire_cfg = load("rebel", scenario, advanced), load("empire", scenario, advanced)
    rebel_lines, empire_lines = [], []
    rng = random.Random(11)

    boards = fought_over if scenario.counterforce else positions
    for state, position in boards(scenario, 200):
        hand_state = state.clone()
        hand_state.hand = deal(scenario, rng)
        hand_state.to_move = Side.INSURGENCY
        rebel_lines.append({"scenario": "baseline", "position": position,
                            **rebel_decision(rebel_cfg, scenario, hand_state, advanced)})
        empire_lines.append({"scenario": "baseline", "position": position,
                             **empire_decision(empire_cfg, scenario, state.clone())})

    taken = {"rebel": 0, "empire": 0}
    sample = random.Random(3)
    for side, state in played_positions(scenario, rebel_cfg, empire_cfg, games=40, advanced=advanced):
        if taken[side] >= 150 or sample.random() > 0.5:
            continue
        snapshot = state.clone()
        taken[side] += 1
        if side == "rebel":
            snapshot.hand = list(state.hand)
            rebel_lines.append({"scenario": "baseline", "position": describe(snapshot),
                                **rebel_decision(rebel_cfg, scenario, snapshot, advanced)})
        else:
            empire_lines.append({"scenario": "baseline", "position": describe(snapshot),
                                 **empire_decision(empire_cfg, scenario, snapshot)})

    for path, lines in ((rebel_fixture, rebel_lines), (empire_fixture, empire_lines)):
        path.write_text("".join(json.dumps(line) + "\n" for line in lines))
        print(f"{len(lines)} positions -> {path}")


if __name__ == "__main__":
    main()
