"""Lessons from a real game: try other moves in its positions, and nudge the Empire GPT to the better ones.

    python -m gpt.lessons find logs/1025759.json --empire gpt/checkpoints/agpt2-empire.json --out lessons.json
    python -m gpt.lessons teach lessons.json --empire gpt/checkpoints/agpt2-empire.json --out taught.json

A plateaued policy is certain of its bad habits, so self-play never samples the alternative, and a
penalty on a choice it makes with probability 1 has almost no gradient. `find` supplies the missing
exploration: at every Empire turn of the game it draws other whole turns, mostly the policy's own
choices with some replaced at random, and plays each on many times. `teach` raises the probability
of the turns that came out better, in proportion to how much better, while a second term holds the
policy to what it already does in ordinary games.

**The face-down cards are dealt again for every playout** from everything the Empire has not seen.
The log knows what was in each pile and the Empire did not; left as they fell, the lesson would be
the cards rather than the position. Every candidate meets the same deals.
"""

from __future__ import annotations

import argparse
import copy
import json
import multiprocessing as mp
import random
from pathlib import Path

import numpy as np

from sim.engine import (EmpireTurn, Side, apply_empire_turn, apply_insurgency_turn, new_game, prepare_turn,
                        production_capacity, production_sites, resolve_town)
from sim.replay import load as load_log

from . import karpathy_numpy as KN
from . import selfplay as SP
from .policy import load_checkpoint
from .train import document_logp

REBELS = "gpt/checkpoints/agpt2-rebel.json,gpt/checkpoints/agpt3-rebel.json,mistforce"


def init(empire_path: str) -> None:
    saved = load_checkpoint(empire_path)
    # the rebel here is only a shape; every rebel actually played is a file or a named bot
    rebel = load_checkpoint("gpt/checkpoints/agpt2-rebel.json")
    SP.worker_init(saved["scenario"], saved["overrides"], rebel["model"], saved["model"], saved["arch"])
    KN.set_weights(SP._W["empire_config"], np.asarray(saved["weights"], dtype=float))
    SP._W["empire_weights"] = np.asarray(saved["weights"], dtype=float)


def spec(name: str) -> str:
    return "@" + str(Path(name).resolve()) if name.endswith(".json") else name


def deal_unseen(state, rng: random.Random) -> None:
    """Shuffle every card the Empire has not seen between the piles, the hand and the deck."""
    piles = [t.pile for t in state.towns.values()] + [state.hand, state.deck]
    cards = [c for p in piles for c in p]
    rng.shuffle(cards)
    for pile in piles:
        n = len(pile)
        pile[:], cards = cards[:n], cards[n:]


def candidates(state, count: int, epsilon: float, rng: random.Random) -> list[dict]:
    """The policy's own turn first, then distinct turns with some choices made at random."""
    policy, _ = SP._W["arch"].make_policy(SP._W["empire_config"], SP._W["empire_vocab"], rng, True, True)
    own = policy._act

    def wandering(logits, legal):
        wandering.at += 1
        change = wandering.at == wandering.only if wandering.only else rng.random() < wandering.epsilon
        return rng.choice(legal) if change else own(logits, legal)

    policy._act = wandering
    out, seen = [], set()
    for attempt in range(count * 12):
        # every other option changes one choice and keeps the rest, which says most about that choice
        wandering.epsilon, wandering.at = epsilon if attempt else 0.0, 0
        wandering.only = rng.choice((1, 1, 2, 4, 6)) if attempt % 2 else 0
        policy.reset()
        turn = policy.choose(copy.deepcopy(state))
        net: dict = {}
        for a, b, n in turn.moves:
            net[a, b] = net.get((a, b), 0) + n
        key = (turn.resolve, tuple(sorted(net.items())))
        if key not in seen:
            seen.add(key)
            out.append({"turn": turn, "document": policy.documents[0], "name": f"{turn.resolve} {sorted(net.items())}"})
        if len(out) == count:
            break
    return out


def still_possible(state, turn: EmpireTurn) -> EmpireTurn:
    """The turn less whatever this deal has made impossible: a resolution can now be lost that was
    won in the real game, taking the troops that were to march and the factory that was to build."""
    board = state.clone()
    if turn.resolve:
        resolve_town(board, turn.resolve, Side.EMPIRE)
    produce = {t: min(n, production_capacity(board, t)) for t, n in turn.produce.items()
               if t in production_sites(board)}
    free = {t.id: t.troops + produce.get(t.id, 0) for t in board.towns.values()}
    moves = []
    for a, b, n in turn.moves:
        n = min(n, free[a])
        if n:
            free[a] -= n
            moves.append((a, b, n))
    return EmpireTurn(produce=produce, moves=moves, resolve=turn.resolve)


def play_on(job) -> list[float]:
    """The Empire's final margin from `state` after `turn`, once for each seed."""
    state, turn, rebels, seeds = job
    margins = []
    for seed in seeds:
        rng = random.Random(seed)
        s = copy.deepcopy(state)
        deal_unseen(s, rng)
        rebel, _ = SP.make_rebel(rebels[seed % len(rebels)], rng, True, False)
        empire, _ = SP.make_empire(SP._W["empire_weights"], rng, True, False)
        apply_empire_turn(s, still_possible(s, turn))
        while True:
            prepare_turn(s)
            if s.game_over:
                break
            if s.to_move is Side.EMPIRE:
                apply_empire_turn(s, empire.choose(s))
            else:
                apply_insurgency_turn(s, rebel.choose(s))
        margins.append(s.scores[Side.EMPIRE] - s.scores[Side.INSURGENCY])
    return margins


def attacks(job) -> list:
    """Positions from ordinary games like the ones a person punished: the policy is about to resolve,
    or march into, a location the rebels hold. Whether that is right is for the playouts to say."""
    seed, wanted, rebels = job
    rng, out, i = random.Random(seed), [], 0
    while len(out) < wanted:
        rebel, _ = SP.make_rebel(rebels[i % len(rebels)], rng, False, False)
        empire, _ = SP.make_empire(SP._W["empire_weights"], rng, True, False)
        i += 1
        s, here = new_game(SP._W["scenario"], rng), []
        while True:
            prepare_turn(s)
            if s.game_over:
                break
            if s.to_move is Side.INSURGENCY:
                apply_insurgency_turn(s, rebel.choose(s))
                continue
            turn = empire.choose(s)
            aimed = {turn.resolve, *(b for _, b, _ in turn.moves)} - {None}
            if any(s.towns[t].winner is Side.INSURGENCY for t in aimed):
                here.append(copy.deepcopy(s))
            apply_empire_turn(s, turn)
        out += rng.sample(here, min(2, len(here)))
    return out[:wanted]


def ordinary(job) -> list[dict]:
    """The policy's own turns in whole games: what it must go on doing."""
    seed, games, rebels = job
    out = []
    for i in range(games):
        game = SP.play_match(rebels[i % len(rebels)], SP._W["empire_weights"],
                             random.Random(seed * 7919 + i), greedy=True, record=True)
        out += game["empire"]["documents"]
    return out


def find(args) -> None:
    init(args.empire)
    rebels = [spec(r) for r in args.rebels.split(",")]
    lessons = []
    with mp.get_context("spawn").Pool(args.workers, initializer=init, initargs=(args.empire,)) as pool:
        for path in args.logs:
            turns = [d for d in load_log(path).decisions if d.side is Side.EMPIRE]
            for d in turns:
                lessons.append({"log": Path(path).stem, "round": d.round, "state": d.before,
                                "options": candidates(d.before, args.candidates, args.epsilon,
                                                      random.Random(d.round))})
        for w, part in enumerate(pool.map(attacks, [(900 + w, args.like // args.workers, rebels)
                                                    for w in range(args.workers)])):
            lessons += [{"log": f"self{w}", "round": state.round_number, "state": state,
                         "options": candidates(state, args.candidates, args.epsilon, random.Random(i))}
                        for i, state in enumerate(part)]
        # A quick look at everything, then the finalists again on fresh deals: the best of many
        # noisy numbers is mostly luck, so the ones that chose the finalists are thrown away.
        for playouts, first in ((args.quick, 100_000), (args.playouts, 0)):
            jobs = [(l["state"], o["turn"], rebels, range(first, first + playouts))
                    for l in lessons for o in l["options"]]
            results = iter(pool.imap(play_on, jobs))
            for l in lessons:
                for o in l["options"]:
                    o["margins"] = next(results)
                own, *others = l["options"]
                others.sort(key=lambda o: -np.mean(o["margins"]))
                l["options"] = [own] + others[:args.finalists]
    record = [{"log": l["log"], "round": l["round"],
               "options": [{k: o[k] for k in ("name", "document", "margins")} for o in l["options"]]}
              for l in lessons]
    Path(args.out).write_text(json.dumps(record))
    for l in record if len(record) < 30 else []:
        own = np.array(l["options"][0]["margins"], float)
        print(f"{l['log']} R{l['round']}: plays {l['options'][0]['name']}  {own.mean():+.2f}")
        for o in sorted(l["options"][1:], key=lambda o: -np.mean(o["margins"]))[:3]:
            gain = np.array(o["margins"], float) - own
            print(f"      {gain.mean():+.2f} ±{gain.std() / len(gain) ** .5:.2f}  {o['name']}")


def targets(lesson: dict, temperature: float) -> list[tuple[dict, float]]:
    """Each option's share of the lesson: a softmax of its gain over the policy's own turn, less one
    standard error, so an option that only looks better by luck earns little."""
    own = np.array(lesson["options"][0]["margins"], float)
    gains = [np.array(o["margins"], float) - own for o in lesson["options"]]
    score = np.array([g.mean() - g.std() / len(g) ** 0.5 for g in gains])
    share = np.exp((score - score.max()) / temperature)
    return [(o["document"], s) for o, s in zip(lesson["options"], share / share.sum()) if s > 0.01]


def teach(args) -> None:
    init(args.empire)
    saved, config = load_checkpoint(args.empire), SP._W["empire_config"]
    rebels = [spec(r) for r in args.rebels.split(",")]
    lessons = [l for path in args.lessons for l in json.loads(Path(path).read_text())]
    if args.rounds:
        lessons = [l for l in lessons if str(l["round"]) in args.rounds.split(",")]
    documents, weight = [], []
    for l in lessons:
        for doc, share in targets(l, args.temperature):
            documents.append(doc)
            weight.append(share / len(lessons))
    weight = np.array(weight)
    with mp.get_context("spawn").Pool(args.workers, initializer=init, initargs=(args.empire,)) as pool:
        keep = [d for part in pool.map(ordinary, [(w, args.keep_games // args.workers, rebels)
                                                  for w in range(args.workers)]) for d in part]
    rng, weights = random.Random(0), np.asarray(saved["weights"], dtype=float)
    adam = KN.Adam(weights.size, learning_rate=args.lr)
    for step in range(args.steps + 1):
        KN.zero_grads(config)
        KN.set_weights(config, weights)
        logp, _, owner, _ = document_logp(config, documents)
        nudge = -(logp * weight[owner]).sum()
        batch = rng.sample(keep, min(args.batch, len(keep)))
        kept, _, kept_owner, same = document_logp(config, batch)
        hold = -(kept * (1.0 / len(batch))).sum()
        if step % 25 == 0:
            print(f"  step {step:4d}  lesson {float(nudge.data):.2f}  ordinary turns {float(hold.data):.3f} "
                  f"({100 * same.mean():.1f}% of choices kept)", flush=True)
        if step == args.steps:
            break
        (nudge * args.strength + hold).backward()
        weights = adam.step(weights, KN.get_grads(config))
    saved["weights"] = weights.tolist()
    saved.pop("adam", None)
    saved.pop("eval", None)
    Path(args.out).write_text(json.dumps(saved))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    f, t = sub.add_parser("find"), sub.add_parser("teach")
    for p in (f, t):
        p.add_argument("--empire", required=True)
        p.add_argument("--out", required=True)
        p.add_argument("--rebels", default=REBELS)
        p.add_argument("--workers", type=int, default=4)
    f.add_argument("logs", nargs="*")
    f.add_argument("--like", type=int, default=0,
                   help="also this many positions from ordinary games where the Empire attacks held ground")
    f.add_argument("--candidates", type=int, default=20)
    f.add_argument("--quick", type=int, default=12, help="playouts for every option, to pick the finalists")
    f.add_argument("--finalists", type=int, default=3)
    f.add_argument("--epsilon", type=float, default=0.3)
    f.add_argument("--playouts", type=int, default=120)
    t.add_argument("lessons", nargs="+")
    t.add_argument("--rounds", default="", help="only these rounds, e.g. 6,7,9,10")
    t.add_argument("--temperature", type=float, default=0.3)
    t.add_argument("--strength", type=float, default=0.3)
    t.add_argument("--steps", type=int, default=200)
    t.add_argument("--lr", type=float, default=0.0008)
    t.add_argument("--keep-games", type=int, default=200)
    t.add_argument("--batch", type=int, default=128)
    args = parser.parse_args()
    (find if args.command == "find" else teach)(args)


if __name__ == "__main__":
    main()
