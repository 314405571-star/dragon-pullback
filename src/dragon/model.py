"""The dragon-head pullback pattern — pure, standard library only.

Four conditions, all anchored on the most recent limit-up inside the last five
sessions before the analysis date:

    1. limit-up     close rose ≥ 9.5% and close > open (not a one-word board)
    2. turnover     that day's turnover sits between 4% and 6%
    3. pullback     the latest close is below the midpoint of the limit-up body,
                    (open + close) / 2
    4. doji         at least one session after the limit-up had
                    |open / close − 1| < 1%

Conditions 3 and 4 are checked independently, so the pullback and the doji may
fall on different sessions. The pattern is: a strong session on moderate
turnover, then the price gives back half the candle, with a session that closes
where it opened somewhere in between — supply absorbed rather than a collapse.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

__all__ = ["Bar", "Config", "Candidate", "check", "screen"]


@dataclass(frozen=True)
class Bar:
    date: str
    open: float
    high: float
    low: float
    close: float
    preclose: float
    turnover: float          # %

    @property
    def pct(self) -> float:
        return (self.close - self.preclose) / self.preclose * 100.0 if self.preclose else 0.0

    @property
    def is_doji(self) -> bool:
        return self.open > 0 and self.close > 0 and abs(self.open / self.close - 1.0) < 0.01


@dataclass(frozen=True)
class Config:
    zt_pct: float = 9.5
    turn_min: float = 4.0
    turn_max: float = 6.0
    star_ratio: float = 0.01
    lookback: int = 5
    min_bars: int = 10


@dataclass(frozen=True)
class Candidate:
    code: str
    name: str
    stage: str                       # "selected" or the first gate that failed
    zt_index: int | None = None
    star_index: int | None = None
    mid: float | None = None
    latest_close: float | None = None
    zt_turnover: float | None = None
    zt_pct: float | None = None
    gap: float | None = None         # |turnover − 5|
    below: float | None = None       # mid − latest close

    @property
    def selected(self) -> bool:
        return self.stage == "selected"

    @property
    def metrics(self) -> dict:
        return {
            "zt_pct": self.zt_pct,
            "zt_turnover": self.zt_turnover,
            "mid": self.mid,
            "latest_close": self.latest_close,
            "gap": self.gap,
            "below": self.below,
        }


def check(bars: Sequence[Bar], config: Config = Config(), *,
          code: str = "", name: str = "") -> Candidate:
    """Evaluate the pattern with the last bar as the analysis date."""
    if len(bars) < config.min_bars:
        return Candidate(code, name, "short_history")

    end = len(bars) - 1
    start = max(0, end - config.lookback)

    # 1. most recent limit-up in the window (newest first)
    zt = None
    for i in range(end - 1, start - 1, -1):
        bar = bars[i]
        if bar.pct >= config.zt_pct and bar.close > bar.open:
            zt = i
            break
    if zt is None:
        return Candidate(code, name, "no_limit_up")

    bar = bars[zt]
    mid = (bar.open + bar.close) / 2.0
    latest = bars[end].close
    below = mid - latest
    base = dict(code=code, name=name, zt_index=zt, mid=mid, latest_close=latest,
                zt_turnover=bar.turnover, zt_pct=bar.pct,
                gap=abs(bar.turnover - 5.0), below=below)

    # 2. turnover band
    if not (config.turn_min <= bar.turnover <= config.turn_max):
        return Candidate(stage="turnover", **base)

    # 3. latest close below the body midpoint
    if latest >= mid:
        return Candidate(stage="no_pullback", **base)

    # 4. a doji after the limit-up, up to and including the analysis date
    star = None
    for i in range(zt + 1, end + 1):
        candidate = bars[i]
        if abs(candidate.open / candidate.close - 1.0) < config.star_ratio:
            star = i
    if star is None:
        return Candidate(stage="no_doji", **base)

    return Candidate(stage="selected", star_index=star, **base)


def screen(items: Sequence[tuple[str, str, Sequence[Bar]]],
           config: Config = Config()) -> list[Candidate]:
    out = []
    for code, name, bars in items:
        out.append(check(bars, config, code=code, name=name))
    return out
