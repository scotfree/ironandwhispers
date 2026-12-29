"""Self-play: the rebel GPT and the Empire GPT trained against each other.

    sim/.venv/bin/python -m gpt.selfplay --name sp1 --rebel gpt/runs/smoke2/latest.json --minutes 30

    # carry on from where that left off, both sides' optimizers and baselines included
    sim/.venv/bin/python -m gpt.selfplay --name sp2 --rebel gpt/runs/sp1/rebel_latest.json \\
        --empire gpt/runs/sp1/empire_latest.json --minutes 120

The rebels start from a checkpoint (resumed: optimizer and baseline too). The
Empire starts from a checkpoint, or else from a clone of MonoLoc made here — it
steers MonoLoc's resolution and army (`gpt/empire.py`) and nothing else.

**Each side learns from a mix, not just from the other's current self.** Every
step plays, for each side, half its games against the opponent's current model,
a quarter against a frozen snapshot of the opponent (one is taken every
`--snapshot-minutes`; the starting model is the first), and a quarter against a
fixed bot — MonoLoc for the rebels, Mist2 for the Empire. The current-against-
current half is shared: both sides learn from those games. Pure self-play can
chase its own tail, each side learning to beat a habit the other then drops;
the snapshots keep old habits beatable and the fixed bots keep each side honest
against something that does not move.

**Older GPTs can sit in the mix too** (`--old-rebels`, `--old-empires`, comma-separated checkpoints):
an eighth more games a side, each against one picked at random. The snapshots only reach back to the
start of this run, and `cf6`'s Empire lost to the `cf4` rebel that `cf5`'s had beaten 70% of the time.

**Rewards are zero-sum and per turn.** After every turn the change in margin
(rebels minus Empire) is credited to the most recent turn of each side: plus to
the rebels', minus to the Empire's. So a turn earns what happened between it and
the same side's next turn — its own move and the opponent's reply — exactly as
`train.play_episode` does for the rebels alone. Anything scored before a side's
first turn goes to that first turn, so each side's rewards sum to the final
margin (with its sign).

**The current-against-current number cannot say whether either side got
better** — both moving together can leave it flat. The yardsticks can: each side
against fixed bots, and the Empire against the rebels' *starting* model. They
are played greedily (what would ship), every `--eval-minutes`, and choose each
side's `*_best.json` (`standing`): its margin against the first of its fixed bots or against
the first of the older GPTs, whichever is worse. On the bot alone, `cf7` missed an Empire that
did well against both. Every margin printed is **rebels minus Empire**, for
both sides, so a falling number is the Empire doing better.

Everything goes to `runs/<name>/`: `log.jsonl`, `{rebel,empire}_{best,latest,final}.json`,
`history.npz` (both sides' weights at the start, at every snapshot and at the end),
and `empire/clone.json` if the Empire was cloned here.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import statistics as stats
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import numpy as np

from sim.config import load_scenario
from sim.engine import (Side, apply_empire_turn, apply_insurgency_turn, new_game, play_game,
                        prepare_turn, winner)

from . import karpathy_numpy as KN
from .empire_policy import empire_bot
from .empire_policy import vocabulary as empire_vocabulary
from .empire_policy import new_config as empire_config
from .empire_t3_corpus import cached as empire_t3_cached
from .empire_t3_encoding import vocabulary as empire_t3_vocabulary
from .empire_t3_policy import GptEmpireT3Policy
from .empire_t3_policy import new_config as empire_t3_config
from .encoding import vocabulary as rebel_vocabulary
from .experiment import Log, clone, parse_overrides
from .policy import GptPolicy, load_checkpoint
from .policy import new_config as rebel_config
from .train import reinforce_loss

RUNS = Path(__file__).resolve().parent / "runs"

# Per-process state, built once by the pool initializer.
_W: dict = {}


@dataclass(frozen=True)
class EmpireArch:
    """What's genuinely different between Empire GPT designs that can share this seat.

    Everything else in this file — `Side_`, `schedule`, the yardsticks, the
    training loop — neither knows nor cares which of these built the policy it
    is playing. `make_policy` returns `(policy, writer)`, where `writer` is
    whatever's `.documents` list the game should read back for training (the
    policy itself, or a separate chooser it wraps).
    """

    vocabulary: Callable
    new_config: Callable
    make_policy: Callable
    default_model: Callable


def _old_make_policy(config, vocab, rng, greedy, record):
    return empire_bot(config, vocab, rng, greedy=greedy, record=record)


def _t3_make_policy(config, vocab, rng, greedy, record):
    policy = GptEmpireT3Policy(config=config, vocab=vocab, rng=rng, greedy=greedy, record=record)
    return policy, policy


def _t3fit_make_policy(config, vocab, rng, greedy, record):
    policy = GptEmpireT3Policy(config=config, vocab=vocab, rng=rng, greedy=greedy, record=record,
                               fit_builds=True)
    return policy, policy


ARCHS = {
    # The original design: the GPT steers MonoLoc's resolution, claims and army
    # (`empire_policy.py`). `--empire-arch old`, and the default throughout, so
    # every existing invocation and checkpoint behaves exactly as before.
    "old": EmpireArch(
        vocabulary=lambda scenario, model: empire_vocabulary(scenario, model.get("claims", True)),
        new_config=empire_config,
        make_policy=_old_make_policy,
        default_model=lambda args: dict(n_embd=args.empire_n_embd, n_head=2, n_layer=1, seed=0,
                                        claims=args.claims),
    ),
    # GPT Empire-T3 (`empire_t3_policy.py`): every decision is the model's own,
    # nothing wraps a hand-written bot. `--empire-arch t3`.
    "t3": EmpireArch(
        vocabulary=lambda scenario, model: empire_t3_vocabulary(scenario),
        new_config=empire_t3_config,
        make_policy=_t3_make_policy,
        default_model=lambda args: dict(n_embd=args.empire_n_embd, n_head=2, n_layer=1, seed=0),
    ),
    # T3 with `fitting_builds`: factories stop building troops nobody can feed.
    "t3fit": EmpireArch(
        vocabulary=lambda scenario, model: empire_t3_vocabulary(scenario),
        new_config=empire_t3_config,
        make_policy=_t3fit_make_policy,
        default_model=lambda args: dict(n_embd=args.empire_n_embd, n_head=2, n_layer=1, seed=0),
    ),
}


def worker_init(scenario_id: str, overrides: dict, rebel_model: dict, empire_model: dict,
                empire_arch: str = "old") -> None:
    scenario = load_scenario(scenario_id, **overrides)
    arch = ARCHS[empire_arch]
    _W['scenario'] = scenario
    _W.pop('old', None)
    _W['arch'] = arch
    _W['rebel_vocab'] = rebel_vocabulary(scenario, rebel_model.get("encoding", "town"))
    _W['empire_vocab'] = arch.vocabulary(scenario, empire_model)
    _W['rebel_config'] = rebel_config(scenario, **rebel_model)
    _W['empire_config'] = arch.new_config(scenario, **empire_model)


# -- one game -----------------------------------------------------------------

def old_model(spec: str) -> dict:
    """An earlier GPT, `"@path/to/checkpoint.json"`, with its own size and encoding; read once a process."""
    kept = _W.setdefault("old", {})
    if spec not in kept:
        saved, scenario = load_checkpoint(spec[1:]), _W["scenario"]
        model = saved["model"]
        if saved["side"] == "rebel":
            arch, config = None, rebel_config(scenario, **model)
            vocab = rebel_vocabulary(scenario, model.get("encoding", "town"))
            # it reads a card stronger than any it trained with as the best one it knows
            vocab.max_card = load_scenario(saved["scenario"], **saved.get("overrides", {})).max_card_presence
        else:
            arch = ARCHS[saved.get("arch", "old")]
            config, vocab = arch.new_config(scenario, **model), arch.vocabulary(scenario, model)
        KN.set_weights(config, np.asarray(saved["weights"], dtype=float))
        kept[spec] = {"side": saved["side"], "arch": arch, "config": config, "vocab": vocab}
    return kept[spec]


def make_rebel(spec, rng, greedy, record):
    """`spec` is a bot name, `@checkpoint`, or a weight vector for the rebel GPT."""
    from sim.bots import INSURGENCY_BOTS
    if isinstance(spec, str) and spec.startswith("@"):
        old = old_model(spec)
        return GptPolicy(config=old["config"], vocab=old["vocab"], hand_size=_W['scenario'].hand_size,
                         rng=rng, greedy=greedy), None
    if isinstance(spec, str):
        return INSURGENCY_BOTS[spec](rng), None
    config = _W['rebel_config']
    KN.set_weights(config, spec)
    policy = GptPolicy(config=config, vocab=_W['rebel_vocab'], hand_size=_W['scenario'].hand_size,
                       rng=rng, greedy=greedy, record=record)
    return policy, policy


def make_empire(spec, rng, greedy, record):
    """`spec` is a bot name, `@checkpoint`, or a weight vector for the Empire GPT."""
    from sim.bots import EMPIRE_BOTS
    if isinstance(spec, str) and spec.startswith("@"):
        old = old_model(spec)
        return old["arch"].make_policy(old["config"], old["vocab"], rng, greedy, False)[0], None
    if isinstance(spec, str):
        return EMPIRE_BOTS[spec](rng), None
    config = _W['empire_config']
    KN.set_weights(config, spec)
    return _W['arch'].make_policy(config, _W['empire_vocab'], rng, greedy, record)


def play_match(rebel_spec, empire_spec, rng, greedy=False, record=False) -> dict:
    """One game. With `record`, each GPT side's documents and per-turn rewards come back.

    Both sides may be the GPT in one game: each has its own config in the worker,
    so the two never share weights.
    """
    scenario = _W['scenario']
    rebel, rebel_writer = make_rebel(rebel_spec, rng, greedy, record)
    empire, empire_writer = make_empire(empire_spec, rng, greedy, record)
    state = new_game(scenario, rng)

    rewards = {Side.INSURGENCY: [], Side.EMPIRE: []}
    early = {Side.INSURGENCY: 0.0, Side.EMPIRE: 0.0}   # scored before a side's first turn
    sign = {Side.INSURGENCY: 1.0, Side.EMPIRE: -1.0}
    margin = 0.0

    def credit(delta: float) -> None:
        for side in rewards:
            if rewards[side]:
                rewards[side][-1] += sign[side] * delta
            else:
                early[side] += sign[side] * delta

    for _ in range(2000):
        prepare_turn(state)
        if state.game_over:
            break
        side = state.to_move
        rewards[side].append(early[side] if not rewards[side] else 0.0)
        early[side] = 0.0
        if side is Side.INSURGENCY:
            apply_insurgency_turn(state, rebel.choose(state))
        else:
            apply_empire_turn(state, empire.choose(state))
        now = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
        credit(now - margin)
        margin = now

    final = state.scores[Side.INSURGENCY] - state.scores[Side.EMPIRE]
    credit(final - margin)                     # the end-of-game sweep
    out = {"final": final, "rebels_won": winner(state) is Side.INSURGENCY,
           "rounds": state.round_number}
    if rebel_writer is not None and record:
        out["rebel"] = {"documents": rebel_writer.documents, "rewards": rewards[Side.INSURGENCY]}
    if empire_writer is not None and record:
        out["empire"] = {"documents": empire_writer.documents, "rewards": rewards[Side.EMPIRE]}
    return out


def play_task(job: tuple) -> list[dict]:
    """Training games: a list of (label, rebel spec, empire spec, learn rebel, learn empire)."""
    seed, matches = job
    rng = random.Random(seed)
    out = []
    for label, rebel_spec, empire_spec, learn_rebel, learn_empire in matches:
        game = play_match(rebel_spec, empire_spec, rng, record=True)
        if not learn_rebel:
            game.pop("rebel", None)
        if not learn_empire:
            game.pop("empire", None)
        game["label"] = label
        out.append(game)
    return out


def eval_task(job: tuple) -> list[float]:
    rebel_spec, empire_spec, seed, games = job
    return [play_match(rebel_spec, empire_spec, random.Random(seed * 7919 + i), greedy=True)["final"]
            for i in range(games)]


def teacher_task(job: tuple) -> list[dict]:
    """MonoLoc's turns against a rebel, written down as Empire documents."""
    seed, games, rebel_spec = job
    docs = []
    for i in range(games):
        rng = random.Random(seed * 7919 + i)
        rebel, _ = make_rebel(rebel_spec, rng, greedy=False, record=False)
        bot, chooser = empire_bot(None, _W['empire_vocab'], rng, record=True)
        chooser.teacher = True
        play_game(_W['scenario'], bot, rebel, rng)
        docs += chooser.documents
    return docs


# -- the driver ---------------------------------------------------------------

def exploration(args, progress: float) -> float:
    """The entropy bonus, `progress` of the way through this run (0 to 1).

    Counted from the start of *this* run, fading to `--entropy-floor` by
    `--entropy-until`. It used to fade over the first 400 steps of a model's
    whole life, a figure copied from the first short experiments, so a side
    resumed from an earlier run never explored at all: both Counterforce runs
    trained the Empire with no bonus, and it never found that a threatened
    garrison can be reinforced (2026-12-26). The floor is there because the
    opponent keeps changing until the end.
    """
    fade = max(0.0, 1 - progress / args.entropy_until) if args.entropy_until > 0 else 0.0
    return args.entropy_floor + (args.entropy - args.entropy_floor) * fade


def standing(summary: dict, side: str, bot: str) -> float:
    """How good a side is for choosing its best version: its worse result of the fixed bot and, if
    there is one, the older GPT. Up is better for either side."""
    keys, sign = ((f"R vs {bot}", "R vs E.old"), 1) if side == "rebel" else ((f"{bot} vs E", "R.old vs E"), -1)
    return min(sign * summary[k]["margin"] for k in keys if k in summary)


class Side_:
    """One learner: weights, optimizer, baseline, snapshots."""

    def __init__(self, name, config, weights, lr, checkpoint=None):
        self.name, self.config = name, config
        self.weights = np.asarray(weights, dtype=float)
        self.adam = KN.Adam(self.weights.size, learning_rate=lr)
        self.rl = {"step": 0, "baseline": 0.0, "scale": 1.0, "games": 0, "best": None}
        if checkpoint and "rl" in checkpoint:
            self.rl.update(checkpoint["rl"])
            self.rl["best"] = None        # a different yardstick from the run it came from
            if "adam" in checkpoint:
                self.adam.load_state(checkpoint["adam"])
                self.adam.learning_rate = lr
        self.initial = self.weights.copy()
        self.snapshots = [self.weights.copy()]

    def update(self, episodes, args, progress: float = 0.0) -> bool:
        episodes = [e for e in episodes if any(d["steps"] for d in e["documents"])]
        if not episodes:
            return False
        self.rl["step"] += 1
        beta = exploration(args, progress)
        KN.zero_grads(self.config)
        KN.set_weights(self.config, self.weights)
        loss, returns = reinforce_loss(self.config, episodes, self.rl["baseline"], self.rl["scale"],
                                       args.gamma, beta)
        loss.backward()
        self.weights = self.adam.step(self.weights, KN.get_grads(self.config))
        self.rl["games"] += len(episodes)
        if returns:
            self.rl["baseline"] = 0.9 * self.rl["baseline"] + 0.1 * stats.mean(returns)
            deviation = stats.pstdev(returns) if len(returns) > 1 else 1.0
            self.rl["scale"] = max(0.5, 0.9 * self.rl["scale"] + 0.1 * max(deviation, 1e-3))
        return True

    def save(self, path: Path, args, model, evaluation=None) -> None:
        record = {"side": self.name, "model": model, "scenario": args.scenario,
                  "overrides": args.overrides, "weights": self.weights.tolist(),
                  "adam": self.adam.state(), "rl": dict(self.rl)}
        if self.name == "empire":
            record["arch"] = args.empire_arch
        if evaluation is not None:
            record["eval"] = evaluation
        path.write_text(json.dumps(record))


def schedule(rebel: Side_, empire: Side_, games: int, rng: random.Random,
             empire_bots=("monoloc", "monolith"), rebel_bots=("mist2", "mist"),
             old_empires=(), old_rebels=()) -> list[tuple]:
    """This step's games: per side, half vs current, a quarter vs snapshots, a quarter vs
    the main fixed bot, plus a smaller eighth against a second fixed bot each side had zero
    training exposure to at all (monolith, mist) -- added after t3sp2 showed R vs monolith
    drifting hard (+9.0 -> +3.2 over the run) while R vs monoloc, the one bot actually in the
    mix, drifted much less. The eighth is additive, not a swap, to keep the bump small."""
    half, quarter, eighth = games // 2, games // 4, max(games // 8, 1)
    matches = []
    for _ in range(half):
        matches.append(("R~E", rebel.weights, empire.weights, True, True))
    for _ in range(quarter):
        matches.append(("R~E.snap", rebel.weights, rng.choice(empire.snapshots), True, False))
        matches.append((f"R~{empire_bots[0]}", rebel.weights, empire_bots[0], True, False))
        matches.append(("R.snap~E", rng.choice(rebel.snapshots), empire.weights, False, True))
        matches.append((f"{rebel_bots[0]}~E", rebel_bots[0], empire.weights, False, True))
    for _ in range(eighth):
        matches.append((f"R~{empire_bots[1]}", rebel.weights, empire_bots[1], True, False))
        matches.append((f"{rebel_bots[1]}~E", rebel_bots[1], empire.weights, False, True))
        if old_empires:
            matches.append(("R~E.old", rebel.weights, rng.choice(old_empires), True, False))
        if old_rebels:
            matches.append(("R.old~E", rng.choice(old_rebels), empire.weights, False, True))
    return matches


def matchups(*pairs) -> list[tuple]:
    """(label, rebel, empire) — "R" and "E" are the current models, "R0"/"E0" the starts."""
    return [(f"{r} vs {e}", r, e) for r, e in pairs]


def yardsticks(pool, pairings, lookup: dict, games: int, seed: int, chunks: int) -> dict:
    """Greedy margins (rebels minus Empire) for each (label, rebel, empire) matchup."""
    jobs, labels = [], []
    for label, r, e in pairings:
        for c in range(chunks):
            jobs.append((lookup.get(r, r), lookup.get(e, e), seed * 1009 + c * 131, games // chunks))
            labels.append(label)
    out: dict[str, list] = {}
    for label, margins in zip(labels, pool.map(eval_task, jobs)):
        out.setdefault(label, []).extend(margins)
    return {k: {"margin": round(stats.mean(v), 3),
                "se": round(stats.pstdev(v) / len(v) ** 0.5, 3),
                "rebels_win": round(sum(m > 0 for m in v) / len(v), 3),
                "level": round(sum(m == 0 for m in v) / len(v), 3)} for k, v in out.items()}


def show(tag: str, summary: dict) -> str:
    return f"{tag}: " + "  ".join(f"{k} {v['margin']:+.2f}±{v['se']:.2f}" for k, v in summary.items())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="selfplay")
    parser.add_argument("--scenario", default="baseline")
    parser.add_argument("--set", action="append", default=["location_value=true"], metavar="KEY=VALUE")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--rebel", required=True, help="the rebels' starting checkpoint (resumed)")
    parser.add_argument("--empire", default=None,
                        help="the Empire's starting checkpoint (resumed); default: clone MonoLoc")
    parser.add_argument("--empire-arch", choices=sorted(ARCHS), default="old",
                        help="old: steered MonoLoc (empire_policy.py). t3: GPT Empire-T3, every "
                             "decision the model's own (empire_t3_policy.py). t3fit: t3, building "
                             "only what supply can feed")
    parser.add_argument("--no-claims", dest="claims", action="store_false",
                        help="old arch only: steer only the resolution and the army (sp30's Empire)")
    parser.add_argument("--empire-n-embd", type=int, default=8, help="width of a newly cloned Empire")
    parser.add_argument("--clone-opponents", default="heuristic,mist2",
                        help="t3 arch only: named Insurgency bots MonoLoc is cloned against")
    parser.add_argument("--clone-teacher", default="monoloc", help="t3 arch only: the Empire bot to clone")
    parser.add_argument("--empire-bots", default="monoloc,monolith",
                        help="the two fixed Empire bots the rebels train and are measured against")
    parser.add_argument("--rebel-bots", default="mist2,mist",
                        help="the two fixed rebel bots the Empire trains and is measured against")
    parser.add_argument("--old-empires", default="",
                        help="Empire checkpoints the rebels also train against; the first is a yardstick")
    parser.add_argument("--old-rebels", default="",
                        help="rebel checkpoints the Empire also trains against; the first is a yardstick")
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--games", type=int, default=32, help="games per side per step")
    parser.add_argument("--lr", type=float, default=0.0008)
    parser.add_argument("--gamma", type=float, default=1.0)
    parser.add_argument("--entropy", type=float, default=0.02)
    parser.add_argument("--entropy-until", type=float, default=0.5,
                        help="share of this run over which the entropy bonus fades to its floor")
    parser.add_argument("--entropy-floor", type=float, default=0.003)
    parser.add_argument("--snapshot-minutes", type=float, default=5.0)
    parser.add_argument("--eval-minutes", type=float, default=5.0)
    parser.add_argument("--eval-games", type=int, default=200)
    parser.add_argument("--corpus-games", type=int, default=2000)
    parser.add_argument("--clone-epochs", type=int, default=6)
    parser.add_argument("--clone-batch", type=int, default=64)
    parser.add_argument("--clone-lr", type=float, default=0.01)
    args = parser.parse_args()
    args.overrides = parse_overrides(args.set)
    empire_bots, rebel_bots = args.empire_bots.split(","), args.rebel_bots.split(",")
    yardstick_pairs = matchups(("R", empire_bots[0]), ("R", empire_bots[1]), (rebel_bots[0], "E"),
                               ("R0", "E"), ("R", "E0"), ("R", "E"))
    old_empires, old_rebels = (["@" + str(Path(p).resolve()) for p in paths.split(",") if p]
                               for paths in (args.old_empires, args.old_rebels))
    yardstick_pairs += [("R vs E.old", "R", e) for e in old_empires[:1]]
    yardstick_pairs += [("R.old vs E", r, "E") for r in old_rebels[:1]]
    reference_pairs = matchups((rebel_bots[0], empire_bots[0]), ("R0", empire_bots[0]))

    out_dir = RUNS / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Log(out_dir / "log.jsonl")
    scenario = load_scenario(args.scenario, **args.overrides)

    arch = ARCHS[args.empire_arch]
    rebel_ck = load_checkpoint(args.rebel)
    rebel_model = rebel_ck["model"]
    empire_ck = load_checkpoint(args.empire) if args.empire else None
    if empire_ck:
        empire_model = empire_ck["model"]
        if args.empire_arch == "old":
            empire_model.setdefault("claims", False)     # checkpoints from before the claims
    else:
        empire_model = arch.default_model(args)

    rebel = Side_("rebel", rebel_config(scenario, **rebel_model), rebel_ck["weights"], args.lr, rebel_ck)
    e_config = arch.new_config(scenario, **empire_model)
    empire_weights = empire_ck["weights"] if empire_ck else KN.get_weights(e_config)

    started = time.time()
    print(f"[{args.name}] rebel {rebel.weights.size} params, empire {KN.get_weights(e_config).size} "
          f"params, {args.workers} workers, {args.overrides}", flush=True)
    log.write(phase="start", args={k: v for k, v in vars(args).items()})

    mp.set_start_method("spawn", force=True)
    with mp.Pool(args.workers, initializer=worker_init,
                 initargs=(args.scenario, args.overrides, rebel_model, empire_model,
                          args.empire_arch)) as pool:

        if empire_ck is None:
            if args.empire_arch == "old":
                print(f"  cloning MonoLoc: {args.corpus_games} games against mist2 and the rebel GPT...",
                      flush=True)
                per = args.corpus_games // (2 * args.workers)
                jobs = [(w, per, "mist2") for w in range(args.workers)]
                jobs += [(100 + w, per, rebel.weights) for w in range(args.workers)]
                documents = [d for chunk in pool.map(teacher_task, jobs) for d in chunk
                            if any(len(s["legal"]) > 1 for s in d["steps"])]
                print(f"  {len(documents)} documents with a real choice", flush=True)
            else:
                # No live-forward-pass teacher-forcing for T3 (nothing wraps MonoLoc to
                # intercept): `empire_t3_corpus.turn_document` reconstructs the document
                # from MonoLoc's completed turn instead, so this needs no pool at all.
                opponents = tuple(args.clone_opponents.split(","))
                print(f"  cloning {args.clone_teacher}: {args.corpus_games} games against "
                      f"{'+'.join(opponents)}...", flush=True)
                key = args.scenario + "".join(f"-{k}={v}" for k, v in sorted(args.overrides.items()))
                documents = empire_t3_cached(key, scenario, args.corpus_games, 0,
                                             args.clone_teacher, opponents)
                print(f"  {len(documents)} documents", flush=True)
            clone_args = SimpleNamespace(clone_lr=args.clone_lr, clone_batch=args.clone_batch,
                                         clone_epochs=args.clone_epochs, model=empire_model,
                                         scenario=args.scenario, overrides=args.overrides)
            (out_dir / "empire").mkdir(exist_ok=True)
            empire_weights = clone(e_config, documents, log, clone_args, out_dir / "empire")

        empire = Side_("empire", e_config, empire_weights, args.lr, empire_ck)

        reference = yardsticks(pool, reference_pairs, {"R0": rebel.initial}, args.eval_games, 0,
                               args.workers)
        log.write(phase="reference", **reference)
        print("  " + show(f"reference ({empire_bots[0]} as the Empire)", reference), flush=True)

        def checkpoint(tag: str, summary: dict | None = None) -> None:
            rebel.save(out_dir / f"rebel_{tag}.json", args, rebel_model, summary)
            empire.save(out_dir / f"empire_{tag}.json", args, empire_model, summary)

        history = {"step": [], "minutes": [], "rebel": [], "empire": []}

        def remember(step: int) -> None:
            """The weights over time, for looking at how they changed (`gpt/inside.py`)."""
            history["step"].append(step)
            history["minutes"].append((time.time() - started) / 60)
            history["rebel"].append(rebel.weights.astype(np.float32))
            history["empire"].append(empire.weights.astype(np.float32))
            np.savez_compressed(out_dir / "history.npz", **{k: np.array(v) for k, v in history.items()})

        def measure(step: int, tag: str | None = None) -> dict:
            lookup = {"R": rebel.weights, "R0": rebel.initial,
                      "E": empire.weights, "E0": empire.initial}
            summary = yardsticks(pool, yardstick_pairs, lookup, args.eval_games, step + 1, args.workers)
            log.write(phase="eval", step=step, tag=tag, minutes=round((time.time() - started) / 60, 2),
                      **summary)
            print("  " + show(f"eval {tag or step}", summary), flush=True)
            for side, model, bot in ((rebel, rebel_model, empire_bots[0]), (empire, empire_model, rebel_bots[0])):
                value = standing(summary, side.name, bot)
                if side.rl["best"] is None or value > side.rl["best"]:
                    side.rl["best"] = value
                    side.save(out_dir / f"{side.name}_best.json", args, model, summary)
            return summary

        measure(0, "initial")
        remember(0)
        rng = random.Random(0)
        deadline = time.time() + args.minutes * 60
        next_snapshot = time.time() + args.snapshot_minutes * 60
        next_eval = time.time() + args.eval_minutes * 60
        step = 0
        timing = {"play": 0.0, "update": 0.0}

        while time.time() < deadline:
            step += 1
            matches = schedule(rebel, empire, args.games, rng, empire_bots, rebel_bots,
                               old_empires, old_rebels)
            rng.shuffle(matches)
            jobs = [(step * 1000 + w, matches[w::args.workers]) for w in range(args.workers)]
            t0 = time.time()
            games = [g for chunk in pool.map(play_task, jobs) for g in chunk]
            t1 = time.time()
            progress = (time.time() - started) / (args.minutes * 60)
            rebel.update([g["rebel"] for g in games if "rebel" in g], args, progress)
            empire.update([g["empire"] for g in games if "empire" in g], args, progress)
            timing["play"] += t1 - t0
            timing["update"] += time.time() - t1

            if step % 10 == 0:
                by: dict[str, list] = {}
                for g in games:
                    by.setdefault(g["label"], []).append(g["final"])
                log.write(phase="rl", step=step, margin={k: round(stats.mean(v), 3) for k, v in by.items()},
                          rounds=round(stats.mean(g["rounds"] for g in games), 2),
                          rebel=dict(rebel.rl), empire=dict(empire.rl),
                          ms_play=round(timing["play"] * 100, 1), ms_update=round(timing["update"] * 100, 1),
                          minutes=round((time.time() - started) / 60, 2))
                margins = "  ".join(f"{k} {stats.mean(v):+5.2f}" for k, v in sorted(by.items()))
                print(f"  step {step:5d} | {margins} | {timing['play'] * 100:4.0f}+{timing['update'] * 100:3.0f} ms | "
                      f"{(time.time() - started) / 60:5.1f} min", flush=True)
            if step % 10 == 0:
                timing = {"play": 0.0, "update": 0.0}

            if time.time() >= next_snapshot:
                rebel.snapshots.append(rebel.weights.copy())
                empire.snapshots.append(empire.weights.copy())
                next_snapshot += args.snapshot_minutes * 60
                remember(step)
                print(f"  snapshot {len(rebel.snapshots) - 1} at step {step}", flush=True)

            if time.time() >= next_eval:
                next_eval += args.eval_minutes * 60
                measure(step)
            checkpoint("latest")

        summary = measure(step, "final")
        checkpoint("final", summary)
        remember(step)

    log.write(phase="done", minutes=round((time.time() - started) / 60, 2), steps=step)
    print(f"[{args.name}] done: {step} steps in {(time.time() - started) / 60:.1f} min -> {out_dir}",
          flush=True)


if __name__ == "__main__":
    main()
