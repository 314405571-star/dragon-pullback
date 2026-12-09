"""baostock adapter and CLI.

One 30-day window per code, unadjusted (``adjustflag="3"``) so the limit-up
percentage and the body midpoint are the ones on the screen.

    python -m src.dragon.baostock_source scan --pool stock_list.csv --date 2026-12-09
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Sequence

from .model import Bar, Candidate, Config, check

__all__ = ["BaoStockSource", "scan_pool", "main"]

log = logging.getLogger("dragon")

FIELDS = "date,open,high,low,close,volume,turn,preclose"


class BaoStockSource:
    def __init__(self, *, delay: float = 0.2, retries: int = 3, days: int = 30) -> None:
        self.delay = delay
        self.retries = retries
        self.days = days
        self.logged_in = False
        self._bs = None
        self._names: dict[str, str] = {}

    @property
    def bs(self):
        if self._bs is None:
            import baostock as bs

            self._bs = bs
        return self._bs

    def login(self) -> bool:
        for attempt in range(self.retries):
            try:
                res = self.bs.login()
                if res.error_code == "0":
                    self.logged_in = True
                    return True
                log.warning("login failed: %s", res.error_msg)
            except Exception as exc:  # pragma: no cover - network
                log.warning("login raised: %s", exc)
            time.sleep(2 ** attempt)
        return False

    def logout(self) -> None:
        if self.logged_in:
            try:
                self.bs.logout()
            except Exception:  # pragma: no cover - network
                pass
            self.logged_in = False

    def bars(self, code: str, end: str) -> list[Bar]:
        start = (datetime.strptime(end, "%Y-%m-%d")
                 - timedelta(days=self.days)).strftime("%Y-%m-%d")
        for attempt in range(self.retries):
            try:
                time.sleep(self.delay)
                rs = self.bs.query_history_k_data_plus(
                    code, FIELDS, start_date=start, end_date=end,
                    frequency="d", adjustflag="3",
                )
                if rs.error_code != "0":
                    time.sleep(2 ** attempt)
                    continue
                rows = []
                while rs.error_code == "0" and rs.next():
                    rows.append(rs.get_row_data())
                out = []
                for row in rows:
                    try:
                        out.append(Bar(
                            date=row[0], open=float(row[1]), high=float(row[2]),
                            low=float(row[3]), close=float(row[4]),
                            preclose=float(row[7]), turnover=float(row[6]),
                        ))
                    except (TypeError, ValueError):
                        continue
                return out
            except Exception as exc:  # pragma: no cover - network
                log.warning("[%s] %s", code, type(exc).__name__)
                time.sleep(2 ** attempt)
        return []

    def name(self, code: str) -> str:
        if code in self._names:
            return self._names[code]
        value = ""
        try:
            rs = self.bs.query_stock_basic(code=code)
            if rs.error_code == "0" and rs.next():
                value = rs.get_row_data()[1]
        except Exception:  # pragma: no cover - network
            pass
        self._names[code] = value
        return value


def _read_pool(path: Path) -> list[tuple[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = reader.fieldnames or []
        code_col = "code" if "code" in cols else cols[0]
        name_col = "name" if "name" in cols else None
        out = []
        for row in reader:
            code = str(row.get(code_col, "")).strip()
            if code:
                out.append((code, str(row.get(name_col, "")).strip() if name_col else ""))
        return out


def _to_row(candidate: Candidate, bars: list[Bar], day: str) -> dict:
    zt = bars[candidate.zt_index] if candidate.zt_index is not None else None
    star = bars[candidate.star_index] if candidate.star_index is not None else None
    return {
        "代码": candidate.code,
        "名称": candidate.name,
        "分析日期": day,
        "涨停日期": zt.date if zt else "",
        "涨停涨幅%": round(zt.pct, 2) if zt else "",
        "涨停换手率%": round(zt.turnover, 2) if zt else "",
        "实体中点": round(candidate.mid, 2) if candidate.mid is not None else "",
        "当前收盘": round(candidate.latest_close, 2) if candidate.latest_close else "",
        "低于中点": round(candidate.below, 2) if candidate.below is not None else "",
        "十字星日期": star.date if star else "",
    }


def scan_pool(*, pool: str | Path, day: str, out_dir: str | Path = "output",
              config: Config = Config(), limit: int | None = None,
              source: BaoStockSource | None = None) -> list[dict]:
    source = source or BaoStockSource()
    if not source.login():
        log.error("login failed")
        return []
    try:
        universe = _read_pool(Path(pool))
        if limit:
            universe = universe[:limit]
        log.info("pool %d · analysis day %s", len(universe), day)

        rows = []
        for i, (code, name) in enumerate(universe, 1):
            bars = source.bars(code, day)
            if not bars or bars[-1].date != day:
                continue                      # suspended, or the day is missing
            candidate = check(bars, config, code=code, name=name or source.name(code))
            if candidate.selected:
                rows.append(_to_row(candidate, bars, day))
                log.info("selected %s", code)
            if i % 100 == 0:
                log.info("scanned %d/%d", i, len(universe))
    finally:
        source.logout()

    rows.sort(key=lambda r: (r.get("涨停换手率%") or 0, r.get("低于中点") or 0))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"龙头回调_{day}_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["代码"])
        writer.writeheader()
        writer.writerows(rows)
    log.info("%d selected · wrote %s", len(rows), path.name)
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Limit-up pullback with a doji")
    sub = parser.add_subparsers(dest="cmd", required=True)
    scan = sub.add_parser("scan")
    scan.add_argument("--pool", required=True)
    scan.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    scan.add_argument("--out", default="output")
    scan.add_argument("--zt-pct", type=float, default=9.5)
    scan.add_argument("--turn-min", type=float, default=4.0)
    scan.add_argument("--turn-max", type=float, default=6.0)
    scan.add_argument("--star", type=float, default=0.01)
    scan.add_argument("--limit", type=int, default=None)
    scan.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    if args.cmd != "scan":
        return 1
    rows = scan_pool(pool=args.pool, day=args.date, out_dir=args.out,
                     config=Config(zt_pct=args.zt_pct, turn_min=args.turn_min,
                                   turn_max=args.turn_max, star_ratio=args.star),
                     limit=args.limit)
    for row in rows:
        print(f"{row['代码']} {row['名称']}  涨停 {row['涨停日期']} "
              f"换手 {row['涨停换手率%']}  低于中点 {row['低于中点']}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
