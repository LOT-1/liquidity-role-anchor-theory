# coding=utf-8
"""v41: 日线封板形态与 T+1 可执行收益。

封板形态只用信号日 OHLC 识别：一字板、开盘涨停后开板、盘中封板。
输入 A 股日线面板，输出 research/v41/limit_up_seal_v41.json。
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

ROOT = os.path.dirname(HERE)
DEFAULT_DATA = os.path.join(ROOT, 'data', 'panel.parquet')
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v41', 'limit_up_seal_v41.json')

START = v39.START
END = v39.END
SEED = 20261224
TOL = 0.999
LABELS = ['intraday', 'one_word', 'open_broken']


def _safe(x):
    return v39._safe(x)


def _day_stats(x):
    daily = x.groupby('ci')['exec_oo'].agg(['size', 'mean'])
    mean = _safe(daily['mean'].mean())
    t = None
    if len(daily) >= 3:
        sd = daily['mean'].std(ddof=1)
        if sd > 0:
            t = _safe(daily['mean'].mean() / (sd / math.sqrt(len(daily))))
    return mean, t, int(daily.shape[0]), daily


def _row(x, label):
    day_mean, t_day, n_days, daily = _day_stats(x)
    return dict(
        seal_type=label, n=int(len(x)), n_days=n_days,
        fill_rate=_safe(x['fill'].mean()),
        paper=_safe(x['paper'].mean()),
        gap=_safe(x['gap'].mean()),
        gap_next=_safe(x['gap_next'].mean()),
        intraday=_safe(x['intra'].mean()),
        exec_oo=_safe(x['exec_oo'].mean()),
        exec_oc=_safe(x['exec_oc'].mean()),
        excess_exec=_safe(x['ex_exec'].mean()),
        win_exec=_safe((x['exec_oo'] > 0).mean()),
        day_mean=day_mean, t_day=t_day,
        event_minus_day=_safe(x['exec_oo'].mean() - day_mean) if day_mean is not None else None,
        turnover=_safe(x['turnover'].mean()),
        day_open_gap=_safe(x['day_open_gap'].mean()),
        low_depth=_safe(x['low_depth'].mean()),
        intraday_run=_safe(x['intraday_run'].mean()))


def _table(x, include_nofill=False):
    rows = [_row(x[x['seal_type'] == k], k) for k in LABELS]
    for r in rows:
        r['share'] = _safe(r['n'] / float(len(x))) if len(x) else None
    if include_nofill:
        r = _row(x[x['seal_type'].isin(LABELS)], 'all')
        r['share'] = 1.0 if len(x) else None
        rows.append(r)
    return rows


def _daily_subset(x):
    return x.groupby('ci')['exec_oo'].mean()


def _bootstrap(daily, block=10, n_boot=2000, seed=SEED):
    x = np.asarray(daily.dropna().values, dtype=float)
    n = len(x)
    if n < block * 2:
        return None
    rng = np.random.RandomState(seed)
    nb = int(math.ceil(n / float(block)))
    vals = []
    for _ in range(n_boot):
        starts = rng.randint(0, n - block + 1, size=nb)
        samp = np.concatenate([x[s:s + block] for s in starts])[:n]
        vals.append(samp.mean())
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def _within_day(x, flag):
    """Daily mean of (flagged - intraday), and its t-stat."""
    diffs = []
    for _, z in x.groupby('ci'):
        a = z.loc[z[flag], 'exec_oo']
        b = z.loc[(~z[flag]) & (z['seal_type'] == 'intraday'), 'exec_oo']
        if len(a) and len(b):
            diffs.append(a.mean() - b.mean())
    s = pd.Series(diffs, dtype=float).dropna()
    if len(s) < 3:
        return dict(n_days=int(len(s)), mean_diff=None, t=None)
    sd = s.std(ddof=1)
    t = s.mean() / (sd / math.sqrt(len(s))) if sd > 0 else None
    return dict(n_days=int(len(s)), mean_diff=_safe(s.mean()), t=_safe(t))


def _selection(x):
    r = x['exec_oo']
    i = x['fill'].astype(float)
    p = float(i.mean())
    all_m = float(r.mean())
    fill_m = float(r[i == 1].mean())
    nofill_m = float(r[i == 0].mean())
    cov = float(((i - p) * (r - all_m)).mean())
    return dict(
        n=int(len(x)), fill_n=int((i == 1).sum()), nofill_n=int((i == 0).sum()),
        fill_rate=_safe(p), mean_all=_safe(all_m),
        mean_fill=_safe(fill_m), mean_nofill=_safe(nofill_m),
        reconstructed=_safe(p * fill_m + (1.0 - p) * nofill_m),
        identity_error=_safe(abs(all_m - (p * fill_m + (1.0 - p) * nofill_m))),
        fill_minus_all=_safe(fill_m - all_m),
        cov_i_r=_safe(cov), cov_over_p=_safe(cov / p) if p else None,
        selection_identity_error=_safe(abs((fill_m - all_m) - cov / p)) if p else None)


def _year_rows(x):
    out = {}
    for year, y in x.groupby(x['date'].str[:4]):
        rows = []
        for k in LABELS:
            z = y[y['seal_type'] == k]
            if not len(z):
                continue
            day_mean, t_day, n_days, _ = _day_stats(z)
            rows.append(dict(seal_type=k, n=int(len(z)), n_days=n_days,
                             event_mean=_safe(z['exec_oo'].mean()),
                             day_mean=day_mean, t_day=t_day))
        out[str(year)] = rows
    return out


def _sensitivity(sig):
    out = []
    for tol in (0.995, 0.999, 0.9995, 1.0):
        one = (sig['open'] >= sig['close'] * tol) & (sig['low'] >= sig['close'] * tol)
        f = sig[one & sig['fill']]
        row = dict(tolerance=tol, n_one_word=int(one.sum()),
                   fill_rate=_safe(sig.loc[one, 'fill'].mean()))
        if len(f):
            dm, td, nd, _ = _day_stats(f)
            row.update(fill_n=int(len(f)), fill_days=nd,
                       fill_event_mean=_safe(f['exec_oo'].mean()),
                       fill_day_mean=dm, fill_t_day=td)
        out.append(row)
    return out


TOTAL_N = 0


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
    sig['one_word'] = (sig['open'] >= sig['close'] * TOL) & (sig['low'] >= sig['close'] * TOL)
    sig['open_broken'] = (sig['open'] >= sig['close'] * TOL) & (sig['low'] < sig['close'] * TOL)
    sig['seal_type'] = np.select(
        [sig['one_word'], sig['open_broken']], ['one_word', 'open_broken'], default='intraday')
    sig['day_open_gap'] = sig['open'] / sig['prev_close'] - 1.0
    sig['low_depth'] = sig['low'] / sig['close'] - 1.0
    sig['intraday_run'] = sig['close'] / sig['open'] - 1.0

    global TOTAL_N
    TOTAL_N = int(len(sig))
    first = sig[sig['streak'] == 1].copy()
    fill = sig[sig['fill']].copy()
    first_fill = first[first['fill']].copy()
    nofill = sig[~sig['fill']].copy()

    out = {}
    out['version'] = 'v41.0'
    out['generated_for'] = 'theory v3.3 seal shape and fill selection'
    out['evidence_grade'] = 'B'
    out['data_note'] = (
        'A-share daily panel, 2022-01-01 to 2026-12-16, same panel and signal '
        'definition as v39/v40. Seal shape uses signal-day OHLC only; no minute '
        'data, seal time, queue size or LHB seat information is available.')
    out['definitions'] = dict(
        one_word='open >= close * %.3f and low >= close * %.3f' % (TOL, TOL),
        open_broken='open >= close * %.3f and low < close * %.3f' % (TOL, TOL),
        intraday='open < close * %.3f' % TOL,
        fill='gap < board limit - 0.6 percentage points, same as v39')
    out['sample'] = dict(
        start=START, end=END, n_days=int(len(cal)),
        n_stocks=int(d['code'].nunique()), n_rows=int(len(d)),
        n_limit_up=int(d['lu'].sum()), n_signals=int(len(sig)),
        n_fill=int(len(fill)), fill_rate=_safe(len(fill) / float(len(sig))),
        n_first_board=int(len(first)), n_first_board_fill=int(len(first_fill)))

    out['tables'] = dict(
        all=_table(sig),
        fill=_table(fill),
        nofill=_table(nofill),
        first_board_all=_table(first),
        first_board_fill=_table(first_fill))

    out['by_year_first_board_all'] = _year_rows(first)
    out['by_year_first_board_fill'] = _year_rows(first_fill)

    out['selection_identity'] = dict(
        all_signals=dict(
            one_word=_selection(sig[sig['one_word']]),
            open_broken=_selection(sig[sig['open_broken']]),
            intraday=_selection(sig[sig['seal_type'] == 'intraday'])),
        first_board=dict(
            one_word=_selection(first[first['one_word']]),
            open_broken=_selection(first[first['open_broken']]),
            intraday=_selection(first[first['seal_type'] == 'intraday'])))

    out['within_day'] = dict(
        all=dict(one_word=_within_day(sig, 'one_word'),
                 open_broken=_within_day(sig, 'open_broken')),
        fill=dict(one_word=_within_day(fill, 'one_word'),
                  open_broken=_within_day(fill, 'open_broken')),
        first_board_fill=dict(one_word=_within_day(first_fill, 'one_word'),
                              open_broken=_within_day(first_fill, 'open_broken')))

    ow_fill_daily = _daily_subset(fill[fill['one_word']])
    ow_first_fill_daily = _daily_subset(first_fill[first_fill['one_word']])
    out['bootstrap'] = dict(
        block_days=10, draws=2000,
        one_word_fill_mean=_safe(ow_fill_daily.mean()),
        one_word_fill_ci=_bootstrap(ow_fill_daily),
        one_word_first_board_fill_mean=_safe(ow_first_fill_daily.mean()),
        one_word_first_board_fill_ci=_bootstrap(ow_first_fill_daily))

    out['threshold_sensitivity'] = _sensitivity(sig)
    out['limits'] = (
        'Seal shape is a daily OHLC proxy; seal time, order size, queue position, '
        'open-board count and LHB seats are unobserved. One-word fill sample is a '
        'conditional subset: next-day open must be below the board limit. No '
        'production parameter is changed.')

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with io.open(args.out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True))
    print('wrote', args.out)
    print('signals', len(sig), 'one_word', int(sig['one_word'].sum()),
          'open_broken', int(sig['open_broken'].sum()),
          'intraday', int((sig['seal_type'] == 'intraday').sum()))


if __name__ == '__main__':
    main()