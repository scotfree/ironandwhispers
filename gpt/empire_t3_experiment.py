"""The driver for GPT Empire-T3: clone a teacher Empire, then policy gradient
against a named mix of Insurgency opponents.

    sim/.venv/bin/python -m gpt.empire_t3_experiment --name empire-t3 \\
        --opponents gpt_rebel:1,heuristic:1,random:1 \\
        --gpt-rebel-checkpoint gpt/runs/container-smoke-seed/rebel_seed.json \\
        --rl-minutes 60

Mirrors `experiment.py` exactly, side-swapped: the teacher is an Empire bot
(default MonoLoc, for the clone corpus only), opponents are named Insurgency
bots plus the one special name `gpt_rebel` (a frozen, greedy rebel GPT loaded
from `--gpt-rebel-checkpoint` — it never trains here). `Log`, `save_checkpoint`,
`parse_overrides`, `parse_opponents` and `show` are pure utilities with no side
baked in, reused directly from `experiment.py`; `clone_loss`/`reinforce_loss`
are reused from `train.py` for the same reason. Only the opponents, the game
loop and the policy itself (`empire_t3_train.py`, `empire_t3_policy.py`) are
new — see `empire_t3_encoding.py` for what the model can and cannot see or do.
"""

from __future__ import annotations

import argparse
import multiprocessing as mp
import random
import statistics as stats
import time
from pathlib import Path

from sim.config import load_scenario

from . import karpathy_numpy as KN
from .empire_t3_corpus import cached
from .empire_t3_evaluate import evaluate
from .empire_t3_policy import new_config
from .empire_t3_train import play_task, worker_init
from .experiment import Log, parse_opponents, parse_overrides, save_checkpoint, show
from .policy import load_checkpoint
from .train import clone_loss, reinforce_loss

RUNS = Path(__file__).resolve().parent / "runs"


def clone(config, documents, log, args, out_dir):
    weights = KN.get_weights(config)
    adam = KN.Adam(weights.size, learning_rate=args.clone_lr)
    batch = args.clone_batch
    steps_per_epoch = max(1, len(documents) // batch)
    total = steps_per_epoch * args.clone_epochs
    rng = random.Random(0)

    step = 0
    started = time.time()
    for epoch in range(args.clone_epochs):
        order = list(range(len(documents)))
        rng.shuffle(order)
        for index in range(steps_per_epoch):
            picked = [documents[i] for i in order[index * batch:(index + 1) * batch]]
            KN.zero_grads(config)
            loss, accuracy, _ = clone_loss(config, picked)
            loss.backward()
            step += 1
            weights = adam.step(weights, KN.get_grads(config), lr_scale=1 - step / total)
            KN.set_weights(config, weights)
            if step % 50 == 0 or step == total:
                log.write(phase="clone", step=step, epoch=epoch, loss=round(float(loss.data), 4),
                          accuracy=round(accuracy, 4), elapsed=round(time.time() - started, 1))
                print(f"  clone {step:5d}/{total} loss {float(loss.data):.3f} acc {accuracy:.1%}",
                      flush=True)

    save_checkpoint(out_dir / "clone.json", args, weights, adam)
    return weights


def reinforce(pool, config, weights, log, args, out_dir, resume_from: dict | None):
    adam = KN.Adam(weights.size, learning_rate=args.rl_lr)
    rl = {"step": 0, "baseline": 0.0, "scale": 1.0, "games": 0, "best": None}
    if resume_from and "rl" in resume_from:
        rl.update(resume_from["rl"])
        if "adam" in resume_from:
            adam.load_state(resume_from["adam"])
            adam.learning_rate = args.rl_lr
        print(f"  resuming at RL step {rl['step']}, {rl['games']} games, baseline {rl['baseline']:+.2f}",
              flush=True)

    deadline = time.time() + args.rl_minutes * 60
    best_score = rl["best"] if rl["best"] is not None else -99.0
    started = time.time()
    first = rl["step"]

    while time.time() < deadline:
        rl["step"] += 1
        step = rl["step"]
        beta = args.entropy * max(0.0, 1 - step / max(1, args.entropy_steps))
        jobs = [(weights, step * 1000 + w, args.rl_games) for w in range(args.workers)]
        episodes = [e for chunk in pool.map(play_task, jobs) for e in chunk]

        KN.zero_grads(config)
        KN.set_weights(config, weights)
        loss, returns = reinforce_loss(config, episodes, rl["baseline"], rl["scale"],
                                       args.gamma, beta)
        loss.backward()
        weights = adam.step(weights, KN.get_grads(config))
        KN.set_weights(config, weights)
        rl["games"] += len(episodes)

        if returns:
            mean = stats.mean(returns)
            deviation = stats.pstdev(returns) if len(returns) > 1 else 1.0
            rl["baseline"] = 0.9 * rl["baseline"] + 0.1 * mean
            rl["scale"] = max(0.5, 0.9 * rl["scale"] + 0.1 * max(deviation, 1e-3))

        if step % 10 == 0:
            by = {}
            for e in episodes:
                by.setdefault(e["opponent"], []).append(e["final"])
            log.write(phase="rl", step=step, games=rl["games"],
                      margin={k: round(stats.mean(v), 3) for k, v in by.items()},
                      rounds=round(stats.mean(e["rounds"] for e in episodes), 2),
                      baseline=round(rl["baseline"], 3), scale=round(rl["scale"], 3),
                      entropy_beta=round(beta, 4), elapsed=round(time.time() - started, 1))
            margins = "  ".join(f"{k} {stats.mean(v):+5.2f}" for k, v in sorted(by.items()))
            print(f"  rl {step:5d} | {rl['games']:7d} games | {margins} | "
                  f"{(time.time() - started) / 60:5.1f} min", flush=True)

        if (step - first) % args.eval_every == 0:
            summary = evaluate(pool, weights, args.eval_games, args.opponent_names,
                               seed=step, modes=(True,))
            log.write(phase="eval", step=step, **summary)
            print("  " + show(f"eval at {step}", summary), flush=True)
            score = summary[f"greedy/{args.select_on}"]["margin"]
            # a falling margin is the Empire doing better: lower is the new best
            if score < best_score:
                best_score = score
                rl["best"] = score
                save_checkpoint(out_dir / "best.json", args, weights, adam, dict(rl), summary)
        save_checkpoint(out_dir / "latest.json", args, weights, adam, dict(rl))

    return weights


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="empire-t3")
    parser.add_argument("--scenario", default="baseline")
    parser.add_argument("--set", action="append", default=["location_value=true"],
                        metavar="KEY=VALUE")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--n-embd", type=int, default=8)
    parser.add_argument("--n-head", type=int, default=2)
    parser.add_argument("--n-layer", type=int, default=1)
    parser.add_argument("--phases", default="clone,rl", help="any of clone, rl, comma-separated")
    parser.add_argument("--init", default=None, help="start from a checkpoint's weights")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--teacher", default="monoloc", help="Empire bot the clone corpus is drawn from")
    parser.add_argument("--opponents", default="gpt_rebel:1,heuristic:1,random:1",
                        help="Insurgency opponents to train against, name:weight")
    parser.add_argument("--gpt-rebel-checkpoint",
                        default="gpt/runs/container-smoke-seed/rebel_seed.json",
                        help="weights for the frozen 'gpt_rebel' opponent")
    parser.add_argument("--select-on", default="gpt_rebel",
                        help="the opponent whose greedy margin chooses best.json")
    parser.add_argument("--corpus-games", type=int, default=2000)
    parser.add_argument("--clone-epochs", type=int, default=6)
    parser.add_argument("--clone-batch", type=int, default=64)
    parser.add_argument("--clone-lr", type=float, default=0.01)
    parser.add_argument("--rl-minutes", type=float, default=60.0)
    parser.add_argument("--rl-games", type=int, default=4)
    parser.add_argument("--rl-lr", type=float, default=0.0008)
    parser.add_argument("--gamma", type=float, default=1.0)
    parser.add_argument("--entropy", type=float, default=0.02)
    parser.add_argument("--entropy-steps", type=int, default=400)
    parser.add_argument("--eval-every", type=int, default=50)
    parser.add_argument("--eval-games", type=int, default=200)
    args = parser.parse_args()

    args.overrides = parse_overrides(args.set)
    args.opponents_spec = parse_opponents(args.opponents)
    args.opponent_names = [name for name, _ in args.opponents_spec]
    if args.select_on not in args.opponent_names:
        args.opponent_names.append(args.select_on)
    phases = {p.strip() for p in args.phases.split(",") if p.strip()}

    checkpoint = load_checkpoint(args.init) if args.init else None
    if checkpoint:
        args.model = checkpoint["model"]
        args.model.setdefault("n_layer", 1)
    else:
        args.model = dict(n_embd=args.n_embd, n_head=args.n_head, n_layer=args.n_layer, seed=0)

    out_dir = RUNS / args.name
    out_dir.mkdir(parents=True, exist_ok=True)
    log = Log(out_dir / "log.jsonl")

    scenario = load_scenario(args.scenario, **args.overrides)
    config = new_config(scenario, **args.model)
    if checkpoint:
        KN.set_weights(config, checkpoint["weights"])
    weights = KN.get_weights(config)
    started = time.time()

    print(f"[{args.name}] {weights.size} params, vocab {config['vocab_size']}, "
          f"block {config['block_size']}, {args.workers} workers, {args.overrides}", flush=True)
    log.write(phase="start", params=int(weights.size), args={
        k: v for k, v in vars(args).items() if k not in ("opponents_spec",)})

    mp.set_start_method("spawn", force=True)
    with mp.Pool(args.workers, initializer=worker_init,
                 initargs=(args.scenario, args.overrides, args.model, args.opponents_spec,
                          args.gpt_rebel_checkpoint)) as pool:

        reference = evaluate(pool, args.teacher, args.eval_games, args.opponent_names, seed=0,
                             modes=(False,))
        log.write(phase="reference", teacher=args.teacher, **reference)
        print("  " + show(f"{args.teacher} (reference)", reference), flush=True)

        before = evaluate(pool, weights, args.eval_games, args.opponent_names, modes=(True,))
        log.write(phase="eval", step=0, tag="initial", **before)
        print("  " + show("initial", before), flush=True)

        if "clone" in phases:
            print(f"  corpus: {args.teacher} against {'+'.join(n for n in args.opponent_names if n != 'gpt_rebel')}, "
                  f"{args.corpus_games} games (cached after the first time)...", flush=True)
            clone_opponents = tuple(n for n in args.opponent_names if n != "gpt_rebel") or ("heuristic",)
            documents = cached(
                args.scenario + "".join(f"-{k}={v}" for k, v in sorted(args.overrides.items())),
                scenario, args.corpus_games, 1, args.teacher, clone_opponents)
            print(f"  {len(documents)} documents", flush=True)
            weights = clone(config, documents, log, args, out_dir)
            cloned = evaluate(pool, weights, args.eval_games, args.opponent_names, modes=(True,))
            log.write(phase="eval", step=0, tag="cloned", **cloned)
            print("  " + show("cloned", cloned), flush=True)

        if "rl" in phases and args.rl_minutes > 0:
            resume_from = checkpoint if (checkpoint and args.resume) else None
            weights = reinforce(pool, config, weights, log, args, out_dir, resume_from)

        final = evaluate(pool, weights, args.eval_games * 2, args.opponent_names, seed=999)
        log.write(phase="eval", step=-1, tag="final", **final)
        save_checkpoint(out_dir / "final.json", args, weights, evaluation=final)
        print("  " + show("final", final), flush=True)

    log.write(phase="done", minutes=round((time.time() - started) / 60, 2))
    print(f"[{args.name}] done in {(time.time() - started) / 60:.1f} min -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
