"""The driver: clone a teacher, then improve on it with policy gradient.

    # a short trial: clone Mist2 starting from September's weights, then 10 minutes of RL
    sim/.venv/bin/python -m gpt.experiment --name trial --init gpt/runs/lowlr/best.json --rl-minutes 10

    # carry on from where that left off, optimizer and baseline included
    sim/.venv/bin/python -m gpt.experiment --name long --init gpt/runs/trial/latest.json \\
        --resume --phases rl --rl-minutes 480

Cloning first costs little, proves the encoding can represent the teacher before
any reinforcement machinery is trusted, and starts policy gradient from a
competent player rather than a random one.

**Every run starts from a checkpoint or from scratch, and writes checkpoints**, so a
short trial is never wasted: its `latest.json` (or `best.json`) is the next run's
`--init`. Checkpoints carry the architecture, the weights, the optimizer's moments
and the policy-gradient baseline. `--init` takes the weights (and the architecture,
which must then match); `--resume` takes the rest too, so the continuation is the
same run, not a restart with a cold optimizer. Changing opponents, learning rate or
teacher between runs is fine; changing the model's size means starting over.

**Checkpoints are chosen on one opponent**, `--select-on`, by greedy margin — what
would ship. The September runs chose on an average over two opponents, which
rewarded farming the weaker one.

Everything goes to `runs/<name>/`: `log.jsonl`, `clone.json`, `best.json`,
`latest.json` and `final.json`.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import statistics as stats
import time
from pathlib import Path

import numpy as np

from sim.config import load_scenario

from . import karpathy_numpy as KN
from .corpus import cached
from .evaluate import evaluate
from .policy import load_checkpoint, new_config
from .train import clone_loss, play_task, reinforce_loss, worker_init

RUNS = Path(__file__).resolve().parent / "runs"


class Log:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = self.path.open("a")

    def write(self, **record) -> None:
        self.handle.write(json.dumps(record, separators=(",", ":")) + "\n")
        self.handle.flush()


def save_checkpoint(path: Path, args, weights, adam=None, rl=None, evaluation=None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"model": args.model, "scenario": args.scenario, "overrides": args.overrides,
              "weights": np.asarray(weights).tolist()}
    if adam is not None:
        record["adam"] = adam.state()
    if rl is not None:
        record["rl"] = rl
    if evaluation is not None:
        record["eval"] = evaluation
    path.write_text(json.dumps(record))


def parse_overrides(pairs: list[str]) -> dict:
    out = {}
    for pair in pairs:
        key, _, raw = pair.partition("=")
        out[key] = json.loads(raw.lower()) if raw.lower() in ("true", "false") else json.loads(raw)
    return out


def parse_opponents(spec: str) -> list[tuple[str, float]]:
    out = []
    for part in spec.split(","):
        name, _, weight = part.partition(":")
        out.append((name.strip(), float(weight or 1)))
    return out


def show(tag: str, summary: dict) -> str:
    return f"{tag}: " + "  ".join(
        f"{k} {v['margin']:+.2f}±{v['se']:.2f} ({v['wins']:.0%})" for k, v in summary.items())


def clone(config, documents, log, args, out_dir):
    """Teacher-forced cross-entropy on the teacher's turns, batched in-process."""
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
    """Policy gradient, with reward-to-go and a running baseline."""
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
            if score > best_score:
                best_score = score
                rl["best"] = score
                save_checkpoint(out_dir / "best.json", args, weights, adam, dict(rl), summary)
        save_checkpoint(out_dir / "latest.json", args, weights, adam, dict(rl))

    return weights


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--name", default="run")
    parser.add_argument("--scenario", default="baseline")
    parser.add_argument("--set", action="append", default=["location_value=true"],
                        metavar="KEY=VALUE", help="scenario override (default: location_value=true)")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--n-embd", type=int, default=8)
    parser.add_argument("--n-head", type=int, default=2)
    parser.add_argument("--n-layer", type=int, default=1)
    parser.add_argument("--phases", default="clone,rl", help="any of clone, rl, comma-separated")
    parser.add_argument("--init", default=None, help="start from a checkpoint's weights")
    parser.add_argument("--resume", action="store_true",
                        help="with --init, also restore the optimizer and the RL baseline")
    parser.add_argument("--teacher", default="mist2")
    parser.add_argument("--opponents", default="monoloc:3,monolith:1",
                        help="Empire bots to train against, name:weight")
    parser.add_argument("--select-on", default="monoloc",
                        help="the opponent whose greedy margin chooses best.json")
    parser.add_argument("--corpus-games", type=int, default=4000)
    parser.add_argument("--clone-epochs", type=int, default=6)
    parser.add_argument("--clone-batch", type=int, default=64)
    parser.add_argument("--clone-lr", type=float, default=0.01)
    parser.add_argument("--rl-minutes", type=float, default=60.0)
    parser.add_argument("--rl-games", type=int, default=4, help="episodes per worker per step")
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
                 initargs=(args.scenario, args.overrides, args.model, args.opponents_spec)) as pool:

        reference = evaluate(pool, args.teacher, args.eval_games, args.opponent_names, seed=0,
                             modes=(False,))
        log.write(phase="reference", teacher=args.teacher, **reference)
        print("  " + show(f"{args.teacher} (reference)", reference), flush=True)

        before = evaluate(pool, weights, args.eval_games, args.opponent_names, modes=(True,))
        log.write(phase="eval", step=0, tag="initial", **before)
        print("  " + show("initial", before), flush=True)

        if "clone" in phases:
            print(f"  corpus: {args.teacher} against {'+'.join(args.opponent_names)}, "
                  f"{args.corpus_games} games (cached after the first time)...", flush=True)
            documents = cached(args.scenario + "".join(f"-{k}={v}" for k, v in sorted(args.overrides.items())),
                               scenario, args.corpus_games, 1, args.teacher, tuple(args.opponent_names))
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
