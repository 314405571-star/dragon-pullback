"""Offline demo: a synthetic pool with planted dragon-head pullbacks, four figures.

No network. Each stock is a random walk; a subset has the pattern planted in
its last six sessions, with variants that fail each gate so the funnel and the
small multiples have something to show.

    python examples/demo_pattern.py
"""

from __future__ import annotations

import math
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

from src.dragon.model import Bar, Config, check, screen  # noqa: E402

FIG_DIR = Path(__file__).resolve().parent / "figures"
POOL = 120
SESSIONS = 40
SEED = 7
START = date(2026, 1, 5)

SURFACE, INK, SECOND, MUTED = "#fcfcfb", "#0b0b0b", "#52514e", "#898781"
GRID, BASELINE = "#e1e0d9", "#c3c2b7"
BLUE, ORANGE, AQUA, RED, YELLOW = "#2a78d6", "#eb6834", "#1baf7a", "#d03b3b", "#eda100"

STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.edgecolor": BASELINE,
    "axes.labelcolor": SECOND,
    "text.color": INK,
    "xtick.color": MUTED,
    "ytick.color": SECOND,
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
}


# --------------------------------------------------------------------- data
def _dates(n: int) -> list[date]:
    out, day = [], START
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def build_pool(pool: int = POOL, sessions: int = SESSIONS, seed: int = SEED):
    """Returns [(code, name, bars)] with a mix of planted and plain names."""
    rng = random.Random(seed)
    days = _dates(sessions)
    stocks = []

    for k in range(pool):
        code = f"sh.{600000 + k:06d}"
        name = f"样本{k:03d}"
        price = rng.uniform(8, 40)
        bars: list[Bar] = []
        for i, day in enumerate(days):
            preclose = price
            gap = rng.gauss(0, 0.004)
            open_ = price * (1 + gap)
            close = open_ * math.exp(rng.gauss(0.0003, 0.014))
            high = max(open_, close) * (1 + abs(rng.gauss(0, 0.006)))
            low = min(open_, close) * (1 - abs(rng.gauss(0, 0.006)))
            turnover = max(0.4, rng.gauss(3.0, 1.1))
            bars.append(Bar(day.isoformat(), round(open_, 2), round(high, 2),
                            round(low, 2), round(close, 2), round(preclose, 2),
                            round(turnover, 2)))
            price = close

        # plant a pattern for three quarters of the pool
        if k % 4 != 3:
            variant = k % 4          # 0..2 -> the three "selected" orderings, plus failures
            _plant(bars, rng, variant, k)
        stocks.append((code, name, bars))
    return stocks


def _plant(bars: list[Bar], rng: random.Random, variant: int, k: int) -> None:
    """Overwrite the last six sessions with a limit-up, a doji and a pullback."""
    end = len(bars) - 1
    zt = end - 4                    # inside the five-session lookback
    if zt < 3:
        return
    prev = bars[zt - 1].close
    open_zt = round(prev * 1.025, 2)
    close_zt = round(prev * 1.098, 2)
    turnover = [5.1, 4.4, 5.6, 8.2, 2.1, 5.0][k % 6]
    mid = (open_zt + close_zt) / 2

    # the limit-up session
    bars[zt] = Bar(bars[zt].date, open_zt, round(close_zt * 1.002, 2), open_zt,
                   close_zt, round(prev, 2), turnover)

    # the sessions after it: a drift down through the midpoint, with one doji
    level = close_zt
    doji_pos = (zt + 1) + (k % max(1, end - zt - 1))
    for i in range(zt + 1, end + 1):
        target = mid * (1.0 - 0.02 * (i - zt))           # below the midpoint
        preclose = level
        if i == doji_pos and variant != 2:
            open_ = round(level * 0.995, 2)
            close = round(open_ * 1.002, 2)              # doji: body under 0.3%
            high = round(max(open_, close) * 1.02, 2)
            low = round(min(open_, close) * 0.98, 2)
        else:
            open_ = round(level * 1.004, 2)
            close = round(target, 2)
            high = round(max(open_, close) * 1.012, 2)
            low = round(min(open_, close) * 0.99, 2)
        bars[i] = Bar(bars[i].date, open_, high, low, close, round(preclose, 2),
                      round(max(0.5, rng.gauss(3.6, 1.0)), 2))
        level = close

    if variant == 1:      # fails the pullback: it rallies instead
        for i in range(zt + 1, end + 1):
            bar = bars[i]
            close = round(close_zt * (1 + 0.006 * (i - zt)), 2)
            bars[i] = Bar(bar.date, round(close * 0.998, 2), round(close * 1.01, 2),
                          round(close * 0.99, 2), close, bar.preclose, bar.turnover)


# ------------------------------------------------------------------ figures
def _fig(w, h):
    plt.rcParams.update(STYLE)
    return plt.figure(figsize=(w, h), dpi=170)


def _clean(ax, axis="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if axis:
        ax.grid(True, axis=axis, color=GRID, linewidth=0.7)
        ax.set_axisbelow(True)


def _header(fig, title, subtitle, meta, x=0.065, y=0.955):
    fig.text(x, y, title, fontsize=17, fontweight="semibold", color=INK, ha="left", va="top")
    fig.text(x, y - 0.055, subtitle, fontsize=9.7, color=SECOND, ha="left", va="top")
    fig.text(0.985, y, meta, fontsize=8.2, color=MUTED, ha="right", va="top",
             family="DejaVu Sans Mono")


def _candles(ax, bars, window, width=0.62):
    """Filled bodies with wicks, red up / green down."""
    for i in window:
        bar = bars[i]
        up = bar.close >= bar.open
        color = RED if up else AQUA
        ax.plot([i, i], [bar.low, bar.high], color=color, linewidth=0.9, zorder=2)
        bottom = min(bar.open, bar.close)
        height = max(abs(bar.close - bar.open), (bar.high - bar.low) * 0.004)
        ax.add_patch(plt.Rectangle((i - width / 2, bottom), width, height,
                                   facecolor=color, edgecolor=color, linewidth=0.4,
                                   zorder=3))


def fig_anatomy(bars, candidate, code, path):
    lo, hi = max(0, len(bars) - 24), len(bars)
    window = list(range(lo, hi))

    fig = _fig(12.4, 6.4)
    ax = fig.add_axes([0.07, 0.40, 0.90, 0.36])
    ax2 = fig.add_axes([0.07, 0.13, 0.90, 0.20], sharex=ax)
    plt.setp(ax.get_xticklabels(), visible=False)

    _candles(ax, bars, window)

    zt = candidate.zt_index
    star = candidate.star_index
    end = len(bars) - 1
    ax.axhline(candidate.mid, color=ORANGE, linewidth=1.1, linestyle=(0, (4, 3)), zorder=4)
    ax.text(lo + 0.6, candidate.mid * 1.006, "midpoint of the limit-up body",
            fontsize=7.9, color=SECOND, va="bottom")

    ax.scatter([zt], [bars[zt].high], marker="^", s=70, color=ORANGE,
               edgecolor=SURFACE, linewidth=0.8, zorder=6)
    if star is not None:
        ax.scatter([star], [bars[star].low], marker="o", s=54, facecolor="none",
                   edgecolor=BLUE, linewidth=1.6, zorder=6)
    ax.scatter([end], [bars[end].close], marker="v", s=60, color=RED,
               edgecolor=SURFACE, linewidth=0.8, zorder=6)

    labels = [(zt, "limit-up", ORANGE, bars[zt].high, 1.02),
              (end, "latest close", RED, bars[end].close, 0.965)]
    if star is not None:
        labels.append((star, "doji", BLUE, bars[star].low, 0.97))
    for i, text, color, y, factor in labels:
        ax.annotate(text, xy=(i, y), xytext=(i - 5, y * factor), fontsize=8.0,
                    color=color, arrowprops=dict(arrowstyle="-", color=BASELINE, linewidth=0.8))

    ax.set_ylabel("price", fontsize=8.6)
    _clean(ax)

    turnovers = [bars[i].turnover for i in window]
    colors = [ORANGE if i == zt else BASELINE for i in window]
    ax2.bar(window, turnovers, width=0.7, color=colors, edgecolor="none")
    ax2.axhspan(4, 6, color=AQUA, alpha=0.10, linewidth=0)
    ax2.axhline(5, color=AQUA, linewidth=0.9, linestyle=(0, (3, 3)))
    ax2.text(lo + 0.6, 6.3, "turnover band 4–6%", fontsize=7.8, color=SECOND)
    ax2.set_ylabel("turnover, %", fontsize=8.6)
    _clean(ax2)

    ticks = list(range(lo, hi, 4))
    ax2.set_xticks(ticks)
    ax2.set_xticklabels([bars[i].date[5:] for i in ticks], fontsize=7.4)

    _header(fig, "A limit-up, a giveback, a doji",
            f"{code} · the pullback and the doji fall on different sessions; only the midpoint is shared",
            "synthetic")
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_multiples(items, path):
    picks = items[:6]
    fig = _fig(12.6, 6.8)
    gs = fig.add_gridspec(2, 3, left=0.04, right=0.98, top=0.79, bottom=0.14,
                          hspace=0.42, wspace=0.10)
    axes = [fig.add_subplot(gs[i // 3, i % 3]) for i in range(6)]
    for ax, (code, name, bars, cand) in zip(axes, picks):
        lo, hi = max(0, len(bars) - 18), len(bars)
        window = list(range(lo, hi))
        _candles(ax, bars, window, width=0.7)
        if cand.mid is not None:
            ax.axhline(cand.mid, color=ORANGE, linewidth=0.9, linestyle=(0, (4, 3)))
        if cand.zt_index is not None:
            ax.scatter([cand.zt_index], [bars[cand.zt_index].high], marker="^", s=34,
                       color=ORANGE, zorder=5)
        if cand.star_index is not None:
            ax.scatter([cand.star_index], [bars[cand.star_index].low], marker="o",
                       s=30, facecolor="none", edgecolor=BLUE, linewidth=1.2, zorder=5)
        ax.scatter([hi - 1], [bars[hi - 1].close], marker="v", s=30,
                   color=RED if cand.selected else MUTED, zorder=5)
        ax.set_xlim(lo - 0.5, hi)
        ax.set_xticks([])
        ax.set_yticks([])
        for side in ax.spines.values():
            side.set_visible(False)
        title = "selected" if cand.selected else cand.stage.replace("_", " ")
        ax.set_title(f"{code[-6:]}  ·  {title}", loc="left", fontsize=8.8,
                     color=INK if cand.selected else SECOND,
                     fontweight="semibold" if cand.selected else "normal", pad=6)

    fig.legend(handles=[
        Line2D([], [], marker="^", linestyle="none", color=ORANGE, markersize=7, label="limit-up"),
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="none",
               markeredgecolor=BLUE, markersize=7, label="doji"),
        Line2D([], [], marker="v", linestyle="none", color=RED, markersize=7, label="latest close"),
        Line2D([], [], color=ORANGE, linewidth=0.9, linestyle=(0, (4, 3)), label="body midpoint"),
    ], loc="lower center", bbox_to_anchor=(0.5, 0.02), ncol=4, frameon=False, fontsize=8.2)

    _header(fig, "Same pattern, six different orderings",
            "the limit-up is fixed; where the doji and the pullback land is not",
            "synthetic · last 18 sessions", y=0.975)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_funnel(candidates, path):
    total = len(candidates)
    stages = {
        "short_history": sum(1 for c in candidates if c.stage == "short_history"),
        "no_limit_up": sum(1 for c in candidates if c.stage == "no_limit_up"),
        "turnover": sum(1 for c in candidates if c.stage == "turnover"),
        "no_pullback": sum(1 for c in candidates if c.stage == "no_pullback"),
        "no_doji": sum(1 for c in candidates if c.stage == "no_doji"),
        "selected": sum(1 for c in candidates if c.selected),
    }
    rows = [
        ("pool", total, MUTED),
        ("limit-up in the last 5 sessions", stages["no_limit_up"], MUTED),
        ("turnover outside 4–6%", stages["turnover"], MUTED),
        ("close still above the midpoint", stages["no_pullback"], MUTED),
        ("no doji after the limit-up", stages["no_doji"], MUTED),
        ("selected", stages["selected"], ORANGE),
    ]
    # rows 2..5 are counts of *failures*, so the bar chart reads as "stopped here"
    rows = [rows[0]] + rows[1:]
    values = [r[1] for r in rows]

    fig = _fig(10.0, 4.8)
    ax = fig.add_axes([0.34, 0.16, 0.58, 0.56])
    y = list(range(len(rows)))[::-1]
    ax.barh(y, values, height=0.6, color=[r[2] for r in rows], edgecolor="none")
    for yi, value in zip(y, values):
        ax.text(value + 1.5, yi, f"{value}", va="center", fontsize=8.8, color=SECOND)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=8.4)
    ax.set_xlim(0, max(values) * 1.12)
    ax.set_xlabel("names", fontsize=8.6)
    _clean(ax, "x")
    ax.tick_params(axis="y", length=0)

    _header(fig, "Where the pool thins out",
            "bars are names stopped at that gate; the last bar is the selection",
            f"synthetic · {total} names", x=0.065)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


def fig_turnover(candidates, path):
    rows = [c for c in candidates if c.zt_turnover is not None]
    fig = _fig(9.8, 5.4)
    ax = fig.add_axes([0.10, 0.14, 0.84, 0.64])
    ax.axhspan(4, 6, color=AQUA, alpha=0.08, linewidth=0)
    ax.axhline(5, color=AQUA, linewidth=0.9, linestyle=(0, (3, 3)))
    ax.scatter([c.zt_pct for c in rows if not c.selected],
               [c.zt_turnover for c in rows if not c.selected], s=26,
               facecolor="none", edgecolor=BASELINE, linewidth=0.8, zorder=2)
    ax.scatter([c.zt_pct for c in rows if c.selected],
               [c.zt_turnover for c in rows if c.selected], s=48, color=ORANGE,
               edgecolor=SURFACE, linewidth=0.8, zorder=4)
    ax.set_xlabel("limit-up day: close / preclose − 1, %", fontsize=8.8)
    ax.set_ylabel("limit-up day: turnover, %", fontsize=8.8)
    ax.set_ylim(0, 10)
    _clean(ax, "both")
    ax.text(0.99, 0.97, "turnover band 4–6%", transform=ax.transAxes, ha="right",
            va="top", fontsize=8.0, color=SECOND)
    ax.legend(handles=[
        Line2D([], [], marker="o", linestyle="none", color=ORANGE, markersize=7, label="selected"),
        Line2D([], [], marker="o", linestyle="none", markerfacecolor="none",
               markeredgecolor=BASELINE, markersize=6, label="limit-up, later rejected"),
    ], loc="lower right", frameon=False, fontsize=7.8)

    _header(fig, "The turnover band is the tightest door",
            "every dot had a limit-up; only those inside 4–6% reached the pullback test",
            "synthetic")
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)


# --------------------------------------------------------------------- main
def main() -> int:
    stocks = build_pool()
    candidates = [check(bars, Config(), code=code, name=name) for code, name, bars in stocks]
    selected = [c for c in candidates if c.selected]

    print("Dragon-head pullback — offline demo")
    print(f"  pool            {len(candidates)}")
    for stage in ("short_history", "no_limit_up", "turnover", "no_pullback", "no_doji"):
        print(f"    {stage:<16}{sum(1 for c in candidates if c.stage == stage)}")
    print(f"  selected        {len(selected)}")
    for c in selected[:8]:
        print(f"    {c.code}  gap {c.gap:.2f}  below mid {c.below:.2f}"
              f"  zt {c.zt_pct:.1f}%  turn {c.zt_turnover:.1f}%")

    by_code = {code: (code, name, bars) for code, name, bars in stocks}
    pick = selected[0]
    fig_anatomy(by_code[pick.code][2], pick, pick.code, FIG_DIR / "anatomy.png")

    interesting = []
    for stage in ("selected", "turnover", "no_pullback", "no_doji"):
        interesting += [c for c in candidates if c.stage == stage][:2]
    interesting = interesting[:6]
    fig_multiples([(c.code, c.name, by_code[c.code][2], c) for c in interesting],
                  FIG_DIR / "multiples.png")

    fig_funnel(candidates, FIG_DIR / "funnel.png")
    fig_turnover(candidates, FIG_DIR / "turnover.png")
    print(f"\n  four figures written to {FIG_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
