"""A teacher's games, written down as GPT Empire-T3 documents.

Mirrors `corpus.py`, side-swapped: the teacher is an Empire bot (default
MonoLoc) and the opponents are named Insurgency bots. A teacher's
`(from, to, count)` moves are decomposed into up to `MOVE_SLOTS` single-troop
slots, in the order `EmpireTurn.moves` lists them — any move past the slot
budget is simply not in the cloning target, the same accepted simplification
the design itself makes (a stack of more than `MOVE_SLOTS` costs more than one
turn to move for the policy; the teacher corpus just can't show more of one
turn than the policy could ever produce).
"""

from __future__ import annotations

import json
import random
from pathlib import Path

from sim.bots import EMPIRE_BOTS, INSURGENCY_BOTS
from sim.engine import GameState, Side, apply_empire_turn, apply_insurgency_turn, new_game, prepare_turn, resolve_town

from .empire_t3_encoding import MOVE_SLOTS, Vocabulary, vocabulary

CACHE = Path(__file__).resolve().parent / "runs" / "corpus"


def turn_document(vocab: Vocabulary, state: GameState, turn) -> dict:
    """One teacher turn: the prompt, and each decision with its legal set."""
    prompt = vocab.prompt(state)
    steps = []

    resolve_token = vocab.none if turn.resolve is None else vocab.action_id(turn.resolve)
    steps.append({"legal": vocab.legal_resolutions(state), "target": resolve_token})

    expanded: list[tuple[str, str]] = []
    for src, dst, count in turn.moves:
        expanded.extend([(src, dst)] * count)
    expanded = expanded[:MOVE_SLOTS]

    board = state.clone()
    if turn.resolve is not None:
        resolve_town(board, turn.resolve, Side.EMPIRE)
    for tid, count in turn.produce.items():
        board.towns[tid].troops += count
    remaining = {tid: board.towns[tid].troops for tid in vocab.town_ids}

    for i in range(MOVE_SLOTS):
        from_town, to_town = expanded[i] if i < len(expanded) else (None, None)

        legal = vocab.legal_move_from(remaining)
        steps.append({"legal": legal,
                      "target": vocab.none if from_town is None else vocab.action_id(from_town)})

        legal = vocab.legal_move_to(board, from_town)
        steps.append({"legal": legal,
                      "target": vocab.none if to_town is None else vocab.action_id(to_town)})

        if from_town is not None:
            remaining[from_town] -= 1

    return {"prompt": prompt, "steps": steps}


def collect(scenario, games: int = 500, seed: int = 0, teacher: str = "monoloc",
            opponents: tuple[str, ...] = ("heuristic", "mist2")) -> list[dict]:
    """Play the teacher Empire against each named Insurgency bot in turn."""
    vocab = vocabulary(scenario)
    documents = []

    for index in range(games):
        rng = random.Random(seed * 100003 + index)
        empire = EMPIRE_BOTS[teacher](rng)
        rebels = INSURGENCY_BOTS[opponents[index % len(opponents)]](rng)

        state = new_game(scenario, rng)
        for _ in range(2000):
            prepare_turn(state)
            if state.game_over:
                break
            if state.to_move is Side.EMPIRE:
                turn = empire.choose(state)
                documents.append(turn_document(vocab, state, turn))
                apply_empire_turn(state, turn)
            else:
                apply_insurgency_turn(state, rebels.choose(state))

    return documents


def cached(scenario_key: str, scenario, games: int, seed: int, teacher: str,
           opponents: tuple[str, ...]) -> list[dict]:
    name = f"t3-{scenario_key}-{teacher}-vs-{'+'.join(opponents)}-{games}g-s{seed}.jsonl"
    path = CACHE / name
    if path.exists():
        return load(path)
    documents = collect(scenario, games, seed, teacher, opponents)
    save(documents, path)
    return documents


def save(documents: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as handle:
        for document in documents:
            handle.write(json.dumps(document, separators=(",", ":")) + "\n")


def load(path: Path) -> list[dict]:
    with path.open() as handle:
        return [json.loads(line) for line in handle if line.strip()]
