# coding=utf-8
"""v42: 盘中封板的连续强度、成交概率与 T+1 可执行收益。

强度指数只用信号日 OHLC 已知的三个紧凑度代理：低点深度、开盘到收盘涨幅与振幅。
输入 A 股日线面板，输出 research/v42/limit_up_strength_v42.json。
"""
from __future__ import print_function

import argparse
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
import limit_up_execution_v39 as v39
import limit_up_state_v40 as v40
import limit_up_seal_v41 as v41

ROOT = os.path.dirname(HERE)
DEFAULT_DATA = os.path.join(ROOT, 'data', 'panel.parquet')
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v42', 'limit_up_strength_v42.json')

START = v39.START
END = v39.END
SEED = 20261224
CONTROLS = ['pre20', 'dist_high60', 'turnover', 'turn_ratio', 'amt_ratio', 'n_lu']


def _safe(x):
    return v39._safe(x)


def _day_stats(x):
    daily = x.groupby('ci')['exec_oo'].agg(['size', 'mean'])
    mean = _safe(daily['mean'].mean()) if len(daily) else None
    t = None
    if len(daily) >= 3:
        sd = daily['mean'].std(ddof=1)
        if sd > 0:
            t = _safe(daily['mean'].mean() / (sd / math.sqrt(len(daily))))
    return mean, t, int(daily.shape[0])


def _row(x, name):
    fill = x[x['fill']]
    day_mean, t_day, n_days = _day_stats(fill)
    return dict(
        group=str(name), n=int(len(x)), n_days=int(x['ci'].nunique()),
        fill_n=int(len(fill)), fill_rate=_safe(x['fill'].mean()),
        strength_mean=_safe(x['strength'].mean()) if 'strength' in x else None,
        paper=_safe(x['paper'].mean()), gap=_safe(x['gap'].mean()),
        gap_next=_safe(x['gap_next'].mean()), intraday=_safe(x['intra'].mean()),
        exec_all=_safe(x['exec_oo'].mean()),
        fill_event_mean=_safe(fill['exec_oo'].mean()) if len(fill) else None,
        fill_day_mean=day_mean, fill_t_day=t_day,
        fill_n_days=n_days,
        fill_win=_safe((fill['exec_oo'] > 0).mean()) if len(fill) else None,
        fill_excess=_safe(fill['ex_exec'].mean()) if len(fill) and 'ex_exec' in fill else None,
        turnover=_safe(x['turnover'].mean()))


def _quantile_table(x, qcol, qn):
    rows = []
    for k in range(1, qn + 1):
        z = x[x[qcol] == k]
        if not len(z):
            continue
        r = _row(z, 'Q%d' % k)
        r['bin_min'] = _safe(z['strength'].min())
        r['bin_max'] = _safe(z['strength'].max())
        rows.append(r)
    return rows


def _ls_days(x, col, hi_val, lo_val):
    diffs = []
    for ci, z in x.groupby('ci'):
        a = z.loc[z[col] == hi_val, 'exec_oo']
        b = z.loc[z[col] == lo_val, 'exec_oo']
        if len(a) and len(b):
            diffs.append((int(ci), a.mean() - b.mean()))
    s = pd.Series(dict(diffs)).sort_index()
    if len(s) < 3:
        return dict(n_days=int(len(s)), mean_diff=None, t=None)
    sd = s.std(ddof=1)
    t = s.mean() / (sd / math.sqrt(len(s))) if sd > 0 else None
    return dict(n_days=int(len(s)), mean_diff=_safe(s.mean()), t=_safe(t))


def _bootstrap_ci(daily_series, block=10, n_boot=2000, seed=SEED):
    return v41._bootstrap(daily_series.dropna(), block=block, n_boot=n_boot, seed=seed)


def _fm(work, ycol, cols, min_n=10):
    coefs = []
    sizes = []
    for _, z in work.groupby('ci'):
        z = z.dropna(subset=cols + [ycol])
        if len(z) < min_n:
            continue
        X = z[cols].values.astype(float)
        y = z[ycol].values.astype(float)
        b, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
        coefs.append(b)
        sizes.append(len(z))
    A = np.asarray(coefs, dtype=float)
    if len(A) < 3:
        return None
    mean = A.mean(axis=0)
    se = A.std(axis=0, ddof=1) / math.sqrt(len(A))
    out = dict(n_days=int(len(A)), avg_n=_safe(np.mean(sizes)), terms={})
    for i, c in enumerate(cols):
        out['terms'][c] = dict(mean=_safe(mean[i]), t=_safe(mean[i] / se[i]) if se[i] > 0 else None)
    return out


def _year_rows(x, qcol, qn):
    out = {}
    for year, y in x.groupby(x['date'].str[:4]):
        z = y[y[qcol] == qn]
        if not len(z):
            continue
        f = z[z['fill']]
        dm, td, nd = _day_stats(f)
        out[str(year)] = dict(
            n=int(len(z)), fill_n=int(len(f)), fill_rate=_safe(z['fill'].mean()),
            gap=_safe(z['gap'].mean()), fill_day_mean=dm, fill_t_day=td, fill_n_days=nd)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    d, cal = v40.load_state_panel(args.data)
    d['prev_close'] = d.groupby('code', sort=False)['close'].shift(1)
    sig, _ = v39.build_signals(d, cal)
    sig = sig.copy()
    sig['gap_next'] = np.where(sig['v2'], sig['open2'] / sig['close1'] - 1.0, np.nan)
    sig['one_word'] = (sig['open'] >= sig['close'] * v41.TOL) & (sig['low'] >= sig['close'] * v41.TOL)
    sig['open_broken'] = (sig['open'] >= sig['close'] * v41.TOL) & (sig['low'] < sig['close'] * v41.TOL)
    sig['seal_type'] = np.select(
        [sig['one_word'], sig['open_broken']], ['one_word', 'open_broken'], default='intraday')
    sig['low_depth'] = sig['low'] / sig['close'] - 1.0
    sig['intraday_run'] = sig['close'] / sig['open'] - 1.0
    sig['n_lu'] = sig['ci'].map(d.groupby('ci')['lu'].sum())

    intr = sig[sig['seal_type'] == 'intraday'].copy()
    intr['r_low'] = intr['low_depth'].rank(pct=True)
    intr['r_run'] = (-intr['intraday_run']).rank(pct=True)
    intr['r_amp'] = (-intr['amplitude']).rank(pct=True)
    intr['strength'] = intr[['r_low', 'r_run', 'r_amp']].mean(axis=1)
    edges = pd.qcut(intr['strength'], 5, labels=False, retbins=True)[1]
    intr['sq'] = pd.qcut(intr['strength'], 5, labels=False) + 1
    intr['sd'] = pd.qcut(intr['strength'], 10, labels=False) + 1

    first = intr[intr['streak'] == 1].copy()
    first['sq'] = pd.cut(first['strength'], bins=[-np.inf] + list(edges[1:-1]) + [np.inf],
                         labels=False) + 1

    ob = sig[sig['seal_type'] == 'open_broken'].copy()
    ob['dq'] = pd.qcut(ob['low_depth'], 4, labels=False) + 1
    ob['strength'] = np.nan

    out = {}
    out['version'] = 'v42.0'
    out['generated_for'] = 'theory v3.4 seal strength and fill selection'
    out['evidence_grade'] = 'B'
    out['data_note'] = (
        'A-share daily panel, 2022-01-01 to 2026-12-16, same panel and signal '
        'definition as v39, v40 and v41. The strength index uses signal-day OHLC '
        'only; no minute data, seal time, order size or LHB seat information.')
    out['definitions'] = dict(
        low_depth='low / close - 1; closer to zero is stronger',
        intraday_run='close / open - 1; smaller is stronger',
        amplitude='signal-day amplitude; smaller is stronger',
        strength='mean percentile rank of low_depth, -intraday_run and -amplitude within intraday seals',
        quintiles='full-sample quintiles of strength, Q1 weakest to Q5 strongest; descriptive cut')
    out['sample'] = dict(
        start=START, end=END, n_days=int(len(cal)), n_stocks=int(d['code'].nunique()),
        n_signals=int(len(sig)), n_intraday=int(len(intr)),
        n_intraday_fill=int(intr['fill'].sum()),
        n_first_board_intraday=int(len(first)),
        n_open_broken=int(len(ob)))
    out['quintile_edges'] = [_safe(x) for x in edges.tolist()]
    out['component_corr'] = dict(
        (a, dict((b, _safe(intr[a].corr(intr[b]))) for b in
                 ('low_depth', 'intraday_run', 'amplitude', 'strength', 'fill', 'exec_oo')))
        for a in ('low_depth', 'intraday_run', 'amplitude', 'strength', 'fill', 'exec_oo'))

    out['quintiles_all'] = _quantile_table(intr, 'sq', 5)
    out['quintiles_fill'] = _quantile_table(intr[intr['fill']], 'sq', 5)
    out['deciles_fill'] = _quantile_table(intr[intr['fill']], 'sd', 10)
    out['first_board_quintiles'] = _quantile_table(first, 'sq', 5)
    out['open_broken_depth_quartiles'] = []
    for k in range(1, 5):
        z = ob[ob['dq'] == k]
        r = _row(z, 'D%d' % k)
        r['depth_min'] = _safe(z['low_depth'].min())
        r['depth_max'] = _safe(z['low_depth'].max())
        out['open_broken_depth_quartiles'].append(r)

    for c in ('r_low', 'r_run', 'r_amp'):
        intr['q_' + c[2:]] = pd.qcut(intr[c], 5, labels=False) + 1
    out['long_short'] = dict(
        fill_strength=_ls_days(intr[intr['fill']], 'sq', 5, 1),
        fill_strength_run=_ls_days(intr[intr['fill']], 'q_run', 5, 1),
        fill_strength_low=_ls_days(intr[intr['fill']], 'q_low', 5, 1),
        fill_strength_amp=_ls_days(intr[intr['fill']], 'q_amp', 5, 1),
        first_board_fill_strength=_ls_days(first[first['fill']], 'sq', 5, 1),
        all_strength=_ls_days(intr, 'sq', 5, 1))
    daily_diff = []
    for ci, z in intr[intr['fill']].groupby('ci'):
        a = z.loc[z['sq'] == 5, 'exec_oo']
        b = z.loc[z['sq'] == 1, 'exec_oo']
        if len(a) and len(b):
            daily_diff.append((ci, a.mean() - b.mean()))
    daily_diff = pd.Series(dict(daily_diff)).sort_index()
    out['bootstrap'] = dict(
        block_days=10, draws=2000,
        q5_minus_q1_mean=_safe(daily_diff.mean()) if len(daily_diff) else None,
        q5_minus_q1_ci=_bootstrap_ci(daily_diff))

    out['by_year_q5_fill'] = _year_rows(intr, 'sq', 5)

    work = intr.copy()
    work['fillf'] = work['fill'].astype(float)
    for c in CONTROLS:
        work[c] = pd.to_numeric(work[c], errors='coerce')
    work['const'] = 1.0
    out['fm_fill_sample'] = dict(
        m1_strength_only=_fm(work[work['fill']], 'exec_oo', ['const', 'strength']),
        m2_with_state_controls=_fm(work[work['fill']], 'exec_oo', ['const', 'strength'] + CONTROLS),
        m3_with_state_and_gap=_fm(work[work['fill']], 'exec_oo', ['const', 'strength'] + CONTROLS + ['gap']))
    out['fm_fill_probability'] = dict(
        m1_strength_only=_fm(work, 'fillf', ['const', 'strength']),
        m2_with_state_controls=_fm(work, 'fillf', ['const', 'strength'] + CONTROLS))
    out['selection_identity'] = dict(
        ('Q%d' % k, v41._selection(intr[intr['sq'] == k])) for k in range(1, 6))
    out['limits'] = (
        'Strength is an equal-weight percentile composite of three highly correlated daily '
        'OHLC proxies; it is descriptive and not a latent factor. Quintile cut uses the full '
        'sample and carries look-ahead only for grouping labels. FM regressions are '
        'cross-sectional daily regressions with state controls; no causal identification. '
        'No production parameter is changed.')

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with io.open(args.out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    print('wrote', args.out)
    print('intraday', len(intr), 'first', len(first), 'open_broken', len(ob))


if __name__ == '__main__':
    main()