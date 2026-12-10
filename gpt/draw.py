"""Pictures for the notebooks: the board, a turn drawn on it, a token sequence, a pipeline.

Nothing here affects play; it exists so `notebooks/gpt_selfplay.ipynb` can show
a position rather than print one. Colours follow the client: Empire purple,
rebels green, presence gold.
"""

from __future__ import annotations

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

from sim.engine import GameState, Side, town_production, town_supply

EMPIRE = "#6b3fa0"
REBELS = "#2e7d4f"
GOLD = "#c9a227"
OPEN = "#f4f1ea"
INK = "#222222"


def _layout(state: GameState):
    """Town centres scaled so neighbouring tiles are one unit apart, y downwards."""
    towns = state.scenario.map.towns
    xs = sorted({t.x for t in towns})
    ys = sorted({t.y for t in towns})
    step_x = min((b - a for a, b in zip(xs, xs[1:])), default=1) or 1
    step_y = min((b - a for a, b in zip(ys, ys[1:])), default=1) or 1
    return {t.id: ((t.x - xs[0]) / step_x, (t.y - ys[0]) / step_y) for t in towns}


def board(state: GameState, ax=None, title: str | None = None, viewer: Side | None = None,
          resolve: str | None = None, gamble: bool = False,
          moves=(), placements: dict | None = None, produce: dict | None = None,
          size: float = 1.0):
    """Draw the board, and optionally one turn on it.

    `viewer` hides what that side may not see: the Empire sees pile heights, not
    values. `moves` are (from, to, count) arrows; `placements` maps a town to
    the presence values of cards being placed there; `produce` maps a town to
    troops built; `resolve` outlines the town being resolved (dashed if a gamble).
    """
    pos = _layout(state)
    width = max(x for x, _ in pos.values()) + 1
    height = max(y for _, y in pos.values()) + 1
    if ax is None:
        _, ax = plt.subplots(figsize=(2.1 * width * size, 2.1 * height * size))
    ax.set_xlim(-0.1, width + 0.1)
    ax.set_ylim(height + 0.1, -0.35 if title else -0.1)
    ax.set_aspect("equal")
    ax.axis("off")
    if title:
        ax.text(width / 2, -0.2, title, ha="center", va="center", fontsize=11, weight="bold")

    for town_id, (x, y) in pos.items():
        town = state.towns[town_id]
        face = OPEN
        if town.resolved:
            face = "#e2d8f0" if town.winner is Side.EMPIRE else "#d5ecdd"
        ax.add_patch(Rectangle((x + 0.03, y + 0.03), 0.94, 0.94, facecolor=face,
                               edgecolor=INK, linewidth=1.0))
        label = state.scenario.map.towns[[t.id for t in state.scenario.map.towns].index(town_id)].label
        ax.text(x + 0.08, y + 0.14, label, fontsize=8.5, weight="bold", va="center")
        ax.text(x + 0.92, y + 0.88,
                ("⚒ " if town_production(state, town_id) else "") + f"supply {town_supply(state, town_id)}",
                fontsize=6.5, ha="right", va="center", color="#777")
        if town.resolved:
            who = "Empire" if town.winner is Side.EMPIRE else "Rebels"
            ax.text(x + 0.08, y + 0.76, f"won: {who}", ha="left", va="center", fontsize=7.5,
                    color=EMPIRE if town.winner is Side.EMPIRE else REBELS)
        # troops, right side
        if town.troops:
            ax.add_patch(plt.Circle((x + 0.84, y + 0.47), 0.11, color=EMPIRE))
            ax.text(x + 0.84, y + 0.47, str(town.troops), color="white", ha="center",
                    va="center", fontsize=9, weight="bold")
        # cards, left side: face-down height, face-up values
        if town.pile or town.revealed:
            if viewer is Side.EMPIRE:
                down = f"down ×{len(town.pile)} = ?" if town.pile else ""
            else:
                down = f"down ×{len(town.pile)} = {sum(c.presence for c in town.pile)}" if town.pile else ""
            up = (f"up {'+'.join(str(c.presence) for c in town.revealed)}" if town.revealed else "")
            ax.text(x + 0.06, y + 0.40, down, fontsize=7, color=REBELS, va="center")
            ax.text(x + 0.06, y + 0.60, up, fontsize=7, color=REBELS, va="center")
        if produce and produce.get(town_id):
            ax.text(x + 0.80, y + 0.68, f"+{produce[town_id]} built", fontsize=7, ha="center",
                    color=EMPIRE)
        if placements and placements.get(town_id):
            cards = placements[town_id]
            ax.add_patch(FancyBboxPatch((x + 0.08, y + 0.72), 0.42, 0.13, boxstyle="round,pad=0.01",
                                        facecolor=GOLD, edgecolor="none", alpha=0.9))
            ax.text(x + 0.29, y + 0.785, "+" + " ".join(str(c) for c in cards), fontsize=8,
                    ha="center", va="center")
        if resolve == town_id:
            ax.add_patch(Rectangle((x + 0.01, y + 0.01), 0.98, 0.98, fill=False, edgecolor="#c62828",
                                   linewidth=3, linestyle="--" if gamble else "-"))

    for src, dst, count in moves:
        (x1, y1), (x2, y2) = pos[src], pos[dst]
        arrow = FancyArrowPatch((x1 + 0.5, y1 + 0.5), (x2 + 0.5, y2 + 0.5), arrowstyle="-|>",
                                mutation_scale=16, color=EMPIRE, linewidth=2.2, alpha=0.8,
                                shrinkA=14, shrinkB=14)
        ax.add_patch(arrow)
        ax.text((x1 + x2) / 2 + 0.5, (y1 + y2) / 2 + 0.43, str(count), color=EMPIRE, ha="center",
                fontsize=9, weight="bold",
                bbox=dict(boxstyle="round,pad=0.1", facecolor="white", edgecolor="none"))
    return ax


def tokens(sequence, describe, ax=None, colours=None, title=None, width=0.95):
    """A token sequence as a strip of labelled cells, position numbers underneath."""
    n = len(sequence)
    if ax is None:
        _, ax = plt.subplots(figsize=(0.78 * n, 1.25))
    for i, token in enumerate(sequence):
        colour = (colours or {}).get(i, "#eeeeee")
        ax.add_patch(Rectangle((i, 0), width, 1, facecolor=colour, edgecolor=INK, linewidth=0.6))
        ax.text(i + width / 2, 0.62, describe(token), ha="center", va="center", fontsize=7)
        ax.text(i + width / 2, 0.25, str(token), ha="center", va="center", fontsize=7, color="#555")
        ax.text(i + width / 2, -0.25, str(i), ha="center", va="center", fontsize=6, color="#888")
    ax.set_xlim(-0.1, n + 0.1)
    ax.set_ylim(-0.5, 1.4 if title else 1.1)
    if title:
        ax.text(0, 1.2, title, fontsize=9, weight="bold")
    ax.axis("off")
    return ax


def pipeline(steps, ax=None, title=None):
    """Boxes joined by arrows, left to right: [(heading, detail), ...]."""
    n = len(steps)
    if ax is None:
        _, ax = plt.subplots(figsize=(2.6 * n, 1.8))
    for i, (heading, detail) in enumerate(steps):
        ax.add_patch(FancyBboxPatch((i * 1.3, 0), 1.0, 1.0, boxstyle="round,pad=0.04",
                                    facecolor="#f7f4ee", edgecolor=INK))
        ax.text(i * 1.3 + 0.5, 0.78, heading, ha="center", va="center", fontsize=9, weight="bold")
        ax.text(i * 1.3 + 0.5, 0.38, detail, ha="center", va="center", fontsize=7.5, wrap=True)
        if i < n - 1:
            ax.add_patch(FancyArrowPatch((i * 1.3 + 1.05, 0.5), (i * 1.3 + 1.25, 0.5),
                                         arrowstyle="-|>", mutation_scale=14, color=INK))
    ax.set_xlim(-0.1, n * 1.3)
    ax.set_ylim(-0.15, 1.3 if title else 1.1)
    if title:
        ax.text(0, 1.18, title, fontsize=10, weight="bold")
    ax.axis("off")
    return ax
