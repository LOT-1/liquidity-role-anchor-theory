# coding=utf-8
"""执行楔子条件下的跳空深度下限扫描（v23 候选优化，未上生产）。

问题：当前 GAP_LO=-6%。理论 v0.2 指出执行楔子 δ=f·g 随 gap 深度线性放大，
极端深跳空在纸面口径下收益高，但在 f>0 时最脆弱。本脚本扫描 GAP_LO，
看削掉极端深跳空能否提高执行感知下的收益，并检验逐日差异显著性。
输出：research/v23/execution_aware_gap_tests.json。只读。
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
import anchor_theory_tests as at  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(HERE), 'research', 'v23')
OUT = os.path.join(OUT_DIR, 'execution_aware_gap_tests.json')
COST = 0.0010


def select(t, R, lo):
    picks = []
    for i, day in enumerate(R.index):
        c = bc.pool(t[t['date'] == day], hi=-0.2, lo=lo)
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
        picks.append((day, [s for s, _ in rk[:5]]))
    return picks


def daily_series(t, picks, f, cost=COST):
    out = []
    for day, names in picks:
        if not names:
            out.append(0.0)
            continue
        c = t[(t['date'] == day) & (t['sym'].isin(names))]
        if not len(c):
            out.append(0.0)
            continue
        w = min(0.90 / len(c), 0.45)
        ent = c['op'] if f == 0 else c['op'] + f * (c['prev'] - c['op'])
        r = c['c1030'] / ent - 1.0 - cost
        out.append(float((r * w).sum()))
    return np.asarray(out) * 100.0


def stats(v):
    cum = np.cumprod(1.0 + v / 100.0)
    return {'days': int(len(v)), 'mean_pct': round(float(v.mean()), 4),
            't': round(float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v)))), 2),
            'win_rate_pct': round(float((v > 0).mean() * 100.0), 1),
            'max_dd_pct': round(float(((cum / np.maximum.accumulate(cum)) - 1.0).min() * 100.0), 2),
            'cum_pct': round(float((cum[-1] - 1.0) * 100.0), 2)}


def main():
    t, R = at.load_data()
    base_picks = select(t, R, -6.0)
    fs = [0.0, 0.27, 0.50, 0.74]
    base = {f: daily_series(t, base_picks, f) for f in fs}
    res = {'sample': {'start': str(R.index.min()), 'end': str(R.index.max()),
                      'days': int(len(R)), 'cost_bp': COST * 1e4,
                      'note': '只读扫描；GAP_LO 是候选优化，不据此直接改生产。'},
           'base_gap_lo': -6.0, 'base': {('f%.2f' % f): stats(base[f]) for f in fs},
           'scan': []}
    for lo in [-4.0, -3.5, -3.0, -2.8, -2.6, -2.4, -2.2, -2.0, -1.8, -1.5, -1.2, -1.0, -0.8, -0.6]:
        p = select(t, R, lo)
        row = {'gap_lo': lo,
               'picks_differ_days': int(sum(1 for a, b in zip(base_picks, p) if a[1] != b[1]))}
        for f in fs:
            v = daily_series(t, p, f)
            d = v - base[f]
            st = stats(v)
            st['diff_vs_base_pct'] = round(float(d.mean()), 4)
            st['diff_t'] = round(float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d)))), 2) if d.std() > 1e-12 else 0.0
            row['f%.2f' % f] = st
        res['scan'].append(row)

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2))
    print('wrote', OUT, 'rows', len(res['scan']))


if __name__ == '__main__':
    main()