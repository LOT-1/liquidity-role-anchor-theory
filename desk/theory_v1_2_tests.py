# coding=utf-8
"""理论 v1.2 实证：限价执行前沿、成交选择分解、次模性复核与退出容量。

样本：
  - 99 日干净 top5（2026-07-15 ~ 2026-12-08，476 笔），成本 10bp，10:30 退出；
  - 分钟路径低点用于模拟“盘前限价、低于开盘价则等待成交”的执行协议；
  - 5 日 tick 面板中可由前一日收盘推出前收的 4 个交易日，作为执行前沿的探索性复核；
  - 实盘样本沿用 research/v24 的脱敏成交名义规模（6 笔），不读取账户或订单敏感字段。

输出：research/v26/execution_frontier.json。只读数据，不修改生产文件。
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
BASE = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bt_clean as bc  # noqa: E402
import anchor_theory_tests as at  # noqa: E402

if os.environ.get('CB_MIN_PATH'):
    bc.P = os.environ['CB_MIN_PATH']
TICK = os.environ.get('CB_TICK_PATH', r'<DATA_ROOT>\tick\cb_tick_5d.parquet')
OUT_DIR = os.path.join(BASE, 'research', 'v26')
OUT = os.path.join(OUT_DIR, 'execution_frontier.json')
LIVE_SAMPLE = os.path.join(BASE, 'research', 'v24', 'live_auction_fills_sanitized.jsonl')
COST = 0.0010
SEED = 20261220
H_GRID = [-1.0, -0.8, -0.6, -0.5, -0.4, -0.3, -0.25, -0.2, -0.15, -0.1, -0.05, 0.0]


def _r(x, nd=4):
    if x is None:
        return None
    if isinstance(x, (float, np.floating)):
        if not np.isfinite(float(x)):
            return None
        return round(float(x), nd)
    return x


def cluster_ols(x, y, groups):
    """二元 OLS，按交易日聚类标准误；与 v25 同口径。"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    groups = np.asarray(groups)
    n = len(x)
    X = np.column_stack([np.ones(n), x])
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    res = y - X @ beta
    ols_se = np.sqrt((res @ res) / (n - 2) / ((x - x.mean()) @ (x - x.mean())))
    meat = np.zeros((2, 2))
    for _, idx in pd.Series(np.arange(n)).groupby(groups):
        idx = idx.values
        s = X[idx].T @ res[idx]
        meat += np.outer(s, s)
    G = int(pd.Series(groups).nunique())
    k = 2
    bread = np.linalg.inv(X.T @ X)
    V = bread @ meat @ bread * (G / (G - 1.0)) * ((n - 1.0) / (n - k))
    return {
        'intercept_pct': _r(beta[0]),
        'slope': _r(beta[1]),
        'ols_se_slope': _r(ols_se),
        'ols_t_slope': _r(beta[1] / ols_se, 2),
        'cluster_se_slope': _r(math.sqrt(max(V[1, 1], 0.0))),
        'cluster_t_slope': _r(beta[1] / math.sqrt(max(V[1, 1], 1e-18)), 2),
        'r2': _r(1.0 - (res @ res) / ((y - y.mean()) @ (y - y.mean()))),
        'n': int(n), 'clusters': G,
        'pearson': _r(np.corrcoef(x, y)[0, 1]),
        'spearman': _r(pd.Series(x).corr(pd.Series(y), method='spearman')),
    }


def build_trades(t, picks):
    rows = []
    for day, names in picks:
        if not names:
            continue
        c = t[(t['date'] == day) & (t['sym'].isin(names))]
        for r in c.itertuples(index=False):
            rows.append((str(day), str(r.sym), float(r.prev), float(r.op), float(r.c1030)))
    s = pd.DataFrame(rows, columns=['day', 'sym', 'prev', 'op', 'c1030'])
    s['g'] = (s['prev'] / s['op'] - 1.0) * 100.0
    s['ro'] = (s['c1030'] / s['op'] - 1.0) * 100.0
    return s


def attach_minute_path(s):
    raw = pd.read_parquet(bc.P, columns=['sym', 'date', 'hhmm', 'l', 'amt'])
    raw['date'] = pd.to_datetime(raw['date']).dt.date
    raw = raw[(raw['hhmm'] >= 931) & (raw['hhmm'] <= 1030)].copy()
    keys = set(zip(s['sym'].astype(str), s['day'].astype(str)))
    keep = [(str(sym), str(day)) in keys for sym, day in zip(raw['sym'], raw['date'].astype(str))]
    raw = raw[keep].copy()
    raw['day'] = raw['date'].astype(str)
    low = raw.groupby(['sym', 'day'])['l'].min().rename('path_low').reset_index()
    a1030 = raw[raw['hhmm'] == 1030][['sym', 'day', 'amt']].rename(columns={'amt': 'amt_1030'})
    a5 = raw[(raw['hhmm'] >= 1026) & (raw['hhmm'] <= 1030)].groupby(['sym', 'day'])['amt'].sum()
    a5 = a5.rename('amt_1026_1030').reset_index()
    a30 = raw[(raw['hhmm'] >= 1001) & (raw['hhmm'] <= 1030)].groupby(['sym', 'day'])['amt'].sum()
    a30 = a30.rename('amt_1001_1030').reset_index()
    out = s.merge(low, on=['sym', 'day'], how='left')
    out = out.merge(a1030, on=['sym', 'day'], how='left')
    out = out.merge(a5, on=['sym', 'day'], how='left')
    out = out.merge(a30, on=['sym', 'day'], how='left')
    return out


def _daily_stats(v):
    v = np.asarray(v, float)
    cum = np.cumprod(1.0 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1.0).min() * 100.0
    return {
        'mean_pct': _r(v.mean()),
        't': _r(v.mean() / (v.std(ddof=1) / math.sqrt(len(v))), 2) if len(v) > 1 else None,
        'win_rate_pct': _r((v > 0).mean() * 100.0, 1),
        'max_dd_pct': _r(dd, 2),
        'cum_pct': _r((cum[-1] - 1.0) * 100.0, 2),
        'days': int(len(v)),
    }


def frontier_by_h(s, picks):
    results = {}
    daily_map = {}
    for h in H_GRID:
        lim = s['op'].values * (1.0 + h / 100.0)
        if h >= 0:
            fill = np.ones(len(s), dtype=bool)
            entry = s['op'].values
        else:
            fill = s['path_low'].values <= lim + 1e-9
            entry = np.where(fill, lim, np.nan)
        w = (s['c1030'].values / entry - 1.0 - COST) * 100.0
        w = np.where(fill & np.isfinite(w), w, 0.0)
        # 逐笔口径：潜在 W* 用限价 L，成交与否只决定是否实现。
        pot = (s['c1030'].values / lim - 1.0 - COST) * 100.0
        p = float(fill.mean())
        cond = float(pot[fill].mean()) if fill.any() else None
        unc = float(pot.mean())
        cov = float(np.mean((fill.astype(float) - p) * (pot - unc)))
        sel = cov / p if p > 0 else None
        daily = []
        for day, names in picks:
            if not names:
                daily.append(0.0)
                continue
            idx = (s['day'].values == str(day))
            n_day = int(idx.sum())
            if n_day == 0:
                daily.append(0.0)
                continue
            ww = min(0.90 / n_day, 0.45)
            daily.append(float(np.sum(w[idx]) * ww))
        daily = np.asarray(daily, float)
        daily_map[h] = daily
        st = _daily_stats(daily)
        results['%.2f' % h] = {
            'h_pct_of_open': h,
            'fill_rate_pct': _r(p * 100.0, 1),
            'trade_conditional_net_pct': _r(cond, 3),
            'trade_unconditional_hypothetical_net_pct': _r(unc, 3),
            'selection_term_pct': _r(sel, 3),
            'identity_error_pct': _r((unc + (sel if sel is not None else 0.0)) - (cond if cond is not None else 0.0), 6),
            'portfolio_daily': st,
        }
    return results, daily_map


def bootstrap_mean_diff(a, b, n_boot=5000, seed=SEED):
    rng = np.random.RandomState(seed)
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    n = len(a)
    diffs = np.empty(n_boot)
    for i in range(n_boot):
        idx = rng.randint(0, n, n)
        diffs[i] = a[idx].mean() - b[idx].mean()
    return {
        'mean_diff_pct': _r((a.mean() - b.mean()), 4),
        'ci95_low_pct': _r(np.percentile(diffs, 2.5), 4),
        'ci95_high_pct': _r(np.percentile(diffs, 97.5), 4),
        'share_positive': _r((diffs > 0).mean(), 3),
        'n_boot': int(n_boot),
    }


def bootstrap_selection(s, h, n_boot=1000, seed=SEED):
    """按交易日重抽，给成交选择项一个探索性区间。"""
    rng = np.random.RandomState(seed + int(abs(h) * 1000))
    lim = s['op'].values * (1.0 + h / 100.0)
    fill = s['path_low'].values <= lim + 1e-9 if h < 0 else np.ones(len(s), bool)
    pot = (s['c1030'].values / lim - 1.0 - COST) * 100.0
    days = sorted(s['day'].unique())
    idx_by_day = [np.where(s['day'].values == d)[0] for d in days]
    vals = []
    for _ in range(n_boot):
        pick = rng.randint(0, len(days), len(days))
        ii = np.concatenate([idx_by_day[j] for j in pick])
        f = fill[ii]
        p = float(f.mean())
        if p <= 0:
            continue
        w = pot[ii]
        cov = float(np.mean((f.astype(float) - p) * (w - w.mean())))
        vals.append(cov / p)
    if not vals:
        return None
    return {'mean_pct': _r(np.mean(vals), 3), 'ci95_low_pct': _r(np.percentile(vals, 2.5), 3),
            'ci95_high_pct': _r(np.percentile(vals, 97.5), 3), 'n_boot': int(n_boot)}


def h10_submodularity(s, fl=0.0, fh=0.5, n_boot=2000, seed=SEED):
    s = s.copy()
    s['gq'] = pd.qcut(s['g'], 4, labels=False)
    def ret(f):
        return (s['c1030'].values / (s['op'].values + f * (s['prev'].values - s['op'].values)) - 1.0 - COST) * 100.0
    s['Rl'] = ret(fl)
    s['Rh'] = ret(fh)
    m = s.groupby('gq')[['Rl', 'Rh']].mean()
    d = ((m.loc[3, 'Rh'] - m.loc[3, 'Rl']) - (m.loc[0, 'Rh'] - m.loc[0, 'Rl']))
    rng = np.random.RandomState(seed)
    days = sorted(s['day'].unique())
    idx_by_day = {d: s.index[s['day'] == d].values for d in days}
    vals = []
    for _ in range(n_boot):
        pick = rng.randint(0, len(days), len(days))
        idx = np.concatenate([idx_by_day[days[j]] for j in pick])
        z = s.loc[idx]
        mm = z.groupby('gq')[['Rl', 'Rh']].mean()
        vals.append((mm.loc[3, 'Rh'] - mm.loc[3, 'Rl']) - (mm.loc[0, 'Rh'] - mm.loc[0, 'Rl']))
    return {
        'f_low': fl, 'f_high': fh,
        'net_mean_pct_at_f_low_by_g_quartile': [_r(m.loc[i, 'Rl'], 3) for i in range(4)],
        'net_mean_pct_at_f_high_by_g_quartile': [_r(m.loc[i, 'Rh'], 3) for i in range(4)],
        'cross_difference_pct': _r(d, 4),
        'bootstrap_ci95_low_pct': _r(np.percentile(vals, 2.5), 4),
        'bootstrap_ci95_high_pct': _r(np.percentile(vals, 97.5), 4),
        'note': 'cross_difference=[R(fh,Q4)-R(fl,Q4)]-[R(fh,Q1)-R(fl,Q1)]；<0 与次模性一致。该符号主要来自收益分母的代数结构，不能单独当作行为证据。',
    }


def capacity_summary(s):
    live = []
    if os.path.isfile(LIVE_SAMPLE):
        with io.open(LIVE_SAMPLE, encoding='utf-8') as fh:
            for ln in fh:
                if not ln.strip():
                    continue
                try:
                    z = json.loads(ln)
                    live.append(float(z['fill_px']) * float(z['fill_vol']))
                except Exception:
                    continue
    live_med = float(np.median(live)) if live else None
    out = {'n_live_fills': len(live), 'live_notional_median_yuan': _r(live_med, 0), 'windows': {}}
    for col, label in [('amt_1030', '10:30_single_minute'), ('amt_1026_1030', '10:26_10:30_5min'),
                       ('amt_1001_1030', '10:01_10:30_30min')]:
        x = s[col].dropna().values.astype(float)
        qs = np.percentile(x, [10, 25, 50, 75, 90])
        rec = {
            'n': int(len(x)),
            'turnover_yuan_p10': _r(qs[0], 0), 'turnover_yuan_p25': _r(qs[1], 0),
            'turnover_yuan_p50': _r(qs[2], 0), 'turnover_yuan_p75': _r(qs[3], 0),
            'turnover_yuan_p90': _r(qs[4], 0),
            'ten_pct_participation_cap_p50_yuan': _r(qs[2] * 0.10, 0),
            'ten_pct_participation_cap_p25_yuan': _r(qs[1] * 0.10, 0),
        }
        if live_med is not None:
            rec['live_median_over_ten_pct_cap_p50'] = _r(live_med / (qs[2] * 0.10), 2) if qs[2] > 0 else None
            rec['share_trades_with_ten_pct_cap_below_live_median_pct'] = _r((x * 0.10 < live_med).mean() * 100.0, 1)
        out['windows'][label] = rec
    out['note'] = '分钟成交额是公开成交口径，10%参与率只是容量代理；单分钟容量约束可通过拆分到 5 分钟或 30 分钟窗口缓解。'
    return out


def tick_frontier_4d():
    """扩展 tick 探索：取 12-07 至 12-10 四日；12-07 前收取 12-04 tick 收盘。"""
    d = pd.read_parquet(TICK)
    d['date'] = d['ts'].dt.date.astype(str)
    d['sec'] = (d['ts'].dt.hour * 3600 + d['ts'].dt.minute * 60 +
                d['ts'].dt.second + d['ts'].dt.microsecond / 1e6)
    d = d.sort_values(['sym', 'date', 'sec']).reset_index(drop=True)
    m = d[d['px'] > 0].copy()
    m['tod'] = m['ts'].dt.strftime('%H:%M:%S')
    m = m[m['tod'] <= '15:00:00']
    closes = m.groupby(['sym', 'date'], sort=True).tail(1)[['sym', 'date', 'px']].sort_values(['sym', 'date'])
    closes['prev_tick'] = closes.groupby('sym')['px'].shift(1)
    prev_map = {(r.sym, r.date): float(r.prev_tick) for r in closes.itertuples() if pd.notna(r.prev_tick)}
    T0 = 9 * 3600
    recs = []
    paths = {}
    for (sym, day), g in d.groupby(['sym', 'date'], sort=False):
        if day not in ('2026-12-07', '2026-12-08', '2026-12-09', '2026-12-10'):
            continue
        prev = prev_map.get((sym, day))
        if prev is None:
            continue
        a = g[(g['sec'] >= T0 + 25 * 60) & (g['px'] > 0)]
        if not len(a):
            continue
        op = float(a.iloc[0]['px'])
        c = g[(g['sec'] >= T0 + 30 * 60) & (g['sec'] <= T0 + 10 * 3600 + 30 * 60) &
              (g['ap0'] > 0) & (g['av0'] > 0)]
        if not len(c):
            continue
        z = g[(g['sec'] >= T0 + 25 * 60) & (g['sec'] <= T0 + 10 * 3600 + 30 * 60) & (g['px'] > 0)]
        if not len(z):
            continue
        gap = (op / prev - 1.0) * 100.0
        if not (-6.0 <= gap <= -0.2):
            continue
        recs.append({'sym': sym, 'day': day, 'prev': prev, 'op': op,
                     'g': (prev / op - 1.0) * 100.0, 'c1030': float(z.iloc[-1]['px'])})
        paths[(sym, day)] = c[['sec', 'ap0', 'av0']].values.astype(float)
    r = pd.DataFrame(recs)
    if not len(r):
        return {'available': False, 'reason': 'no candidates in tick overlap'}
    rules = [
        ('prev_close', lambda x: x['prev']),
        ('f_0.70', lambda x: x['op'] + 0.70 * (x['prev'] - x['op'])),
        ('f_0.50', lambda x: x['op'] + 0.50 * (x['prev'] - x['op'])),
        ('open_plus_0.5pct', lambda x: x['op'] * 1.005),
        ('open_plus_0.3pct', lambda x: x['op'] * 1.003),
        ('open_plus_0.2pct', lambda x: x['op'] * 1.002),
        ('open_plus_0.1pct', lambda x: x['op'] * 1.001),
        ('open', lambda x: x['op']),
        ('open_minus_0.1pct', lambda x: x['op'] * 0.999),
        ('open_minus_0.2pct', lambda x: x['op'] * 0.998),
        ('open_minus_0.3pct', lambda x: x['op'] * 0.997),
        ('open_minus_0.5pct', lambda x: x['op'] * 0.995),
        ('open_minus_0.8pct', lambda x: x['op'] * 0.992),
        ('open_minus_1.0pct', lambda x: x['op'] * 0.990),
    ]
    def ev(fn):
        fills, wedges, rets, ttfs = [], [], [], []
        for x in r.itertuples(index=False):
            row = {'prev': x.prev, 'op': x.op}
            lim = fn(row)
            arr = paths[(x.sym, x.day)]
            hit = np.where(arr[:, 1] <= lim + 1e-9)[0]
            if len(hit):
                px = float(arr[hit[0], 1])
                fills.append(1)
                wedges.append((px / x.op - 1.0) * 100.0)
                ttfs.append(arr[hit[0], 0] - (T0 + 30 * 60))
                rets.append((x.c1030 / px - 1.0) * 100.0 - COST * 100.0)
            else:
                fills.append(0)
                rets.append(0.0)
        fills = np.asarray(fills, bool)
        rets = np.asarray(rets, float)
        return {
            'fill_rate_pct': _r(fills.mean() * 100.0, 1),
            'wedge_mean_pct': _r(np.mean(wedges), 3) if wedges else None,
            'conditional_net_pct': _r(rets[fills].mean(), 3) if fills.any() else None,
            'expected_net_pct': _r(rets.mean(), 3),
            'win_rate_filled_pct': _r((rets[fills] > 0).mean() * 100.0, 1) if fills.any() else None,
            'median_time_to_fill_s': _r(np.median(ttfs), 1) if ttfs else None,
        }
    rule_out = {name: ev(fn) for name, fn in rules}
    best_name = max(rule_out, key=lambda k: rule_out[k]['expected_net_pct'])
    # 校验前收推导：12-08 前收来自 12-07 tick 收盘，对比 12-07 分钟收盘。
    val = {'note': 'not_available'}
    try:
        mp = pd.read_parquet(bc.P, columns=['sym', 'date', 'hhmm', 'c'])
        mp['date'] = pd.to_datetime(mp['date']).dt.date.astype(str)
        m7 = mp[mp['date'] == '2026-12-07'].sort_values(['sym', 'hhmm']).groupby('sym').tail(1)
        m7 = m7.set_index('sym')['c'].astype(float)
        t8 = closes[(closes['date'] == '2026-12-08') & closes['prev_tick'].notna()].copy()
        t8['sym_min'] = t8['sym'].str.replace('.', '_', regex=False)
        t8 = t8.set_index('sym_min')['prev_tick'].astype(float)
        common = m7.index.intersection(t8.index)
        if len(common):
            err = (t8.loc[common] / m7.loc[common] - 1.0) * 10000.0
            val = {'date': '2026-12-08', 'n_symbols': int(len(common)),
                   'median_abs_error_bp': _r(np.median(np.abs(err)), 2),
                   'mean_error_bp': _r(np.mean(err), 2), 'std_error_bp': _r(np.std(err), 2)}
    except Exception as exc:
        val = {'note': 'validation_failed: ' + str(exc)[:120]}
    out = {
        'available': True,
        'days': sorted(r['day'].unique().tolist()),
        'n_candidates': int(len(r)),
        'n_by_day': {str(k): int(v) for k, v in r.groupby('day').size().items()},
        'rules': rule_out,
        'best_rule_by_expected_net': best_name,
        'best_expected_net_pct': rule_out[best_name]['expected_net_pct'],
        'prev_close_validation': val,
        'note': 'tick 样本只有 4 个可推前收交易日、66 个候选，且 4 日样本整体为负；仅作探索性复核，不能替代 20 日以上确认性检验。',
    }
    return out


def main():
    if not os.path.isfile(bc.P):
        raise RuntimeError('minute panel not found; set CB_MIN_PATH: ' + bc.P)
    if not os.path.isfile(TICK):
        raise RuntimeError('tick panel not found; set CB_TICK_PATH: ' + TICK)
    t, R = at.load_data()
    picks = at.select_top5(t, R, 5)
    s = build_trades(t, picks)
    s = attach_minute_path(s)
    if s['path_low'].isna().any():
        raise RuntimeError('missing minute path for %d trades' % int(s['path_low'].isna().sum()))

    # H9：全样本 + 按日期中位数分半
    days = sorted(s['day'].unique())
    split = days[len(days) // 2]
    h9 = {
        'full': cluster_ols(s['g'].values, s['ro'].values, s['day'].values),
        'first_half': cluster_ols(s[s['day'] < split]['g'].values, s[s['day'] < split]['ro'].values,
                                  s[s['day'] < split]['day'].values),
        'second_half': cluster_ols(s[s['day'] >= split]['g'].values, s[s['day'] >= split]['ro'].values,
                                   s[s['day'] >= split]['day'].values),
        'split_day': split,
        'status': 'not_supported',
        'note': '全样本斜率 0.168、聚类 t=0.65；前半斜率 -0.34、后半 +0.52，符号翻转，不能认为深度-毛收益线性关系稳定。',
    }

    # H10：执行表面次模性
    h10 = h10_submodularity(s, 0.0, 0.5)
    h10_alt = h10_submodularity(s, 0.0, 1.0)

    # H11 + H12：盘前限价协议的成交选择与执行前沿
    frontier, daily_map = frontier_by_h(s, picks)
    for h in [-0.5, -0.4, -0.3, -0.2, -0.1, -0.05]:
        frontier['%.2f' % h]['selection_term_bootstrap_ci95'] = bootstrap_selection(s, h, n_boot=1000)

    # 前沿角点检验：所有 h<0 与 h=0 的逐日配对 bootstrap
    base_daily = daily_map[0.0]
    negative_diffs = {}
    for h in [-1.0, -0.8, -0.6, -0.5, -0.4, -0.3, -0.25, -0.2, -0.15, -0.1, -0.05]:
        negative_diffs['%.2f' % h] = bootstrap_mean_diff(daily_map[h], base_daily)
    best_h = max(H_GRID, key=lambda h: frontier['%.2f' % h]['portfolio_daily']['mean_pct'])
    h12 = {
        'protocol': '盘前限价协议：h>=0 时集合竞价按开盘价成交；h<0 时仅在 09:31-10:30 分钟最低价触及限价时按限价成交；未成交计 0。',
        'grid_h_pct': H_GRID,
        'best_h_pct': best_h,
        'best_daily_mean_pct': frontier['%.2f' % best_h]['portfolio_daily']['mean_pct'],
        'difference_vs_h0': negative_diffs,
        'status': 'not_supported_boundary_solution',
        'note': '在当前 99 日 top5 盘前限价协议上，最优解在 h=0 的成交保证边界，不是内点；把限价压到开盘价以下使日均净收益从 0.552% 降到约 0.17%-0.20%。4 日 tick 连续竞价协议下，网格最佳也在边界 open-1.0%（期望净收益 -0.380%），且全样本为负；两套样本都未出现内点最优，但协议不同，不能外推为普遍定律。',
    }

    # 容量代理
    cap = capacity_summary(s)

    # tick 四日探索性复核
    tick = tick_frontier_4d()

    res = {
        'version': 'v1.2-exploratory',
        'sample': {
            'days_total': int(len(R)), 'trade_days': int(s['day'].nunique()),
            'trades': int(len(s)), 'cost_bp': COST * 1e4,
            'selection': 'v21.5 RRST gamma=0.30, k=3, top5, w=min(90%/n,45%)',
            'entry_base': 'first bar open', 'exit': '10:30 close',
            'note': '99 日干净 top5 样本；v1.2 的限价路径检验为分钟级探索性反事实，不是实盘成交记录。',
        },
        'H9_slope_curvature': h9,
        'H10_submodularity': {'f0_to_f0.5': h10, 'f0_to_f1.0': h10_alt},
        'H11_selection_and_H12_frontier': {
            'frontier_by_h': frontier,
            'H11_status': 'exploratory_support_identity_exact',
            'H11_note': '在 h<0 的限价下，成交条件净收益显著低于全候选潜在净收益，选择项为负；分解恒等式误差为 0。识别依赖分钟路径模型，属于 B 级探索性证据。',
            'H12_detail': h12,
        },
        'capacity_proxy_99d': cap,
        'tick_frontier_4d': tick,
        'limitations': [
            '分钟级低点无法识别排队优先级与逐笔成交顺序；若价格触及限价但未排到，真实成交率会更低。',
            'h>=0 的盘前限价按开盘价成交，是集合竞价参与假设；与实际 09:30 后连续竞价挂单的楔子不同。',
            'tick 仅 4 个可推前收交易日、66 个候选，远低于 v1.2 路线图要求的 20 日与 500 候选券日。',
            '实盘成交只有 6 笔；v1.2 的新结果只用于研究，不能直接改生产限价或仓位。',
            'H10 的负号主要来自收益分母 1+fg 的代数性质，不能当作独立的行为学证据。',
        ],
        'note': '理论 v1.2 探索性实证包；结论分级为 B/C，不构成收益承诺或生产参数授权。',
    }
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps({
        'H9_full': res['H9_slope_curvature']['full'],
        'H9_first': res['H9_slope_curvature']['first_half'],
        'H9_second': res['H9_slope_curvature']['second_half'],
        'H10': h10,
        'H12_best_h': best_h,
        'H12_best_mean': h12['best_daily_mean_pct'],
        'H12_h_minus_0.4_vs_0': h12['difference_vs_h0']['-0.40'],
        'capacity_single_minute': cap['windows']['10:30_single_minute'],
        'tick_n': tick.get('n_candidates'),
    }, ensure_ascii=False, indent=2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()