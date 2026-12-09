# Dragon-Head Pullback

**A limit-up on moderate turnover, then a giveback of half the candle, with a
doji somewhere in between.**

The screen looks for a specific sequence inside the last five sessions:

```
1. limit-up   close rose ≥ 9.5% and closed above the open (not a one-word board)
2. turnover   that session's turnover sat between 4% and 6%
3. pullback   today's close is below the midpoint of the limit-up body,
              (open + close) / 2
4. doji       some session after the limit-up closed within 1% of its open
```

Conditions 3 and 4 are independent — the pullback and the doji may fall on
different days, which is the point. A limit-up with 5% turnover is a session
that changed hands without being a stampede; giving back half of it, on a
session that closes where it opened, reads as supply absorbed rather than a
collapse.

[English](README.md) | [中文](README.zh-CN.md)

![Anatomy of the pattern](examples/figures/anatomy.png)

---

## The four gates

![Where the pool thins out](examples/figures/funnel.png)

![The turnover band](examples/figures/turnover.png)

The turnover band is the narrowest door: of every name that printed a limit-up
in the window, only those between 4% and 6% reach the pullback test.

---

## Quick start

```bash
pip install -r requirements.txt

# Offline: 120 synthetic names with planted patterns, four figures
python examples/demo_pattern.py

# Live, against baostock (free, no registration)
python -m src.dragon.baostock_source scan --pool stock_list.csv --date 2026-12-09
```

As a library:

```python
from src.dragon import Bar, Config, check

candidate = check(bars, Config(), code="sh.600000", name="sample")
candidate.selected        # all four conditions
candidate.stage           # "selected" or the first gate that failed
candidate.zt_index, candidate.star_index, candidate.mid, candidate.below
```

---

## What the demo shows

```
pool            120
  no_limit_up     30
  turnover        33
  no_pullback     17
  no_doji         20
selected          20
```

Twenty of ninety planted candidates survive; the rest fail at one gate each,
which is what makes the small multiples worth looking at.

![Six orderings](examples/figures/multiples.png)

---

## Repository layout

```
.
├── src/dragon/
│   ├── model.py              # the four gates (pure)
│   └── baostock_source.py    # adapter + CLI
├── examples/
│   ├── demo_pattern.py       # synthetic pool, four figures
│   └── figures/
├── legacy/                   # dragon_v1.py, dragon_v2.py — unmodified
├── notebooks/dragon.ipynb
├── docs/算法总结.md
└── requirements.txt
```

---

## Scope

- **No validation claim.** The demo pool is synthetic and the pattern is
  planted in it; the figures show the mechanics, not the edge.
- **Unadjusted prices** (`adjustflag="3"`), as in the source: the limit-up
  percentage and the body midpoint are the ones on the screen.
- **A screen, not a system.** No entry, exit, position or cost is modelled.
- **Thresholds are the source's**: 9.5% limit-up, 4–6% turnover, 1% doji.

---

## Data & disclaimer

Market data from [baostock](http://baostock.com). For research and education
only — **not investment advice**.

## License

MIT
