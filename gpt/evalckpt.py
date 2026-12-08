"""Evaluate saved checkpoints against each Empire bot, with more games than a run does.

    sim/.venv/bin/python -m gpt.evalckpt gpt/runs/trial/best.json gpt/runs/trial/final.json

Each checkpoint is measured on its own architecture and the scenario it was
trained on (location value on, for anything this branch made). The teacher is
measured on the same games, for the reference line.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
from pathlib import Path

from .evaluate import evaluate
from .experiment import show
from .policy import load_checkpoint
from .train import worker_init


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoints", nargs="+")
    parser.add_argument("--games", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--opponents", default="monoloc,monolith")
    parser.add_argument("--teacher", default="mist2")
    args = parser.parse_args()
    opponents = [o.strip() for o in args.opponents.split(",")]

    mp.set_start_method("spawn", force=True)
    rows = {}
    for path in args.checkpoints:
        ck = load_checkpoint(path)
        model = dict(ck["model"])
        model.setdefault("n_layer", 1)
        scenario = ck.get("scenario", "baseline")
        # September's checkpoints predate location value and carry no overrides
        overrides = ck.get("overrides", {"location_value": True})
        with mp.Pool(args.workers, initializer=worker_init,
                     initargs=(scenario, overrides, model, [])) as pool:
            if args.teacher and args.teacher not in rows:
                rows[args.teacher] = evaluate(pool, args.teacher, args.games, opponents, modes=(False,))
                print(show(f"{args.teacher:24s}", rows[args.teacher]), flush=True)
            name = Path(path).parent.name + "/" + Path(path).stem
            rows[name] = evaluate(pool, ck["weights"], args.games, opponents, seed=4409)
            print(show(f"{name:24s}", rows[name]), flush=True)

    out = Path(__file__).resolve().parent / "runs" / "checkpoints.json"
    out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
