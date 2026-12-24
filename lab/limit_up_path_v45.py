# -*- coding: utf-8 -*-
"""v45: 涨停前路径、后续回踩与“连续两日放量出逃”检验。

样本为 2022-01-01 至 2026-12-16 的 A 股日线面板，信号与 v39 一致：
t 日收盘涨停、上市满 60 个交易日、t+1 与 t+2 均有交易数据。t+1 开盘可买
沿用 v39 的定义（open1 / close - 1 < 涨跌幅限制 - 0.6%）。主样本为首板
（streak == 1），全样本作为对照。

路径分类在日线口径下构造：
  one_word          开盘即涨停且全天最低价不低于收盘价（v41 口径）
  open_broken       开盘触及涨停、盘中打开、收盘回封
  underwater_long   盘中封板且开盘低于前收（水下长阳）
  abovewater_short  盘中封板、开盘不低于前收、收盘/开盘涨幅不高于全样本中位数
  abovewater_long   盘中封板、开盘不低于前收、收盘/开盘涨幅高于中位数

后续路径只看 t+1 至 t+5 的日线最高、最低、收盘与 t+6 开盘，不引入分钟数据、
封单、开板次数或龙虎榜。结果输出到 research/v45/limit_up_path_v45.json。
"""
from __future__ import print_function

import argparse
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
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v45', 'limit_up_path_v45.json')

SEED = 20261225
COST_BP = 0.001
CLASS_ORDER = ['underwater_long', 'abovewater_short', 'abovewater_long',
               'one_word', 'open_broken']
VIDEO_CLASSES = ['underwater_long', 'abovewater_short', 'one_word']
CONTROLS_PRE = ['pre20', 'pre5', 'dist_high60', 'vol20', 'turn20',
                'board20']
CONTROLS_SEAL = ['turnover', 'turn_ratio', 'amt_ratio']


def _safe(x):
    if x is None:
        return None
    if isinstance(x, (np.bool_,)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(x)
    return x


def jsonable(o):
    if isinstance(o, dict):
        return dict((str(k), jsonable(v)) for k, v in o.items())
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        if math.isnan(o) or math.isinf(o):
            return None
        return float(o)
    return o


def _day_t(series):
    d = pd.Series(series).dropna()
    if len(d) < 3:
        return None, None
    sd = d.std(ddof=1)
    t = d.mean() / (sd / math.sqrt(len(d))) if sd > 0 else None
    return _safe(d.mean()), _safe(t)


def _nw_t(series, lag=5):
    x = np.asarray(pd.Series(series).dropna().values, dtype=float)
    n = len(x)
    if n < 10:
        return None
    m = x.mean()
    e = x - m
    lr = float(np.dot(e, e)) / n
    for j in range(1, min(lag, n - 1) + 1):
        lr += 2.0 * (1.0 - j / (float(lag) + 1.0)) * float(np.dot(e[j:], e[:-j])) / n
    if lr <= 0:
        return None
    return _safe(m / math.sqrt(lr / n))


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


def load_signals(path):
    d, cal = v40.load_state_panel(path)
    sig, mkt = v39.build_signals(d, cal)
    sig = sig.copy()

    g = d.groupby('code', sort=False)
    d['prev_close'] = g['close'].shift(1)
    d['prev_low'] = g['low'].shift(1)
    d['vol20_prior'] = g['volume'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=10).mean())
    for k in range(1, 7):
        for col in ('open', 'close', 'high', 'low', 'volume'):
            d['%s%d' % (col, k)] = g[col].shift(-k)
        d['ci%d' % k] = g['ci'].shift(-k)

    extra = ['prev_close', 'prev_low', 'vol20_prior', 'ci3', 'ci4', 'ci5', 'ci6']
    for k in range(1, 7):
        for col in ('open', 'close', 'high', 'low', 'volume'):
            extra.append('%s%d' % (col, k))
    for col in extra:
        sig[col] = d.loc[sig.index, col].values

    valid5 = np.ones(len(sig), dtype=bool)
    for k in range(1, 6):
        valid5 &= (sig['ci%d' % k].values == sig['ci'].values + k)
        valid5 &= (sig['close%d' % k].values > 0)
        valid5 &= (sig['high%d' % k].values > 0)
        valid5 &= (sig['low%d' % k].values > 0)
    valid6 = valid5 & (sig['ci6'].values == sig['ci'].values + 6) & \
        (sig['open6'].values > 0)
    sig['valid5'] = valid5
    sig['valid6'] = valid6

    tol = v41.TOL
    sig['one_word'] = ((sig['open'] >= sig['close'] * tol) &
                       (sig['low'] >= sig['close'] * tol))
    sig['open_broken'] = ((sig['open'] >= sig['close'] * tol) &
                          (sig['low'] < sig['close'] * tol))
    sig['seal_type'] = np.where(
        sig['one_word'], 'one_word',
        np.where(sig['open_broken'], 'open_broken', 'intraday'))
    sig['gap_day'] = sig['open'] / sig['prev_close'] - 1.0
    sig['run'] = sig['close'] / sig['open'] - 1.0
    sig['amp'] = sig['amplitude'] / 100.0
    sig['low_depth'] = sig['low'] / sig['close'] - 1.0

    intraday_above = sig[(sig['seal_type'] == 'intraday') &
                         (sig['gap_day'] >= 0.0)]
    med_run = float(intraday_above['run'].median())
    sig['path_class'] = np.select(
        [sig['one_word'].values,
         sig['open_broken'].values,
         (sig['seal_type'].values == 'intraday') & (sig['gap_day'].values < 0.0),
         (sig['seal_type'].values == 'intraday') & (sig['gap_day'].values >= 0.0) &
         (sig['run'].values <= med_run)],
        ['one_word', 'open_broken', 'underwater_long', 'abovewater_short'],
        default='abovewater_long')
    sig['path_class'] = pd.Categorical(
        sig['path_class'], categories=CLASS_ORDER, ordered=True)
    sig['year'] = sig['date'].str[:4]
    sig['period'] = np.where(sig['date'] < '2024-01-01', '2022_2023', '2024_2026')
    sig['med_run_threshold'] = med_run

    x = sig[sig['valid5']].copy()
    hs = np.vstack([x['high%d' % k].values for k in range(1, 6)])
    ls = np.vstack([x['low%d' % k].values for k in range(1, 6)])
    x['mae5'] = ls.min(axis=0) / x['close'].values - 1.0
    x['mfe5'] = hs.max(axis=0) / x['close'].values - 1.0
    x['close5_ret'] = x['close5'] / x['close'] - 1.0
    x['min_low5'] = ls.min(axis=0)
    x['max_high5'] = hs.max(axis=0)
    x['exec5'] = np.where(
        x['fill'] & x['valid6'], x['open6'] / x['open1'] - 1.0, np.nan)
    x['exec5_net10'] = x['exec5'] - COST_BP
    x['exec5_net20'] = x['exec5'] - 2.0 * COST_BP

    x['break_sig_low'] = x['min_low5'] < x['low'] - 1e-9
    x['break_prev_low'] = x['min_low5'] < x['prev_low'] - 1e-9
    x['break_prev_close'] = x['min_low5'] < x['prev_close'] - 1e-9
    x['break_sig_recover'] = x['break_sig_low'] & (x['close5'] > x['close'])
    x['break_prevlow_recover'] = x['break_prev_low'] & (x['close5'] > x['close'])

    ret1 = x['close1'] / x['close'] - 1.0
    ret2 = x['close2'] / x['close1'] - 1.0
    vr1 = x['volume1'] / x['vol20_prior']
    vr2 = x['volume2'] / x['vol20_prior']
    x['ret1'] = ret1
    x['ret2'] = ret2
    x['vr1'] = vr1
    x['vr2'] = vr2
    x['vol_exit_2'] = ((ret1 < 0.0) & (ret2 < 0.0) & (vr1 > 1.5) & (vr2 > 1.5))
    x['post3_ret'] = x['close5'] / x['open3'] - 1.0
    x['post3_exec'] = np.where(x['valid6'], x['open6'] / x['open3'] - 1.0, np.nan)
    x['mae_post3'] = np.vstack([x['low%d' % k].values for k in range(3, 6)]).min(axis=0) \
        / x['open3'].values - 1.0

    # 供回归使用的 0/1 变量与对照哑变量
    for c in ('abovewater_short', 'abovewater_long', 'one_word', 'open_broken'):
        x['d_' + c] = (x['path_class'].astype(str) == c).astype(float)
    x['vol_exit_2_f'] = x['vol_exit_2'].astype(float)
    x['one_word_x_exit'] = x['vol_exit_2_f'] * x['d_one_word']
    return sig, x, cal, med_run


def _daily_mean(x, col):
    return x.groupby('ci')[col].mean().dropna()


def _event_stats(x, col):
    s = pd.Series(x[col].dropna())
    if len(s) == 0:
        return dict(n=0, event_mean=None, day_mean=None, t_day=None, boot_ci=None,
                    win=None, median=None)
    daily = x.groupby('ci')[col].mean().dropna()
    day_mean, t_day = _day_t(daily)
    return dict(
        n=int(len(s)), event_mean=_safe(s.mean()), median=_safe(s.median()),
        day_mean=day_mean, t_day=t_day, boot_ci=_boot_ci(daily),
        win=_safe((s > 0).mean()))


def _class_row(x):
    n = int(len(x))
    if n == 0:
        return None
    row = dict(
        n=n, n_days=int(x['ci'].nunique()),
        n_fill=int(x['fill'].sum()),
        fill_rate=_safe(x['fill'].mean()),
        gap_day=_safe(x['gap_day'].mean()),
        run=_safe(x['run'].mean()),
        amp=_safe(x['amp'].mean()),
        low_depth=_safe(x['low_depth'].mean()),
        turnover=_safe(x['turnover'].mean()),
        turn20=_safe(x['turn20'].mean()),
        turn_ratio=_safe(x['turn_ratio'].mean()),
        amt_ratio=_safe(x['amt_ratio'].mean()),
        streak=_safe(x['streak'].mean()),
        board20=_safe(x['board20'].mean()),
        mae5=_safe(x['mae5'].mean()),
        mae5_median=_safe(x['mae5'].median()),
        mae5_p25=_safe(x['mae5'].quantile(0.25)),
        mae5_p10=_safe(x['mae5'].quantile(0.10)),
        mae5_p75=_safe(x['mae5'].quantile(0.75)),
        mfe5=_safe(x['mfe5'].mean()),
        close5_ret=_safe(x['close5_ret'].mean()),
        post3_ret=_safe(x['post3_ret'].mean()),
        break_sig_low=_safe(x['break_sig_low'].mean()),
        break_prev_low=_safe(x['break_prev_low'].mean()),
        break_prev_close=_safe(x['break_prev_close'].mean()),
        break_sig_recover=_safe(x['break_sig_recover'].mean()),
        break_prevlow_recover=_safe(x['break_prevlow_recover'].mean()),
        vol_exit_2=_safe(x['vol_exit_2'].mean()))
    for col in ('mae5', 'close5_ret', 'break_prev_low', 'break_sig_low'):
        st = _event_stats(x, col)
        row[col + '_day_mean'] = st['day_mean']
        row[col + '_t_day'] = st['t_day']
    fill_x = x[x['fill']]
    if len(fill_x) > 0:
        row['fill_mae5'] = _safe(fill_x['mae5'].mean())
        row['fill_mae5_median'] = _safe(fill_x['mae5'].median())
        row['fill_close5_ret'] = _safe(fill_x['close5_ret'].mean())
        row['fill_break_sig_low'] = _safe(fill_x['break_sig_low'].mean())
        row['fill_break_prev_low'] = _safe(fill_x['break_prev_low'].mean())
        row['fill_break_prevlow_recover'] = _safe(
            fill_x['break_prevlow_recover'].mean())
        ex = _event_stats(fill_x, 'exec5')
        row['fill_exec5'] = ex['event_mean']
        row['fill_exec5_day_t'] = ex['t_day']
        row['fill_exec5_net10'] = _safe(fill_x['exec5_net10'].mean())
        row['fill_exec5_net20'] = _safe(fill_x['exec5_net20'].mean())
        row['fill_exec5_win'] = _safe((fill_x['exec5'].dropna() > 0).mean())
        row['fill_exec5_n'] = int(fill_x['exec5'].notna().sum())
    return row


def class_table(x, by=None):
    if by is None:
        return dict((str(k), _class_row(g)) for k, g in x.groupby('path_class', observed=True))
    out = {}
    for key, g in x.groupby(by, observed=True):
        out[str(key)] = dict(
            (str(c), _class_row(cg)) for c, cg in g.groupby('path_class', observed=True))
    return out


def _diff_series(x, col, a, b):
    xa = x[x['path_class'].astype(str) == a]
    xb = x[x['path_class'].astype(str) == b]
    da = xa.groupby('ci')[col].mean().dropna()
    db = xb.groupby('ci')[col].mean().dropna()
    s = (da - db).dropna()
    return s, xa, xb


def contrast(x, a, b, col):
    s, xa, xb = _diff_series(x, col, a, b)
    day_mean, t_day = _day_t(s)
    return dict(
        a=a, b=b, outcome=col,
        n_a=int(len(xa)), n_b=int(len(xb)),
        event_a=_safe(xa[col].mean()) if len(xa) else None,
        event_b=_safe(xb[col].mean()) if len(xb) else None,
        event_diff=_safe(xa[col].mean() - xb[col].mean()) if len(xa) and len(xb) else None,
        day_mean=day_mean, t_day=t_day, n_days=int(len(s)),
        nw_t=_nw_t(s, lag=5), boot_ci=_boot_ci(s))


def fm_regress(x, y, xcols, min_n=10):
    rows = []
    cols = [y] + list(xcols)
    for ci, g in x.groupby('ci'):
        g = g.dropna(subset=cols)
        if len(g) < min_n:
            continue
        X = np.ones((len(g), 1), dtype=float)
        used = ['const']
        r0 = 1
        for c in xcols:
            v = g[c].values.astype(float)
            if float(np.std(v)) < 1e-12:
                continue
            Xn = np.column_stack([X, v])
            if np.linalg.matrix_rank(Xn) > r0:
                X = Xn
                used.append(c)
                r0 = X.shape[1]
        if X.shape[1] <= 1:
            continue
        yv = g[y].values.astype(float)
        beta, _, _, _ = np.linalg.lstsq(X, yv, rcond=None)
        row = {'ci': ci}
        for c, b in zip(used, beta):
            row[c] = b
        rows.append(row)
    if not rows:
        return dict(n_days=0, coef={})
    res = pd.DataFrame(rows).set_index('ci').sort_index()
    out = {}
    for c in ['const'] + list(xcols):
        if c not in res.columns:
            continue
        s = res[c].dropna()
        if len(s) == 0:
            continue
        out[c] = dict(
            coef=_safe(s.mean()),
            se_day=_safe(s.std(ddof=1) / math.sqrt(len(s))) if len(s) > 1 else None,
            t_nw=_nw_t(s, lag=5), n_days=int(len(s)),
            positive_share=_safe((s > 0).mean()))
    return dict(n_days=int(len(res)), coef=out)


def fe_regress(x, y, xcols, min_obs_day=1):
    cols = [y] + list(xcols)
    g = x.dropna(subset=cols).copy()
    if len(g) == 0:
        return dict(n_obs=0, n_days=0, coef={})
    cnt = g.groupby('ci')['ci'].transform('size')
    g = g[cnt >= min_obs_day].copy()
    if len(g) == 0:
        return dict(n_obs=0, n_days=0, coef={})
    yv = g[y].values.astype(float)
    yv = yv - pd.Series(yv).groupby(g['ci'].values).transform('mean').values
    kept = []
    mats = []
    for c in xcols:
        v = g[c].values.astype(float)
        v = v - pd.Series(v).groupby(g['ci'].values).transform('mean').values
        if float(np.std(v)) > 1e-12:
            kept.append(c)
            mats.append(v)
    if not mats:
        return dict(n_obs=int(len(g)), n_days=int(g['ci'].nunique()), coef={})
    X = np.column_stack(mats)
    xtx = np.dot(X.T, X)
    if np.linalg.matrix_rank(xtx) < len(kept):
        return dict(n_obs=int(len(g)), n_days=int(g['ci'].nunique()), coef={})
    inv = np.linalg.pinv(xtx)
    beta = np.dot(inv, np.dot(X.T, yv))
    e = yv - np.dot(X, beta)
    meat = np.zeros((len(kept), len(kept)), dtype=float)
    for ci, idx in g.groupby('ci').indices.items():
        Xg = X[idx]
        eg = e[idx]
        s = np.dot(Xg.T, eg)
        meat += np.outer(s, s)
    n = float(len(g))
    k = float(len(kept))
    G = float(g['ci'].nunique())
    scale = (G / (G - 1.0)) * ((n - 1.0) / (n - k)) if G > 1 and n > k else 1.0
    V = scale * np.dot(inv, np.dot(meat, inv))
    se = np.sqrt(np.maximum(np.diag(V), 0.0))
    out = {}
    for j, c in enumerate(kept):
        out[c] = dict(coef=_safe(beta[j]), se_cluster=_safe(se[j]),
                      t_cluster=_safe(beta[j] / se[j]) if se[j] > 0 else None)
    return dict(n_obs=int(len(g)), n_days=int(G), coef=out)


def selection_decomp(x, col):
    out = {}
    for cls in CLASS_ORDER:
        g = x[x['path_class'].astype(str) == cls]
        if len(g) == 0:
            continue
        p = float(g['fill'].mean())
        ma = float(g[col].mean())
        mf = float(g.loc[g['fill'], col].mean()) if g['fill'].any() else None
        mn = float(g.loc[~g['fill'], col].mean()) if (~g['fill']).any() else None
        err = None
        if mf is not None and mn is not None:
            err = ma - (p * mf + (1.0 - p) * mn)
        out[cls] = dict(n=int(len(g)), fill_rate=_safe(p),
                        n_fill=int(g['fill'].sum()),
                        n_nofill=int((~g['fill']).sum()),
                        mean_all=_safe(ma), mean_fill=_safe(mf),
                        mean_nofill=_safe(mn),
                        identity_error=_safe(err))
    return out


def vol_exit_table(x):
    out = {}
    for cls in CLASS_ORDER:
        g = x[(x['path_class'].astype(str) == cls) & x['fill']]
        row = {}
        for flag in (False, True):
            z = g[g['vol_exit_2'] == flag]
            if len(z) == 0:
                row['exit' if flag else 'calm'] = dict(n=0)
                continue
            row['exit' if flag else 'calm'] = dict(
                n=int(len(z)),
                mae5=_safe(z['mae5'].mean()),
                mae5_median=_safe(z['mae5'].median()),
                close5_ret=_safe(z['close5_ret'].mean()),
                post3_ret=_safe(z['post3_ret'].mean()),
                post3_exec=_safe(z['post3_exec'].mean()),
                mae_post3=_safe(z['mae_post3'].mean()),
                win_post3=_safe((z['post3_ret'] > 0).mean()),
                exec5=_safe(z['exec5'].mean()),
                exec5_net10=_safe(z['exec5_net10'].mean()))
        if row.get('exit', {}).get('n', 0) >= 10 and row.get('calm', {}).get('n', 0) >= 10:
            da = g[g['vol_exit_2']].groupby('ci')['post3_ret'].mean().dropna()
            db = g[~g['vol_exit_2']].groupby('ci')['post3_ret'].mean().dropna()
            s = (da - db).dropna()
            row['diff_post3'] = dict(
                event_diff=_safe(g.loc[g['vol_exit_2'], 'post3_ret'].mean() -
                                 g.loc[~g['vol_exit_2'], 'post3_ret'].mean()),
                day_mean=_safe(s.mean()), t_day=_day_t(s)[1], nw_t=_nw_t(s),
                boot_ci=_boot_ci(s), n_days=int(len(s)))
        out[cls] = row
    return out


def vol_exit_rule(x):
    g = x[x['fill'] & x['valid6']].copy()
    g['hold_net10'] = g['exec5_net10']
    g['exit_t3_net10'] = g['open3'] / g['open1'] - 1.0 - COST_BP
    g['rule_net10'] = np.where(g['vol_exit_2'], g['exit_t3_net10'], g['hold_net10'])

    def _stats(z):
        return dict(
            n=int(len(z)), n_exit=int(z['vol_exit_2'].sum()),
            mean_hold=_safe(z['hold_net10'].mean()),
            mean_rule=_safe(z['rule_net10'].mean()),
            delta=_safe(z['rule_net10'].mean() - z['hold_net10'].mean()),
            p05_hold=_safe(z['hold_net10'].quantile(0.05)),
            p05_rule=_safe(z['rule_net10'].quantile(0.05)),
            worst_hold=_safe(z['hold_net10'].min()),
            worst_rule=_safe(z['rule_net10'].min()),
            win_hold=_safe((z['hold_net10'] > 0).mean()),
            win_rule=_safe((z['rule_net10'] > 0).mean()))
    out = dict(all=_stats(g))
    for cls in CLASS_ORDER:
        z = g[g['path_class'].astype(str) == cls]
        if len(z) > 0:
            out[cls] = _stats(z)
    return out


def vol_exit_sensitivity(x):
    out = {}
    g = x[x['fill']].copy()
    one = g[g['path_class'].astype(str) == 'one_word']
    for thr in (1.2, 1.5, 2.0):
        ev = (g['ret1'] < 0.0) & (g['ret2'] < 0.0) & \
            (g['vr1'] > thr) & (g['vr2'] > thr)
        ev1 = (one['ret1'] < 0.0) & (one['ret2'] < 0.0) & \
            (one['vr1'] > thr) & (one['vr2'] > thr)
        out[str(thr)] = dict(
            event_rate_all=_safe(ev.mean()),
            event_rate_one_word=_safe(ev1.mean()),
            close5_event_all=_safe(g.loc[ev, 'close5_ret'].mean()),
            close5_calm_all=_safe(g.loc[~ev, 'close5_ret'].mean()),
            close5_event_one_word=_safe(one.loc[ev1, 'close5_ret'].mean()),
            close5_calm_one_word=_safe(one.loc[~ev1, 'close5_ret'].mean()),
            post3_event_all=_safe(g.loc[ev, 'post3_ret'].mean()),
            post3_calm_all=_safe(g.loc[~ev, 'post3_ret'].mean()),
            post3_event_one_word=_safe(one.loc[ev1, 'post3_ret'].mean()),
            post3_calm_one_word=_safe(one.loc[~ev1, 'post3_ret'].mean()))
    return out


def one_word_support(x):
    g = x[(x['path_class'].astype(str) == 'one_word') & x['fill'] &
          x['exec5'].notna()].copy()
    g['prev_low_dist'] = g['prev_low'] / g['close'] - 1.0
    g['low_sig_dist'] = g['low'] / g['close'] - 1.0
    g['break_prev_low_5'] = g['break_prev_low']
    out = dict(
        n=int(len(g)),
        n_days=int(g['ci'].nunique()),
        prev_low_dist_median=_safe(g['prev_low_dist'].median()),
        prev_low_dist_p10=_safe(g['prev_low_dist'].quantile(0.10)),
        prev_low_dist_p90=_safe(g['prev_low_dist'].quantile(0.90)),
        break_prev_low_rate=_safe(g['break_prev_low'].mean()),
        break_prevlow_recover_rate=_safe(g['break_prevlow_recover'].mean()),
        break_sig_low_rate=_safe(g['break_sig_low'].mean()))
    cond = {}
    for flag in (False, True):
        z = g[g['break_prev_low'] == flag]
        if len(z) == 0:
            cond['break' if flag else 'no_break'] = dict(n=0)
        else:
            cond['break' if flag else 'no_break'] = dict(
                n=int(len(z)),
                close5_ret=_safe(z['close5_ret'].mean()),
                mae5=_safe(z['mae5'].mean()),
                mfe5=_safe(z['mfe5'].mean()),
                win=_safe((z['close5_ret'] > 0).mean()))
    out['by_prev_low_break'] = cond

    # 日线近似止损：T+1 开盘买入，t+1..t+5 最低价触及停止价即按 min(开盘价, 停止价) 退出；
    # 未触发则 t+6 开盘卖出。固定成本 10bp。
    def stop_eval(rule, param=None):
        entry = g['open1'].values
        exit_px = g['open6'].values.astype(float)
        exit_k = np.full(len(g), 5, dtype=int)
        stopped = np.zeros(len(g), dtype=bool)
        for k in range(1, 6):
            if rule == 'prev_low':
                stop_px = g['prev_low'].values
            elif rule == 'pct':
                stop_px = g['close'].values * (1.0 - param)
            else:
                stop_px = np.full(len(g), -1.0)
            hit = (g['low%d' % k].values < stop_px) & (~stopped)
            if hit.any():
                fill_px = np.minimum(g['open%d' % k].values[hit], stop_px[hit])
                exit_px[hit] = fill_px
                exit_k[hit] = k
                stopped[hit] = True
        gross = exit_px / entry - 1.0
        net = gross - COST_BP
        return dict(
            hit_rate=_safe(stopped.mean()),
            mean_gross=_safe(gross.mean()), mean_net=_safe(net.mean()),
            median_net=_safe(np.median(net)), p05_net=_safe(np.percentile(net, 5)),
            worst_net=_safe(net.min()), win=_safe((net > 0).mean()),
            avg_exit_day=_safe(exit_k.mean()))
    out['stop_rules'] = dict(
        no_stop=stop_eval('none'),
        prev_low=stop_eval('prev_low'),
        fixed_5pct=stop_eval('pct', 0.05),
        fixed_8pct=stop_eval('pct', 0.08))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    sig, x, cal, med_run = load_signals(args.data)
    first = x[x['streak'] == 1].copy()
    first_fill = first[first['fill']].copy()
    first_all = first.copy()

    out = {}
    out['version'] = 'v45.0'
    out['generated_for'] = 'theory v3.7 path to limit-up and retracement tolerance'
    out['evidence_grade'] = 'B'
    out['data_note'] = (
        'A-share daily panel, 2022-01-01 to 2026-12-16; signals follow v39: '
        'limit-up close with pct near board limit, at least 60 prior rows, '
        't+1 and t+2 present; fill uses open1/close-1 < limit-0.006. '
        'Forward path uses t+1..t+5 OHLC and t+6 open. No minute bars, seal amount, '
        'open count or seat-level data are available; class definitions are daily proxies.')
    out['sample'] = dict(
        start=v39.START, end=v39.END, n_days=int(len(cal)),
        n_signals=int(len(sig)), n_valid5=int(len(x)),
        n_first=int(len(first)), n_first_fill=int(len(first_fill)),
        fill_rate_valid5=_safe(x['fill'].mean()),
        fill_rate_first=_safe(first['fill'].mean()),
        med_run_threshold=_safe(med_run),
        n_days_valid5=int(x['ci'].nunique()))
    out['definitions'] = dict(
        one_word='open >= close*0.999 and low >= close*0.999',
        open_broken='open >= close*0.999 and low < close*0.999',
        underwater_long='intraday seal and open < previous close',
        abovewater_short='intraday seal, open >= previous close, close/open-1 <= median run of above-water intraday seals',
        abovewater_long='intraday seal, open >= previous close, close/open-1 > median run',
        mae5='min(low t+1..t+5) / close_t - 1',
        mfe5='max(high t+1..t+5) / close_t - 1',
        close5_ret='close t+5 / close_t - 1',
        exec5='open t+6 / open t+1 - 1, filled signals only, before costs',
        break_prev_low='min(low t+1..t+5) < low t-1',
        break_sig_low='min(low t+1..t+5) < low t',
        vol_exit_2='close t+1 < close t and close t+2 < close t+1, and volume t+1 and t+2 both > 1.5 * mean volume t-20..t-1',
        post3_ret='close t+5 / open t+3 - 1; event observed at t+2 close, earliest exit t+3 open',
        prev_low_composite='for one-word boards, prior candle low is the lower edge when the day before has no limit-up')

    out['selection_decomp'] = dict(
        first_all=dict(mae5=selection_decomp(first_all, 'mae5'),
                       close5_ret=selection_decomp(first_all, 'close5_ret')),
        all_valid5=dict(mae5=selection_decomp(x, 'mae5'),
                        close5_ret=selection_decomp(x, 'close5_ret')))

    out['class_table'] = dict(
        first_all=class_table(first_all),
        first_fill=class_table(first_fill),
        all_valid5=class_table(x),
        all_fill=class_table(x[x['fill']]))

    contrasts = {}
    for sample_name, sample in (('first_all', first_all), ('first_fill', first_fill)):
        cs = {}
        for a in ('abovewater_short', 'one_word', 'open_broken', 'abovewater_long'):
            for col in ('mae5', 'close5_ret', 'break_prev_low', 'break_sig_low'):
                key = '%s__vs__underwater_long__%s' % (a, col)
                cs[key] = contrast(sample, a, 'underwater_long', col)
        contrasts[sample_name] = cs
    out['contrasts'] = contrasts

    xcols_pre = ['d_abovewater_short', 'd_abovewater_long', 'd_one_word',
                 'd_open_broken'] + CONTROLS_PRE
    xcols_seal = xcols_pre + CONTROLS_SEAL
    reg = {}
    for sample_name, sample in (('first_all', first_all),
                                ('first_fill', first_fill)):
        rs = {}
        for y in ('mae5', 'close5_ret', 'break_prev_low'):
            rs[y + '__pre'] = fm_regress(sample, y, xcols_pre, min_n=10)
            rs[y + '__seal'] = fm_regress(sample, y, xcols_seal, min_n=10)
        reg[sample_name] = rs
    out['fm_regression'] = reg

    out['vol_exit'] = vol_exit_table(first_fill)
    out['vol_exit_all_valid'] = vol_exit_table(x)
    # 事件在 t+2 收盘已知，检验 t+3..t+5 的后续收益；加日期固定效应、按日聚类。
    fe_xcols = ['vol_exit_2_f', 'd_one_word', 'one_word_x_exit',
                'd_abovewater_short', 'd_abovewater_long', 'd_open_broken'] + CONTROLS_PRE
    out['vol_exit_fe'] = fe_regress(first_fill, 'post3_ret', fe_xcols)
    out['vol_exit_fe_all'] = fe_regress(x[x['fill']], 'post3_ret', fe_xcols)

    out['vol_exit_rule'] = vol_exit_rule(first_fill)
    out['vol_exit_rule_all'] = vol_exit_rule(x)
    out['vol_exit_sensitivity'] = vol_exit_sensitivity(first_fill)
    out['one_word_support'] = one_word_support(first_fill)

    # 时间稳定性：首板可买样本按两段拆分
    stability = {}
    for period in ('2022_2023', '2024_2026'):
        sub = first_fill[first_fill['period'] == period]
        stability[period] = dict(
            n=int(len(sub)), n_days=int(sub['ci'].nunique()),
            classes=class_table(sub))
    out['stability_period'] = stability
    by_year = {}
    for yr, g in first_fill.groupby('year'):
        by_year[str(yr)] = dict(
            n=int(len(g)), n_days=int(g['ci'].nunique()),
            classes=dict((str(c), dict(
                n=int(len(cg)),
                mae5=_safe(cg['mae5'].mean()),
                close5_ret=_safe(cg['close5_ret'].mean()),
                exec5=_safe(cg['exec5'].mean()))) for c, cg in
                g.groupby('path_class', observed=True)))
    out['stability_year'] = by_year

    # 交易成本敏感性：首板可买样本各路径的 exec5
    cost_rows = {}
    for cls in CLASS_ORDER:
        g = first_fill[first_fill['path_class'].astype(str) == cls]
        if len(g) == 0:
            continue
        ex = _event_stats(g, 'exec5')
        cost_rows[cls] = dict(
            n=int(g['exec5'].notna().sum()),
            gross=ex['event_mean'], net10=_safe(g['exec5_net10'].mean()),
            net20=_safe(g['exec5_net20'].mean()),
            day_t=ex['t_day'], boot_ci=ex['boot_ci'])
    out['cost_sensitivity'] = cost_rows

    out['limitations'] = [
        'Daily OHLC only: no auction order book, first seal time, open count, seal amount, or intraday VWAP.',
        'One-word boards have a 42-52% fill rate; all-signal and fillable-sample results answer different questions.',
        'Path classes use a full-sample median of above-water intraday run as threshold; this is a descriptive split, not an ex-ante tuned parameter.',
        'Overlapping 5-day windows; FM t uses Newey-West lag 5 and daily block bootstrap uses 10-day blocks.',
        'Volume-exit event and stop rules are conditional on entry already occurring; they do not solve queue priority or limit-down liquidity.',
        'Evidence grade B: reproducible on the local panel, not a live executable strategy claim.']
    out['generated_seed'] = SEED

    out = jsonable(out)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print('written', args.out)
    print('signals', len(sig), 'valid5', len(x), 'first', len(first),
          'first_fill', len(first_fill), 'med_run', med_run)
    for cls in CLASS_ORDER:
        row = out['class_table']['first_fill'].get(cls)
        if row:
            print(cls, 'n', row['n'], 'mae5', round(row['mae5'], 4),
                  'ret5', round(row['close5_ret'], 4),
                  'exec5_net10', round(row['fill_exec5_net10'], 4))


if __name__ == '__main__':
    main()