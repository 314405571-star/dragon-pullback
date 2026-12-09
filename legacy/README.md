# Legacy: the original notebook, verbatim

Two code cells of `notebooks/dragon.ipynb`, extracted without a single edit:

| File | What it is |
|---|---|
| `dragon_v1.py` | `BatchPatternAnalyzer` — the first version. The pullback and the doji may fall on **any** session after the limit-up; results are ranked by how close the turnover was to 5%, then by how far the close fell below the midpoint. |
| `dragon_v2.py` | `ZTPullbackAnalyzer` — the refactor. Thresholds are constructor arguments, the analysis date is explicit, the pullback test is on the **latest close**, and the doji search runs from the session after the limit-up to the analysis date. |

`v2` is what this repo implements. The difference that matters: v1 accepts a
close below the midpoint *on any day*, while v2 requires the **current** close
to be below it — a pullback that has already been recovered no longer counts.

Both files need `baostock` and network access; they print and write CSVs but
carry no tests.
