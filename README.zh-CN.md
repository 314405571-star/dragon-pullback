# 龙头回调

**一根温和换手的涨停，然后把实体还回一半，中间出现一根十字星。**

筛选器在最近五个交易日里找这样一段序列：

```
1. 涨停   收盘涨幅 ≥ 9.5%，且收盘 > 开盘（排除一字板）
2. 换手   涨停当天换手率在 4% ~ 6% 之间
3. 回调   最新收盘价低于涨停实体的中点 (开盘 + 收盘) / 2
4. 十字星 涨停之后有某个交易日 |开盘/收盘 − 1| < 1%
```

第 3、4 条互不依赖——回调日与十字星日**可以是不同的两天**，这正是这套形态的意思。
换手 5% 的涨停说明筹码换了手但不是踩踏；随后把实体还掉一半，
又出现一根开收几乎相等的小 K 线，读作"抛压被接住"，而不是"崩了"。

[English](README.md) | [中文](README.zh-CN.md)

![形态解剖](examples/figures/anatomy.png)

---

## 四道关卡

![池子在哪里变薄](examples/figures/funnel.png)

![换手率带](examples/figures/turnover.png)

换手率带是最窄的一扇门：所有在窗口内涨停的票里，只有 4%~6% 的那批能走到回调测试。

---

## 快速开始

```bash
pip install -r requirements.txt

# 离线：120 只合成股票（含植入形态），四张图
python examples/demo_pattern.py

# 联网（baostock，免费、无需注册）
python -m src.dragon.baostock_source scan --pool stock_list.csv --date 2026-12-09
```

当成纯库用：

```python
from src.dragon import Bar, Config, check

candidate = check(bars, Config(), code="sh.600000", name="样本")
candidate.selected        # 四个条件都成立
candidate.stage           # "selected"，或第一个没通过的关卡
candidate.zt_index, candidate.star_index, candidate.mid, candidate.below
```

---

## 离线 demo 的输出

```
pool            120
  no_limit_up     30
  turnover        33
  no_pullback     17
  no_doji         20
selected          20
```

90 个植入的候选里有 20 个活下来，其余各自卡在一道关卡上——
小倍数图就是给这件事看的。

![六种排列](examples/figures/multiples.png)

---

## 目录结构

```
.
├── src/dragon/
│   ├── model.py              # 四道关卡（纯函数）
│   └── baostock_source.py    # 适配层 + CLI
├── examples/
│   ├── demo_pattern.py       # 合成股票池，四张图
│   └── figures/
├── legacy/                   # dragon_v1.py、dragon_v2.py，未改动
├── notebooks/dragon.ipynb
├── docs/算法总结.md
└── requirements.txt
```

---

## 范围说明

- **不做有效性背书。** demo 的股票池是合成的，形态是刻意植入的；
  这些图展示的是机制，不是优势。
- **不复权价格**（`adjustflag="3"`），与原脚本一致：涨停幅度和实体中点
  都应当是屏幕上那根 K 线的数字。
- **这是筛选器，不是系统。** 没有买点、卖点、仓位、成本。
- **阈值来自原脚本**：9.5% 涨停、4%~6% 换手、1% 十字星。

---

## 数据与声明

行情来自 [baostock](http://baostock.com)。仅供研究与学习，**不构成投资建议**。

## 许可证

MIT
