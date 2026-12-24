# -*- coding: utf-8 -*-
"""v44: 低风险溢价的来源、成本与容量（日线，T+1 开盘可执行口径）。

样本为 2022-01-01 至 2026-12-16 的 A 股日线面板，剔除 ST、停牌、上市未满 60 日，
并剔除单日绝对涨跌幅超过 25% 的除权除息或异常记录及其前后窗口，避免拆股污染波动率与动量。
信号在 t 日收盘可见，t+1 日开盘买入，t+6 日开盘卖出。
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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA = os.path.join(ROOT, 'data', 'panel.parquet')
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v44', 'low_risk_premium_v44.json')

BOARD20 = ('300', '301', '302', '688', '689')
START = '2022-01-01'
END = '2026-12-16'
DATA_START = '2021-09-01'
WARMUP = 60
SEED = 20261224
PERIODS_PER_YEAR = 242.0 / 5.0


def _safe(x):
    if x is None:
        return None
    if isinstance(x, (np.floating, float)):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def jsonable(o):
    if isinstance(o, dict):
        return dict((k, jsonable(v)) for k, v in o.items())
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.floating, float)):
        if math.isnan(o) or math.isinf(o):
            return None
        return float(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o


def _day_t(daily):
    d = pd.Series(daily).dropna()
    if len(d) < 3:
        return None, None
    sd = d.std(ddof=1)
    t = d.mean() / (sd / math.sqrt(len(d))) if sd > 0 else None
    return _safe(d.mean()), _safe(t)


def _median_finite(values):
    arr = np.array([v for v in values if v is not None and np.isfinite(v)], dtype=float)
    if len(arr) == 0:
        return None
    return _safe(float(np.median(arr)))


def _nw_t(series, lag=5):
    x = np.asarray(pd.Series(series).dropna().values, dtype=float)
    T = len(x)
    if T < 10:
        return None
    m = x.mean()
    e = x - m
    lr = float(np.dot(e, e)) / T
    for j in range(1, min(lag, T - 1) + 1):
        lr += 2.0 * (1.0 - j / (float(lag) + 1.0)) * float(np.dot(e[j:], e[:-j])) / T
    if lr <= 0:
        return None
    return _safe(m / math.sqrt(lr / T))


def _boot_ci(series, block=10, n_boot=2000, seed=SEED):
    x = np.asarray(pd.Series(series).dropna().values, dtype=float)
    n = len(x)
    if n < block * 2:
        return None
    rng = np.random.RandomState(seed)
    nb = int(math.ceil(n / float(block)))
    means = np.empty(n_boot, dtype=float)
    for i in range(n_boot):
        starts = rng.randint(0, n - block + 1, size=nb)
        samp = np.concatenate([x[s:s + block] for s in starts])[:n]
        means[i] = samp.mean()
    return [_safe(np.percentile(means, 2.5)), _safe(np.percentile(means, 97.5))]


def load_panel(path):
    cols = ['code', 'date', 'open', 'close', 'high', 'low',
            'volume', 'amount', 'pct', 'turnover', 'isST']
    d = pd.read_parquet(path, columns=cols)
    d = d[(d['date'] >= DATA_START) & (d['date'] <= END)].copy()
    d = d[(d['open'] > 0) & (d['close'] > 0) & (d['high'] > 0) & (d['low'] > 0) &
          (d['volume'] > 0) & (d['amount'] > 0)]
    d = d.sort_values(['code', 'date']).reset_index(drop=True)
    cal = sorted(d['date'].unique())
    cmap = {x: i for i, x in enumerate(cal)}
    d['ci'] = d['date'].map(cmap).astype(np.int32)
    return d, cal


def build_base(d):
    g = d.groupby('code', sort=False)
    d['row'] = g.cumcount() + 1
    d['board20'] = d['code'].str[:3].isin(BOARD20)
    d['lim_pct'] = np.where(d['isST'] == 1, 5.0, np.where(d['board20'], 20.0, 10.0))
    d['pre_close'] = g['close'].shift(1)

    for k in (1, 6):
        d['open%d' % k] = g['open'].shift(-k)
        d['ci%d' % k] = g['ci'].shift(-k)
    d['limit_price1'] = np.round(d['close'] * (1.0 + d['lim_pct'] / 100.0), 2)
    d['valid1'] = (d['ci1'] == d['ci'] + 1)
    d['fill'] = d['valid1'] & (d['open1'] < d['limit_price1'] - 0.001) & (d['open1'] > 0)
    d['exec5'] = np.where(d['fill'] & (d['ci6'] == d['ci'] + 6),
                          d['open6'] / d['open1'] - 1.0, np.nan)

    bad = (d['pct'].abs() > 25).astype(int)
    d['_bad'] = bad
    d['_bad_cum'] = d.groupby('code', sort=False)['_bad'].cumsum()
    prev_cum = d.groupby('code', sort=False)['_bad_cum'].shift(60).fillna(0)
    d['bad_prev60'] = d['_bad_cum'] - prev_cum
    fut = np.zeros(len(d), dtype=np.int16)
    for k in range(1, 7):
        fut = fut + d.groupby('code', sort=False)['_bad'].shift(-k).fillna(0).astype(np.int16).values
    d['bad_fut6'] = fut
    d['clean'] = ((d['bad_prev60'] == 0) & (d['bad_fut6'] == 0)).astype(int)

    base_pre = (d['date'] >= START) & (d['row'] > WARMUP) & (d['isST'] == 0)
    d['sample'] = (base_pre & (d['clean'] == 1)).values
    meta = dict(
        n_clean_excluded=int((base_pre & (d['clean'] == 0)).sum()),
        n_extreme_events=int(d.loc[base_pre, '_bad'].sum()),
    )
    return d, meta


def add_features(d):
    close_w = d.pivot(index='date', columns='code', values='close').sort_index()
    ret_w = d.pivot(index='date', columns='code', values='pct').sort_index() / 100.0
    turn_w = d.pivot(index='date', columns='code', values='turnover').sort_index()
    amt_w = d.pivot(index='date', columns='code', values='amount').sort_index()

    pstd20_w = close_w.rolling(20, min_periods=20).std()
    vol20_w = ret_w.rolling(20, min_periods=18).std()
    maxret20_w = ret_w.rolling(20, min_periods=18).max()
    turn20_w = turn_w.rolling(20, min_periods=20).mean()
    amt20_w = amt_w.rolling(20, min_periods=20).mean()
    mom20_w = close_w / close_w.shift(20) - 1.0
    rev5_w = close_w / close_w.shift(5) - 1.0

    mkt = ret_w.mean(axis=1)
    r0 = ret_w.fillna(0.0)
    cnt60 = ret_w.notna().rolling(60, min_periods=1).sum()
    mean_x = r0.rolling(60, min_periods=60).mean()
    mean_y = mkt.rolling(60, min_periods=60).mean()
    mean_xy = r0.mul(mkt, axis=0).rolling(60, min_periods=60).mean()
    mean_y2 = (mkt * mkt).rolling(60, min_periods=60).mean()
    cov = mean_xy.sub(mean_x.mul(mean_y, axis=0), axis=0)
    var = mean_y2 - mean_y * mean_y
    beta60_w = cov.div(var, axis=0).where(cnt60 >= 45)

    feats = {
        'pstd20': pstd20_w, 'vol20': vol20_w, 'maxret20': maxret20_w,
        'turn20': turn20_w, 'amt20': amt20_w, 'mom20': mom20_w,
        'rev5': rev5_w, 'beta60': beta60_w,
    }
    mi = pd.MultiIndex.from_arrays([d['date'].values, d['code'].values])
    for name, w in feats.items():
        d[name] = w.stack().reindex(mi).values
    d['log_price'] = np.log(d['close'])
    d['log_amt20'] = np.log(d['amt20'].where(d['amt20'] > 0))

    base = d['sample']
    rank_cols = ['pstd20', 'vol20', 'turn20', 'turnover', 'log_amt20', 'log_price',
                 'beta60', 'mom20', 'rev5', 'maxret20']
    for c in rank_cols:
        d[c + '_r'] = np.nan
        d.loc[base, c + '_r'] = d.loc[base].groupby('date')[c].rank(pct=True)
    return d


def signal_defs(d, base):
    return {
        'pstd20_low20': base & (d['pstd20_r'] <= 0.2),
        'vol20_low20': base & (d['vol20_r'] <= 0.2),
        'turn1_low20': base & (d['turnover_r'] <= 0.2),
        'turn20_low20': base & (d['turn20_r'] <= 0.2),
        'composite_low20': base & (((1.0 - d['vol20_r']) + (1.0 - d['turn20_r'])) / 2.0 >= 0.8),
    }


def daily_eval(d, mask, mkt5, fill5, label):
    x = d.loc[mask & fill5]
    daily = x.groupby('date')['exec5'].mean()
    mu, t = _day_t(daily)
    ex = (daily - mkt5.reindex(daily.index)).dropna()
    ex_mu, ex_t = _day_t(ex)
    yearly = {}
    for yr, y in x.groupby(x['date'].str[:4]):
        yd = y.groupby('date')['exec5'].mean()
        yex = yd - mkt5.reindex(yd.index)
        yearly[str(yr)] = dict(n=int(len(y)), days=int(len(yd)),
                               mean=_safe(yd.mean()), bench=_safe(mkt5.reindex(yd.index).mean()),
                               excess=_safe(yex.mean()),
                               excess_t=_day_t(yex)[1])
    return dict(label=label, n=int(len(x)), days=int(len(daily)),
                mean=mu, t=t, excess_mean=ex_mu, excess_t=ex_t,
                excess_ci=_boot_ci(ex), yearly=yearly)


def quintile_table(d, rank_col, fill5, mkt5, name):
    mask = fill5 & d[rank_col].notna()
    q = np.ceil(d.loc[mask, rank_col].values * 5.0)
    q = np.clip(q, 1, 5).astype(int)
    x = d.loc[mask, ['date', 'exec5']].copy()
    x['q'] = q
    cell = x.groupby(['date', 'q'])['exec5'].agg(['mean', 'size']).reset_index()
    cell['excess'] = cell['mean'] - cell['date'].map(mkt5)
    rows = []
    for qq in range(1, 6):
        z = cell[cell['q'] == qq]
        mu, t = _day_t(z['excess'])
        rows.append(dict(q=qq, days=int(len(z)), avg_n=_safe(z['size'].mean()),
                         excess_mean=mu, excess_t=t))
    return dict(name=name, rows=rows)


def double_sort(d, row_rank, col_rank, fill5, mkt5, row_name, col_name):
    mask = fill5 & d[row_rank].notna() & d[col_rank].notna()
    x = d.loc[mask, ['date', 'exec5']].copy()
    x['rq'] = np.clip(np.ceil(d.loc[mask, row_rank].values * 5.0), 1, 5).astype(int)
    x['cq'] = np.clip(np.ceil(d.loc[mask, col_rank].values * 5.0), 1, 5).astype(int)
    cell = x.groupby(['date', 'rq', 'cq'])['exec5'].agg(['mean', 'size']).reset_index()
    cell['excess'] = cell['mean'] - cell['date'].map(mkt5)
    rows = []
    for r in range(1, 6):
        for c in range(1, 6):
            z = cell[(cell['rq'] == r) & (cell['cq'] == c)]
            mu, t = _day_t(z['excess'])
            rows.append(dict(row_q=r, col_q=c, days=int(len(z)),
                             avg_n=_safe(z['size'].mean()),
                             excess_mean=mu, excess_t=t))
    return dict(row_name=row_name, col_name=col_name, rows=rows)


def fm_regressions(d, fill5):
    reg = d.loc[fill5, ['date', 'exec5', 'vol20_r', 'pstd20_r', 'turn20_r', 'turnover_r',
                         'log_amt20_r', 'log_price_r', 'beta60_r', 'mom20_r', 'rev5_r',
                         'maxret20_r']].copy()
    reg['low_vol'] = 1.0 - reg['vol20_r']
    reg['low_pstd'] = 1.0 - reg['pstd20_r']
    reg['low_turn20'] = 1.0 - reg['turn20_r']
    reg['low_turn1'] = 1.0 - reg['turnover_r']
    controls = ['log_amt20_r', 'log_price_r', 'beta60_r', 'mom20_r', 'rev5_r', 'maxret20_r']
    reg = reg.dropna(subset=['low_vol', 'low_pstd', 'low_turn20', 'low_turn1',
                             'exec5'] + controls)
    models = [
        ('M1_low_vol', ['low_vol']),
        ('M2_low_pstd', ['low_pstd']),
        ('M3_low_turn1', ['low_turn1']),
        ('M4_low_turn20', ['low_turn20']),
        ('M5_joint_vol_turn', ['low_vol', 'low_turn20']),
        ('M6_vol_turn20_controls', ['low_vol', 'low_turn20'] + controls),
        ('M7_vol_turn1_controls', ['low_vol', 'low_turn1'] + controls),
        ('M8_pstd_turn20_controls', ['low_pstd', 'low_turn20'] + controls),
        ('M9_turn20_controls', ['low_turn20'] + controls),
    ]
    res = dict((name, []) for name, _ in models)
    r2s = dict((name, []) for name, _ in models)
    for dt, grp in reg.groupby('date', sort=True):
        y = grp['exec5'].values
        for name, xs in models:
            X = np.column_stack([np.ones(len(grp))] + [grp[c].values for c in xs])
            b, _, _, _ = np.linalg.lstsq(X, y, rcond=None)
            res[name].append(b)
            pred = X.dot(b)
            ss_tot = float(((y - y.mean()) ** 2).sum())
            r2s[name].append(1.0 - float(((y - pred) ** 2).sum()) / ss_tot if ss_tot > 0 else np.nan)
    out = dict(n_rows=int(len(reg)), n_days=int(reg['date'].nunique()), models={})
    for name, xs in models:
        arr = np.array(res[name])
        terms = {}
        for i, c in enumerate(xs):
            s = arr[:, i + 1]
            mu = float(s.mean())
            sd = float(s.std(ddof=1))
            terms[c] = dict(mean_pct=_safe(mu * 100.0),
                            naive_t=_safe(mu / sd * math.sqrt(len(s)) if sd > 0 else None),
                            nw_t=_nw_t(s, lag=5),
                            ci_pct=([_safe(v * 100.0) for v in _boot_ci(s, block=10, n_boot=1000)]
                                    if c.startswith('low_') else None))
        out['models'][name] = dict(terms=terms, r2=_safe(np.nanmean(r2s[name])),
                                   days=int(len(arr)))
    return out


def amount_groups(d, base, fill5, mkt5):
    q = np.ceil(d.loc[base, 'log_amt20_r'].values * 5.0)
    d['amt_q'] = np.nan
    d.loc[base, 'amt_q'] = np.clip(q, 1, 5)
    rows = []
    for qq in range(1, 6):
        g = base & (d['amt_q'] == qq)
        entry = dict(q=qq, days=0, avg_n=0,
                     median_amt20_yi=_safe(d.loc[g & fill5, 'amt20'].median() / 1e8))
        specs = [
            ('low_vol', g & (d['vol20_r'] <= 0.2)),
            ('high_vol', g & (d['vol20_r'] >= 0.8)),
            ('low_turn20', g & (d['turn20_r'] <= 0.2)),
            ('high_turn20', g & (d['turn20_r'] >= 0.8)),
            ('low_turn1', g & (d['turnover_r'] <= 0.2)),
            ('high_turn1', g & (d['turnover_r'] >= 0.8)),
        ]
        for label, m in specs:
            r = daily_eval(d, m, mkt5, fill5, label)
            entry[label] = dict(n=r['n'], days=r['days'], avg_n=_safe(r['n'] / float(r['days']) if r['days'] else None),
                                excess_mean=r['excess_mean'], excess_t=r['excess_t'])
            if label.startswith('low_'):
                entry['days'] = r['days']
                entry['avg_n'] = _safe(r['n'] / float(r['days']) if r['days'] else None)
        # low minus high spread
        for prefix, low, high in (('vol', 'low_vol', 'high_vol'),
                                  ('turn20', 'low_turn20', 'high_turn20'),
                                  ('turn1', 'low_turn1', 'high_turn1')):
            sp = _specific_spread(d, g, prefix, fill5, mkt5)
            entry[prefix + '_spread'] = dict(mean=sp[0], t=sp[1])
        rows.append(entry)
    return rows


def _specific_spread(d, g, prefix, fill5, mkt5):
    col = 'vol20_r' if prefix == 'vol' else ('turn20_r' if prefix == 'turn20' else 'turnover_r')
    lo = d.loc[g & (d[col] <= 0.2) & fill5].groupby('date')['exec5'].mean()
    hi = d.loc[g & (d[col] >= 0.8) & fill5].groupby('date')['exec5'].mean()
    sp = (lo - hi).dropna()
    return _day_t(sp)


def one_way(prev, cur):
    if prev is None:
        return 1.0
    wp = 1.0 / len(prev)
    wc = 1.0 / len(cur)
    diff = 0.0
    for c in prev | cur:
        diff += abs((wc if c in cur else 0.0) - (wp if c in prev else 0.0))
    return 0.5 * diff


def portfolio_metrics(rows):
    if not rows:
        return None
    ret = np.array([r['ret'] for r in rows], dtype=float)
    bench = np.array([r['bench'] for r in rows], dtype=float)
    excess = ret - bench
    turn = np.array([r['turnover'] for r in rows], dtype=float)
    n = len(rows)
    mu, t = _day_t(ret)
    emu, et = _day_t(excess)
    vol = ret.std(ddof=1)
    eq = np.cumprod(1.0 + ret)
    peak = np.maximum.accumulate(eq)
    mdd = float((eq / peak - 1.0).min()) if n else None
    ann = float(eq[-1] ** (PERIODS_PER_YEAR / n) - 1.0) if eq[-1] > 0 else None
    out = dict(
        periods=int(n),
        avg_holdings=_safe(np.mean([r['n'] for r in rows])),
        mean_pct=_safe(mu * 100.0 if mu is not None else None),
        mean_t=_safe(t),
        excess_mean_pct=_safe(emu * 100.0 if emu is not None else None),
        excess_t=_safe(et),
        excess_nw_t=_nw_t(excess, lag=1),
        excess_ci_pct=([_safe(v * 100.0) for v in _boot_ci(excess, block=5, n_boot=1000)]
                       if n >= 20 else None),
        win_rate=_safe((ret > 0).mean()),
        ann_return=_safe(ann),
        ann_vol=_safe(vol * math.sqrt(PERIODS_PER_YEAR)),
        sharpe=_safe(mu / vol * math.sqrt(PERIODS_PER_YEAR) if vol > 0 and mu is not None else None),
        max_drawdown=_safe(mdd),
        turnover_avg_excl_first=_safe(turn[1:].mean() if n > 1 else None),
        turnover_avg_all=_safe(turn.mean()),
        capacity_yi_median_of_min=_median_finite([r['cap_min'] for r in rows]),
        capacity_yi_median_of_p25=_median_finite([r['cap_p25'] for r in rows]),
        capacity_yi_median_of_med=_median_finite([r['cap_med'] for r in rows]),
        yearly={},
    )
    # annualized excess simple and compounded spread
    out['ann_excess_pct'] = _safe(emu * PERIODS_PER_YEAR * 100.0 if emu is not None else None)
    for yr in sorted(set(r['date'][:4] for r in rows)):
        z = np.array([r['excess'] for r in rows if r['date'][:4] == yr])
        out['yearly'][yr] = dict(periods=int(len(z)), excess_mean_pct=_safe(z.mean() * 100.0))

    steady = turn[1:] if n > 1 else turn
    tstat = float(steady.mean())
    out['breakeven_oneway_bp'] = _safe(emu / (2.0 * tstat) * 10000.0 if tstat > 0 and emu is not None else None)
    cost = {}
    for c1 in (5, 10, 15, 25):
        net = ret - 2.0 * turn * c1 / 10000.0
        nex = net - bench
        nmu, nt = _day_t(nex)
        nvol = net.std(ddof=1)
        cost['ow%d' % c1] = dict(
            net_mean_pct=_safe((_day_t(net)[0] or 0) * 100.0),
            net_excess_mean_pct=_safe(nmu * 100.0 if nmu is not None else None),
            net_excess_t=_safe(nt),
            net_sharpe=_safe(_day_t(net)[0] / nvol * math.sqrt(PERIODS_PER_YEAR) if nvol > 0 and _day_t(net)[0] is not None else None),
            net_ann_excess_pct=_safe(nmu * PERIODS_PER_YEAR * 100.0 if nmu is not None else None),
        )
    out['cost_sensitivity'] = cost
    return out


def weekly_portfolios(d, base, fill5, mkt5):
    pool = d.loc[fill5, ['code', 'date', 'exec5', 'amt20', 'vol20_r', 'pstd20_r',
                         'turn20_r', 'turnover_r']].copy()
    pool['comp'] = ((1.0 - pool['vol20_r']) + (1.0 - pool['turn20_r'])) / 2.0
    pool = pool.sort_values(['date', 'code']).reset_index(drop=True)
    date_arr = pool['date'].values
    rebal_dates = sorted(d.loc[base, 'date'].unique())[::5]
    sig = {
        'low_pstd20': pool['pstd20_r'].values <= 0.2,
        'low_vol20': pool['vol20_r'].values <= 0.2,
        'low_turn1': pool['turnover_r'].values <= 0.2,
        'low_turn20': pool['turn20_r'].values <= 0.2,
        'composite': pool['comp'].values >= 0.8,
    }
    series = dict((k, []) for k in sig)
    prev = dict((k, None) for k in sig)
    for dt in rebal_dates:
        l = int(np.searchsorted(date_arr, dt, side='left'))
        r = int(np.searchsorted(date_arr, dt, side='right'))
        if r <= l:
            continue
        sub = pool.iloc[l:r]
        codes = sub['code'].values
        rets = sub['exec5'].values
        amts = sub['amt20'].values
        bench = float(mkt5[dt]) if dt in mkt5.index else np.nan
        for k, m in sig.items():
            sel = m[l:r]
            cur = set(codes[sel].tolist())
            if not cur:
                continue
            ret = float(rets[sel].mean())
            amt = amts[sel]
            amt = amt[np.isfinite(amt)]
            n = len(cur)
            turn = one_way(prev[k], cur)
            prev[k] = cur
            series[k].append(dict(
                date=dt, n=n, ret=ret, bench=bench, excess=ret - bench, turnover=turn,
                cap_min=float(n * 0.05 * amt.min() / 1e8) if len(amt) else np.nan,
                cap_p25=float(n * 0.05 * np.percentile(amt, 25) / 1e8) if len(amt) else np.nan,
                cap_med=float(n * 0.05 * np.median(amt) / 1e8) if len(amt) else np.nan,
            ))
    out = {}
    for k, rows in series.items():
        out[k] = portfolio_metrics(rows)
    first_rows = series.get('low_turn20') or next((v for v in series.values() if v), [])
    bench_metrics = None
    if first_rows:
        b = np.array([r['bench'] for r in first_rows], dtype=float)
        bmu, bt = _day_t(b)
        bvol = b.std(ddof=1)
        beq = np.cumprod(1.0 + b)
        bpeak = np.maximum.accumulate(beq)
        n = len(b)
        bench_metrics = dict(
            periods=int(n), mean_pct=_safe(bmu * 100.0 if bmu is not None else None),
            mean_t=_safe(bt),
            ann_return=_safe(float(beq[-1] ** (PERIODS_PER_YEAR / n) - 1.0)) if beq[-1] > 0 else None,
            ann_vol=_safe(bvol * math.sqrt(PERIODS_PER_YEAR)),
            sharpe=_safe(bmu / bvol * math.sqrt(PERIODS_PER_YEAR) if bvol > 0 and bmu is not None else None),
            max_drawdown=_safe(float((beq / bpeak - 1.0).min())),
        )
    return out, len(rebal_dates), bench_metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    d, cal = load_panel(args.data)
    d, meta = build_base(d)
    d = add_features(d)

    base = d['sample']
    fill5 = base & d['exec5'].notna()
    mkt5 = d.loc[fill5].groupby('date')['exec5'].mean()
    signal = signal_defs(d, base)

    baseline = {}
    for k, m in signal.items():
        baseline[k] = daily_eval(d, m, mkt5, fill5, k)

    ls = {}
    for name, lo, hi in (('vol20', 'vol20_r', 'vol20_r'),
                         ('pstd20', 'pstd20_r', 'pstd20_r'),
                         ('turn20', 'turn20_r', 'turn20_r'),
                         ('turn1', 'turnover_r', 'turnover_r')):
        daily_lo = d.loc[base & (d[lo] <= 0.2) & fill5].groupby('date')['exec5'].mean()
        daily_hi = d.loc[base & (d[hi] >= 0.8) & fill5].groupby('date')['exec5'].mean()
        sp = (daily_lo - daily_hi).dropna()
        mu, t = _day_t(sp)
        ls[name] = dict(days=int(len(sp)), mean=mu, t=t, nw_t=_nw_t(sp, lag=5),
                        ci=_boot_ci(sp))

    quintiles = dict(
        pstd20=quintile_table(d, 'pstd20_r', fill5, mkt5, '价格标准差20日'),
        vol20=quintile_table(d, 'vol20_r', fill5, mkt5, '收益波动率20日'),
        turn1=quintile_table(d, 'turnover_r', fill5, mkt5, '当日换手率'),
        turn20=quintile_table(d, 'turn20_r', fill5, mkt5, '20日均换手率'),
    )
    ds_vol = double_sort(d, 'vol20_r', 'turn20_r', fill5, mkt5, 'vol20', 'turn20')
    ds_pstd = double_sort(d, 'pstd20_r', 'turn20_r', fill5, mkt5, 'pstd20', 'turn20')
    fm = fm_regressions(d, fill5)
    amt = amount_groups(d, base, fill5, mkt5)
    ports, n_rebal, bench_weekly = weekly_portfolios(d, base, fill5, mkt5)

    # rank correlations on base
    corr_cols = ['pstd20_r', 'vol20_r', 'turn20_r', 'turnover_r', 'log_price_r',
                 'log_amt20_r', 'beta60_r']
    corr = d.loc[base, corr_cols].corr().round(3)
    corr_out = dict((c, dict((c2, _safe(corr.loc[c, c2])) for c2 in corr_cols)) for c in corr_cols)

    summary = dict(
        n_signal=len(baseline),
        pstd_excess=baseline['pstd20_low20']['excess_mean'],
        vol_excess=baseline['vol20_low20']['excess_mean'],
        turn1_excess=baseline['turn1_low20']['excess_mean'],
        turn20_excess=baseline['turn20_low20']['excess_mean'],
        fm_joint_low_vol=fm['models']['M6_vol_turn20_controls']['terms']['low_vol']['mean_pct'],
        fm_joint_low_turn20=fm['models']['M6_vol_turn20_controls']['terms']['low_turn20']['mean_pct'],
        weekly_low_turn20_excess=ports['low_turn20']['excess_mean_pct'] if ports['low_turn20'] else None,
        weekly_low_turn20_breakeven_bp=ports['low_turn20']['breakeven_oneway_bp'] if ports['low_turn20'] else None,
        weekly_low_vol_excess=ports['low_vol20']['excess_mean_pct'] if ports['low_vol20'] else None,
    )

    out = dict(
        version='v44.0',
        generated_for='theory v3.6 net edge boundaries: low-risk premium anatomy',
        evidence_grade='B',
        data_note=('A-share daily panel, 2022-01-01 to 2026-12-16, local research cache; '
                   'ST, suspended, first 60 days excluded; rows within 60 days before or 6 days after '
                   'an absolute daily move above 25% excluded to avoid corporate-action contamination; '
                   'signal at t close, entry t+1 open, exit t+6 open; unfillable limit-up opens excluded; '
                   'no costs in baseline, cost and capacity proxies are approximate; prices not independently '
                   'audited for dividends/splits/delisting.'),
        sample=dict(start=START, end=END,
                    n_days=int(d.loc[base, 'date'].nunique()),
                    n_stocks=int(d.loc[base, 'code'].nunique()),
                    n_rows=int(base.sum()),
                    n_rebalance_dates=int(n_rebal),
                    n_clean_excluded=meta['n_clean_excluded'],
                    n_extreme_events=meta['n_extreme_events']),
        market=dict(h5=dict(mean=_safe(mkt5.mean()), t=_day_t(mkt5)[1], days=int(len(mkt5)),
                            ann_simple_pct=_safe(mkt5.mean() * PERIODS_PER_YEAR * 100.0))),
        correlations=corr_out,
        baseline=baseline,
        long_short=ls,
        quintiles=quintiles,
        double_sort_vol_turn=ds_vol,
        double_sort_pstd_turn=ds_pstd,
        fm=fm,
        amount_groups=amt,
        portfolios=ports,
        benchmark_weekly=bench_weekly,
        summary=summary,
    )
    odir = os.path.dirname(args.out)
    if not os.path.isdir(odir):
        os.makedirs(odir)
    with io.open(args.out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(jsonable(out), ensure_ascii=False, indent=2))
    print('wrote', args.out)
    print('sample', out['sample'])
    print('market %.4f%% t=%.2f' % (mkt5.mean() * 100, _day_t(mkt5)[1] or 0))
    for k, v in baseline.items():
        print('%-18s mean=%7.3f%% t=%5.2f ex=%7.3f%% tex=%5.2f ci=[%.3f%%, %.3f%%]' % (
            k, (v['mean'] or 0) * 100, v['t'] or 0, (v['excess_mean'] or 0) * 100,
            v['excess_t'] or 0,
            (v['excess_ci'][0] if v['excess_ci'] else 0) * 100,
            (v['excess_ci'][1] if v['excess_ci'] else 0) * 100))
    for k, v in ls.items():
        print('LS %-8s mean=%7.3f%% t=%5.2f nw_t=%5.2f' % (
            k, (v['mean'] or 0) * 100, v['t'] or 0, v['nw_t'] or 0))
    print('FM M6 low_vol %.3f%% nw_t %.2f | low_turn20 %.3f%% nw_t %.2f' % (
        fm['models']['M6_vol_turn20_controls']['terms']['low_vol']['mean_pct'],
        fm['models']['M6_vol_turn20_controls']['terms']['low_vol']['nw_t'],
        fm['models']['M6_vol_turn20_controls']['terms']['low_turn20']['mean_pct'],
        fm['models']['M6_vol_turn20_controls']['terms']['low_turn20']['nw_t']))
    print('BENCH weekly', bench_weekly)
    for k, v in ports.items():
        if v:
            print('PORT %-12s n=%d ann=%6.2f%% ex=%7.3f%%/5d tex=%5.2f turn=%.1f%% BE=%.1fbp cap_med=%.1f亿' % (
                k, v['periods'], (v['ann_return'] or 0) * 100,
                (v['excess_mean_pct'] or 0), v['excess_t'] or 0,
                (v['turnover_avg_excl_first'] or 0) * 100,
                v['breakeven_oneway_bp'] or 0, v['capacity_yi_median_of_med'] or 0))


if __name__ == '__main__':
    sys.exit(main())