# coding=utf-8
"""锚定价差理论 v0.1 的实证脚本：检验 02 的收益是否集中在开盘首分钟，
以及成交价从开盘价向昨收偏移时策略期望如何衰减。

样本：bt_clear / v21.5 干净口径 99 个交易日（2026-07-15 ~ 2026-12-08），
top5，等权 w=min(90%/n,45%)，10bp 成本，卖价 10:30 收盘。
输出 research/v22/anchor_theory_tests.json；只读数据，不改生产。
"""
from __future__ import print_function

import io
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bt_clean as bc  # noqa: E402
import bt_rrst_style as bs  # noqa: E402

MIN_PANEL = os.environ.get(
    'CB_MIN_PATH',
    r'<DATA_ROOT>\hf\cb_min_all.parquet')
AUDIT = os.environ.get('CB_AUDIT_PATH', r'<DATA_ROOT>\logs\cb_auction_audit.jsonl')
OUT = os.path.join(os.path.dirname(HERE), 'research', 'v22', 'anchor_theory_tests.json')
COST = 0.0010
EXTRA_HHMM = [931, 932, 935, 940, 945, 950, 955, 1000]


def _stats(v, per_trade_mean=None):
    v = np.asarray(v, float)
    n = len(v)
    if n < 2:
        return {'days': int(n)}
    mean = float(v.mean())
    t = float(mean / (v.std(ddof=1) / math.sqrt(n)))
    cum = np.cumprod(1.0 + v / 100.0)
    dd = float(((cum / np.maximum.accumulate(cum)) - 1.0).min() * 100.0)
    out = {'days': int(n), 'mean_pct': round(mean, 4), 't': round(t, 2),
           'win_rate_pct': round(float((v > 0).mean() * 100.0), 1),
           'max_dd_pct': round(dd, 2), 'cum_pct': round(float((cum[-1] - 1.0) * 100.0), 2)}
    if per_trade_mean is not None:
        out['n_trades'] = int(len(per_trade_mean))
        out['per_trade_mean_pct'] = round(float(np.mean(per_trade_mean) * 100.0), 3)
    return out


def _dist(x):
    x = pd.Series(x).dropna().astype(float) * 100.0
    return {'mean': round(float(x.mean()), 3), 'median': round(float(x.median()), 3),
            'p25': round(float(x.quantile(0.25)), 3), 'p75': round(float(x.quantile(0.75)), 3)}


def load_data():
    t, R = bs.prepare()
    raw = pd.read_parquet(bc.P, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c'])
    raw['date'] = pd.to_datetime(raw['date']).dt.date
    for h in EXTRA_HHMM:
        s = raw[raw['hhmm'] == h][['sym', 'date', 'o', 'h', 'l', 'c']].copy()
        s = s.rename(columns={x: 'm_%s%d' % (x, h) for x in 'ohlc'})
        t = t.merge(s, on=['sym', 'date'], how='left')
    return t, R


def select_top5(t, R, n=5):
    picks = []
    for i, day in enumerate(R.index):
        c = bc.pool(t[t['date'] == day])
        if not len(c):
            picks.append((day, []))
            continue
        fac = bs.loadings_for(R, i, 40, 3)
        rows = [(str(r.sym), float(r.gap)) for r in c.itertuples(index=False)]
        uni = {}
        for r in c.itertuples(index=False):
            s = str(r.sym)
            uni[s] = {'mom5': float(r.mom5), 'amt20': float(r.amt20), 'vol20': float(r.vol20),
                      'fac': fac.loc[s].values.tolist() if (fac is not None and s in fac.index) else []}
        rk = bs.mirror_rank_cands(rows, uni, gamma=0.30, k=3)
        picks.append((day, [s for s, _ in rk[:n]]))
    return picks


def eval_series(t, picks, entry_fn, exit_col='c1030'):
    daily, trades = [], []
    for day, names in picks:
        if not names:
            daily.append(0.0)
            continue
        c = t[(t['date'] == day) & (t['sym'].isin(names))]
        if not len(c):
            daily.append(0.0)
            continue
        w = min(0.90 / len(c), 0.45)
        ent = entry_fn(c)
        r = c[exit_col] / ent - 1.0 - COST
        daily.append(float((r.fillna(0.0) * w).sum()))
        trades.extend(r.dropna().tolist())
    return _stats(np.array(daily) * 100.0, trades)


def live_fills():
    rows = []
    try:
        with io.open(AUDIT, encoding='utf-8') as f:
            for ln in f:
                try:
                    d = json.loads(ln)
                except Exception:
                    continue
                if d.get('kind') == 'fill' and d.get('t', '').startswith('2026-12-17') and d.get('fill_px'):
                    rows.append(d)
    except Exception:
        return {}
    if not rows:
        return {}
    fv = [(float(d['fill_px']) / float(d['open']) - 1.0) * 100.0 for d in rows]
    rec = []
    rg = []
    for d in rows:
        pre, op, fp = float(d['pre_close']), float(d['open']), float(d['fill_px'])
        g = round((fp - op) / (pre - op), 3) if pre > op else None
        if g is not None:
            rg.append(g)
        rec.append({'symbol': d.get('symbol'), 't': d.get('t'), 'pre_close': pre, 'open': op,
                    'fill_px': fp, 'fill_vs_open_pct': round((fp / op - 1.0) * 100.0, 3),
                    'fill_recovery_of_gap': g})
    rg = pd.Series(rg, dtype=float)
    return {'date': '2026-12-17', 'n': len(rows),
            'fill_vs_open_pct': _dist([x / 100.0 for x in fv]),
            'fill_recovery_of_gap': {'mean': round(float(rg.mean()), 3), 'median': round(float(rg.median()), 3),
                                     'min': round(float(rg.min()), 3), 'max': round(float(rg.max()), 3)},
            'note': '实盘 09:30 后连续撮合成交；fill_vs_open 为成交价高于当日开盘价的百分比；fill_recovery_of_gap=(fill-open)/(pre_close-open)',
            'trades': rec}


def main():
    t, R = load_data()
    picks = select_top5(t, R, 5)
    res = {'sample': {'start': str(R.index.min()), 'end': str(R.index.max()),
                      'days': int(len(R)), 'cost_bp': COST * 1e4,
                      'selection': 'v21.5 RRST gamma=0.30, k=3, top5, w=min(90%/n,45%)',
                      'exit': '10:30 close'}}
    # 1) 成交时点敏感性
    timings = [('op_first_bar_open', lambda c: c['op']),
               ('c931', lambda c: c['m_c931']),
               ('h931', lambda c: c['m_h931']),
               ('c932', lambda c: c['m_c932']),
               ('c935', lambda c: c['m_c935']),
               ('c940', lambda c: c['m_c940']),
               ('c945', lambda c: c['m_c945']),
               ('c950', lambda c: c['m_c950']),
               ('c955', lambda c: c['m_c955']),
               ('c1000', lambda c: c['m_c1000'])]
    res['timing_sensitivity'] = {name: eval_series(t, picks, fn) for name, fn in timings}
    # 2) 成交价 = 开盘 + f*(昨收-开盘)，f 表示向昨收锚回收的比例
    fracs = [0.0, 0.1, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1.0]
    res['anchor_fraction'] = {
        '%.2f' % f: eval_series(t, picks, lambda c, f=f: c['op'] + f * (c['prev'] - c['op']))
        for f in fracs}
    # 3) 收益分解（逐笔，未扣费；成本 10bp 单列）
    parts = []
    for day, names in picks:
        if not names:
            continue
        c = t[(t['date'] == day) & (t['sym'].isin(names))]
        if len(c):
            parts.append(c)
    x = pd.concat(parts)
    leg1 = x['m_c931'] / x['op'] - 1.0
    leg2 = x['c1030'] / x['m_c931'] - 1.0
    total = x['c1030'] / x['op'] - 1.0
    res['gross_decomposition'] = {
        'n_trades': int(len(x)),
        'open_to_0931_close_pct': _dist(leg1),
        '0931_close_to_1030_pct': _dist(leg2),
        'open_to_1030_pct': _dist(total),
        'first_minute_share_of_gross': round(float(leg1.mean() / total.mean()), 3)
    }
    res['first_minute_distribution'] = {
        'prev_close_vs_open_pct': _dist(x['prev'] / x['op'] - 1.0),
        'close1030_vs_prev_close_pct': _dist(x['c1030'] / x['prev'] - 1.0),
        'high931_vs_open_pct': _dist(x['m_h931'] / x['op'] - 1.0),
        'low931_vs_open_pct': _dist(x['m_l931'] / x['op'] - 1.0),
        'close931_vs_open_pct': _dist(x['m_c931'] / x['op'] - 1.0),
        'close1030_vs_open_pct': _dist(x['c1030'] / x['op'] - 1.0),
        'close1030_vs_close931_pct': _dist(x['c1030'] / x['m_c931'] - 1.0),
        'first_minute_range_pct': _dist((x['m_h931'] - x['m_l931']) / x['op'])
    }
    # 4) 实盘成交审计
    res['live_fill_audit'] = live_fills()
    # 5) 线性插值找 f=0 附近盈亏平衡
    grid = [(f, res['anchor_fraction']['%.2f' % f]['mean_pct']) for f in fracs]
    be = None
    for (f1, y1), (f2, y2) in zip(grid[:-1], grid[1:]):
        if y1 >= 0 >= y2 and y1 != y2:
            be = f1 + (f2 - f1) * y1 / (y1 - y2)
            break
    res['breakeven_anchor_fraction'] = round(float(be), 3) if be is not None else None

    d = os.path.dirname(OUT)
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(OUT, 'w', encoding='utf-8') as f:
        f.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()