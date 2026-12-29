"""Freeze a trained checkpoint as the weights the PHP bots ship with.

    sim/.venv/bin/python -m gpt.export_weights rebel  gpt/runs/sp30c/rebel_best.json
    sim/.venv/bin/python -m gpt.export_weights empire gpt/runs/sp30c/empire_best.json
    sim/.venv/bin/python -m gpt.export_weights rebel-counterforce  gpt/checkpoints/cf8-rebel.json
    sim/.venv/bin/python -m gpt.export_weights empire-counterforce gpt/checkpoints/cf7-empire-best.json
    npm run build    # compiles gpt/weights/*.json into modules/php/GptWeights.php

Checkpoints live in the gitignored `gpt/runs/`; what ships is copied into
`gpt/weights/<side>.json`, which is tracked, so the weights on BGA are always
reproducible from the repository. Each file carries the architecture, the
matrices by name (as `karpathy_numpy.init_params` names them), the vocabulary
layout the encoding assumes, and where the weights came from with the
evaluation they were chosen on.
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from sim.config import load_scenario

from . import karpathy_numpy as KN
from .empire_policy import new_config as empire_config
from .empire_policy import vocabulary as empire_vocabulary
from .empire_t3_encoding import vocabulary as t3_vocabulary
from .empire_t3_policy import new_config as t3_config
from .encoding import vocabulary as rebel_vocabulary
from .policy import load_checkpoint
from .policy import new_config as rebel_config

WEIGHTS = Path(__file__).resolve().parent / "weights"


def export(side: str, checkpoint_path: str, out: Path | None = None) -> Path:
    checkpoint = load_checkpoint(checkpoint_path)
    model = dict(checkpoint["model"])
    scenario = load_scenario(checkpoint.get("scenario", "baseline"), **checkpoint.get("overrides", {}))
    if scenario.counterforce is not side.endswith("-counterforce"):
        raise SystemExit(f"{checkpoint_path} was not trained under the rules {side} plays")
    # The PHP plays one kind of model a side under Counterforce, and would misread any other.
    if side == "rebel-counterforce" and model.get("encoding") != "pair":
        raise SystemExit("only the pair encoding is ported to PHP for the Counterforce rebels")
    if side == "empire-counterforce" and checkpoint.get("arch") != "t3fit":
        raise SystemExit("only t3fit is ported to PHP for the Counterforce Empire")
    if side.startswith("rebel"):
        config = rebel_config(scenario, **model)
        vocab = rebel_vocabulary(scenario, config["encoding"])
    elif side == "empire-counterforce":
        config = t3_config(scenario, **model)      # the whole turn its own: GPT Empire-T3
        vocab = t3_vocabulary(scenario)
    else:
        model.setdefault("claims", False)
        if not model["claims"]:
            raise SystemExit("only the claiming Empire is ported to PHP")
        config = empire_config(scenario, **model)
        vocab = empire_vocabulary(scenario)
    KN.set_weights(config, checkpoint["weights"])

    record = {
        "side": side,
        "source": str(checkpoint_path),
        "exported": date.today().isoformat(),
        "eval": checkpoint.get("eval"),
        "rl_step": checkpoint.get("rl", {}).get("step"),
        # the strongest card it trained with: it reads a stronger one as that
        "max_card": scenario.max_card_presence,
        "model": {
            "n_embd": config["n_embd"], "n_head": config["n_head"], "n_layer": config["n_layer"],
            "vocab_size": config["vocab_size"], "block_size": config["block_size"],
            **({"encoding": config["encoding"]} if side.startswith("rebel") else {}),
        },
        "vocab": {
            "town_ids": vocab.town_ids, "bos": vocab.bos,
            # T3 calls the same token "none": decline, or an unused march
            "skip": vocab.none if side == "empire-counterforce" else vocab.skip,
            "action_base": vocab.action_base, "size": vocab.size,
        },
        "state_dict": {name: p.data.tolist() for name, p in config["state_dict"].items()},
    }
    out = out or WEIGHTS / f"{side.replace('-', '_')}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, separators=(",", ":")) + "\n")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("side", choices=["rebel", "empire", "rebel-counterforce", "empire-counterforce"])
    parser.add_argument("checkpoint")
    args = parser.parse_args()
    print(export(args.side, args.checkpoint))


if __name__ == "__main__":
    main()
