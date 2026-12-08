"""The Empire's two strategic choices as a GPT, with MonoLoc doing the rest.

MonoLoc's turn is mostly mechanical once two things are settled: **which
location to resolve** and **where the army goes**. Claims, builds, gathering
and pickets follow from those by rule, and the claims are the part we already
know work. So the GPT makes exactly those two choices and nothing else — two
tokens a turn — and MonoLoc carries them out. That keeps the action space
smaller than the rebels' four, and it means the GPT cannot make a mess of the
supply network, at the cost of never discovering anything MonoLoc's mechanics
do not allow (splitting the army, say).

The sequence for one Empire turn, `block_size` 14:

    pos  0      BOS
    pos  1..12  one token per location, in map order — the board as the turn begins
    pos 13      the resolve choice, fed back in so the army choice can see it
                <- the resolve choice is read from the logits at pos 12
                <- the army choice from the logits at pos 13

**Only what the Empire may know goes in.** An open location's token carries the
*worst* its pile could be — face-up cards at their value, face-down cards at the
best card in the deck — which is MonoLoc's own `worst_case`, and the troops
standing there. Never the hidden cards' real values.

**Both choices are masked to what MonoLoc could carry out.** The resolution is
one of the certain wins, or none. A gamble is left out on purpose: the bot
applies its resolution to a copy of the board before planning the rest of the
turn, and on a gamble that copy would have to know how the hidden cards fall.
The army may stay or step to any neighbour.
"""

from __future__ import annotations

import math
import random
import statistics
from dataclasses import dataclass, field

from sim.bots import Mist2Insurgency, MonoLocEmpire
from sim.config import load_scenario
from sim.engine import GameState, Side, play_game, winner

from .optim import Adam
from .scalar import get_weights, params, set_weights, take_grads
from .shim import K

WORST_BINS = 5   # worst-case pile presence 0, 1, 2, 3, 4+
TROOP_BINS = 5   # troops 0, 1, 2, 3, 4+


def _bin(value: int, bins: int) -> int:
    return min(max(value, 0), bins - 1)


def scenario():
    """The game this is trained for: baseline with location value on (option 103)."""
    return load_scenario("baseline", location_value=True)


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------

class Vocabulary:
    """Token ids, laid out in blocks so the conversions are arithmetic."""

    def __init__(self, town_ids: list[str]):
        self.town_ids = list(town_ids)
        n = len(self.town_ids)
        self.n_open = WORST_BINS * TROOP_BINS
        self.won_empire = self.n_open
        self.won_rebels = self.n_open + 1
        self.action_base = self.n_open + 2      # one action token per location
        self.skip = self.action_base + n        # "resolve nothing"
        self.bos = self.skip + 1
        self.size = self.bos + 1
        self.block_size = 1 + n + 1

    def town_token(self, state: GameState, town_id: str) -> int:
        town = state.towns[town_id]
        if town.resolved:
            return self.won_empire if town.winner is Side.EMPIRE else self.won_rebels
        worst = MonoLocEmpire.worst_case(state, town)
        return _bin(worst, WORST_BINS) * TROOP_BINS + _bin(town.troops, TROOP_BINS)

    def prompt(self, state: GameState) -> list[int]:
        return [self.bos] + [self.town_token(state, tid) for tid in self.town_ids]

    def action(self, town_id: str | None) -> int:
        return self.skip if town_id is None else self.action_base + self.town_ids.index(town_id)

    def town_of(self, token: int) -> str | None:
        return None if token == self.skip else self.town_ids[token - self.action_base]

    def describe(self, token: int) -> str:
        """A token in words, for reading sequences in the notebook."""
        if token == self.bos:
            return "BOS"
        if token == self.skip:
            return "SKIP"
        if token == self.won_empire:
            return "won:E"
        if token == self.won_rebels:
            return "won:R"
        if token >= self.action_base:
            return "->" + self.town_ids[token - self.action_base]
        worst, troops = divmod(token, TROOP_BINS)
        return f"p{worst}t{troops}"


def vocabulary(scenario_) -> Vocabulary:
    return Vocabulary([t.id for t in scenario_.map.towns])


def new_config(scenario_, n_embd: int = 8, n_head: int = 2, n_layer: int = 1,
               seed: int | None = 0) -> dict:
    vocab = vocabulary(scenario_)
    config = K.CONFIG_DEFAULTS.copy()
    config.update(vocab_size=vocab.size, BOS=vocab.bos, block_size=vocab.block_size,
                  n_embd=n_embd, n_head=n_head, n_layer=n_layer)
    K.init_params(config, seed)
    return config


# ---------------------------------------------------------------------------
# MonoLoc with its two choices handed out
# ---------------------------------------------------------------------------

class SteeredMonoLoc(MonoLocEmpire):
    """MonoLoc, asking a chooser for the resolution and the army's destination.

    With no chooser it is MonoLoc exactly. A chooser sees the options and what
    MonoLoc would have picked, and returns one of the options.
    """

    def __init__(self, chooser=None, rng: random.Random | None = None):
        super().__init__(rng)
        self.chooser = chooser

    def choose(self, state: GameState):
        if self.chooser is not None:
            self.chooser.begin(state)
        return super().choose(state)

    def _resolution(self, board: GameState) -> str | None:
        default = super()._resolution(board)
        if self.chooser is None:
            return default
        presence = board.scenario.unit.presence
        certain = sorted(
            t.id for t in board.unresolved
            if t.troops > 0 and t.troops * presence >= self.worst_case(board, t)
        )
        return self.chooser.resolve([None] + certain, default)

    def _march_the_army(self, board, army, available, commit) -> str:
        if self.chooser is None:
            return super()._march_the_army(board, army, available, commit)

        # What MonoLoc would do, worked out on a copy so nothing is committed.
        shadow = board.clone()

        def dry_commit(src: str, dst: str, quantity: int) -> bool:
            if quantity <= 0 or quantity > available(src):
                return False
            shadow.towns[src].troops -= quantity
            shadow.towns[dst].troops += quantity
            return True

        default = super()._march_the_army(shadow, army, available, dry_commit)
        options = [army] + sorted(board.towns[army].neighbors)
        chosen = self.chooser.army(options, default)

        if chosen == default:
            # Exactly MonoLoc's move, retreats and all.
            return super()._march_the_army(board, army, available, commit)
        if chosen == army:
            return army
        here = board.towns[army]
        keep = 1 if (here.resolved and here.winner is Side.EMPIRE) else 0
        moving = available(army) - keep
        if moving > 0 and commit(army, chosen, moving):
            return chosen
        return army


# ---------------------------------------------------------------------------
# Choosers
# ---------------------------------------------------------------------------

@dataclass
class Turn:
    """One Empire turn written down: the prompt and each decision in order."""
    prompt: list[int]
    decisions: list[tuple[list[int], int]] = field(default_factory=list)  # (legal, chosen)


class Recorder:
    """Plays MonoLoc's own choices and writes each turn down — the teacher."""

    def __init__(self, vocab: Vocabulary):
        self.vocab = vocab
        self.turns: list[Turn] = []

    def begin(self, state: GameState) -> None:
        self.turns.append(Turn(self.vocab.prompt(state)))

    def _note(self, options, default):
        legal = [self.vocab.action(o) for o in options]
        self.turns[-1].decisions.append((legal, self.vocab.action(default)))
        return default

    resolve = _note
    army = _note


class GptChooser:
    """The GPT's choices, sampled (or greedy), with log-probabilities kept for training."""

    def __init__(self, config: dict, vocab: Vocabulary, rng: random.Random | None = None,
                 greedy: bool = False, record: bool = False):
        self.config, self.vocab = config, vocab
        self.rng = rng or random.Random()
        self.greedy, self.record = greedy, record
        self.logps: list = []          # Values, one per real (non-forced) choice
        self.entropies: list = []

    def begin(self, state: GameState) -> None:
        n_layer = self.config['n_layer']
        self.keys = [[] for _ in range(n_layer)]
        self.values = [[] for _ in range(n_layer)]
        tokens = self.vocab.prompt(state)
        for pos, token in enumerate(tokens):
            self.logits = K.gpt(self.config, token, pos, self.keys, self.values)
        self.pos = len(tokens)

    def _pick(self, options, _default):
        legal = [self.vocab.action(o) for o in options]
        if len(legal) == 1:
            token = legal[0]          # forced: nothing to learn, nothing to record
        else:
            probs = K.softmax([self.logits[t] for t in legal])
            weights = [p.data for p in probs]
            if self.greedy:
                i = max(range(len(legal)), key=lambda j: weights[j])
            else:
                i = self.rng.choices(range(len(legal)), weights=weights)[0]
            if self.record:
                self.logps.append(probs[i].log())
                self.entropies.append(-sum(p * p.log() for p in probs))
            token = legal[i]
        # Feed the choice back in, so the next decision can see it.
        if self.pos < self.config['block_size']:
            self.logits = K.gpt(self.config, token, self.pos, self.keys, self.values)
            self.pos += 1
        return options[legal.index(token)]

    resolve = _pick
    army = _pick


# ---------------------------------------------------------------------------
# Corpus, losses, training
# ---------------------------------------------------------------------------

def teacher_corpus(games: int, seed: int = 0) -> list[Turn]:
    """MonoLoc's turns against Mist2, written down as token sequences."""
    sc = scenario()
    vocab = vocabulary(sc)
    turns: list[Turn] = []
    for g in range(games):
        rng = random.Random(seed + g)
        recorder = Recorder(vocab)
        play_game(sc, SteeredMonoLoc(recorder, rng), Mist2Insurgency(rng), rng)
        turns += recorder.turns
    return turns


def clone_loss(config: dict, turn: Turn):
    """Teacher-forced cross-entropy over one turn's real choices.

    Returns (summed loss as a Value or None, number of real choices, how many
    of those the model's top pick agreed with). The board positions carry no
    loss — they are given, not predicted — and a forced choice carries none
    either, since its probability is 1 whatever the weights.
    """
    n_layer = config['n_layer']
    keys = [[] for _ in range(n_layer)]
    values = [[] for _ in range(n_layer)]
    for pos, token in enumerate(turn.prompt):
        logits = K.gpt(config, token, pos, keys, values)
    pos = len(turn.prompt)

    terms, agreed = [], 0
    for i, (legal, chosen) in enumerate(turn.decisions):
        if i > 0:
            logits = K.gpt(config, turn.decisions[i - 1][1], pos, keys, values)
            pos += 1
        if len(legal) == 1:
            continue
        probs = K.softmax([logits[t] for t in legal])
        terms.append(-probs[legal.index(chosen)].log())
        best = max(range(len(legal)), key=lambda j: probs[j].data)
        agreed += legal[best] == chosen
    if not terms:
        return None, 0, 0
    return sum(terms), len(terms), agreed


def clone(config: dict, turns: list[Turn], steps: int, batch: int = 32,
          lr: float = 0.01, seed: int = 0, log_every: int = 10) -> list[dict]:
    """Minimise clone_loss with Adam. Returns a history to plot."""
    rng = random.Random(seed)
    useful = [t for t in turns if any(len(legal) > 1 for legal, _ in t.decisions)]
    opt = Adam(len(params(config)), lr=lr)
    history = []
    for step in range(steps):
        sample = rng.sample(useful, min(batch, len(useful)))
        total, n, agreed = None, 0, 0
        for turn in sample:
            loss, k, a = clone_loss(config, turn)
            if loss is None:
                continue
            total = loss if total is None else total + loss
            n, agreed = n + k, agreed + a
        (total / n).backward()
        grads = take_grads(config)
        set_weights(config, opt.step(get_weights(config), grads, lr_scale=1 - step / steps))
        history.append({"step": step, "loss": total.data / n, "agree": agreed / n})
        if log_every and step % log_every == 0:
            print(f"step {step:4d}  loss {total.data / n:.3f}  agree {agreed / n:.0%}")
    return history


def margin(state: GameState) -> int:
    return state.scores[Side.EMPIRE] - state.scores[Side.INSURGENCY]


def evaluate(make_empire, games: int = 50, seed: int = 10_000) -> dict:
    """Play the Empire made by `make_empire(rng)` against Mist2."""
    sc = scenario()
    wins, margins = 0, []
    for g in range(games):
        rng = random.Random(seed + g)
        state = play_game(sc, make_empire(rng), Mist2Insurgency(rng), rng)
        wins += winner(state) is Side.EMPIRE
        margins.append(margin(state))
    return {"win": wins / games, "margin": statistics.mean(margins)}


def reinforce(config: dict, steps: int, batch: int = 8, lr: float = 0.002,
              entropy: float = 0.01, seed: int = 0, log_every: int = 1) -> list[dict]:
    """REINFORCE against Mist2: push up the choices made in games that went well.

    The reward is the final margin, Empire minus rebels. Each game's advantage
    is its margin less the batch mean, over the batch's standard deviation, and
    every real choice in that game shares it — a game is one number, so credit
    cannot be split more finely than that without a model of the turns.
    """
    sc = scenario()
    vocab = vocabulary(sc)
    opt = Adam(len(params(config)), lr=lr)
    rng = random.Random(seed)
    history = []
    for step in range(steps):
        episodes = []
        for _ in range(batch):
            game_rng = random.Random(rng.randrange(1 << 30))
            chooser = GptChooser(config, vocab, rng=random.Random(rng.randrange(1 << 30)), record=True)
            state = play_game(sc, SteeredMonoLoc(chooser, game_rng), Mist2Insurgency(game_rng), game_rng)
            episodes.append((margin(state), winner(state) is Side.EMPIRE, chooser))

        margins = [m for m, _, _ in episodes]
        mean = statistics.mean(margins)
        sd = statistics.pstdev(margins) or 1.0
        terms, n = [], 0
        for m, _, chooser in episodes:
            advantage = (m - mean) / sd
            for logp, h in zip(chooser.logps, chooser.entropies):
                terms.append(-advantage * logp - entropy * h)
                n += 1
        if n:
            (sum(terms) / n).backward()
            set_weights(config, opt.step(get_weights(config), take_grads(config)))
        history.append({"step": step, "margin": mean,
                        "win": sum(w for _, w, _ in episodes) / batch, "choices": n})
        if log_every and step % log_every == 0:
            print(f"step {step:3d}  batch margin {mean:+.2f}  wins {history[-1]['win']:.0%}  choices {n}")
    return history
