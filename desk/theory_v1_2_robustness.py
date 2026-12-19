# coding=utf-8
"""v1.2.1 审计与稳健性：不改变 v1.2 结果，只增加区间、分位数、成本、成交假设与跨期稳定性检查。"""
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
import theory_v1_2_tests as v12  # noqa: E402

if os.environ.get('CB_MIN_PATH'):
    bc.P = os.environ['CB_MIN_PATH']
TICK = os.environ.get('CB_TICK_PATH', r'<DATA_ROOT>\tick\cb_tick_5d.parquet')
OUT_DIR = os.path.join(BASE, 'research', 'v26')
OUT = os.path.join(OUT_DIR, 'robustness.json')
COST = 0.0010


def _r(x, nd=4):
    if x is None:
        return None
    if isinstance(x, (float, np.floating)):
        if not np.isfinite(float(x)):
            return None
        return round(float(x), nd)
    return x


def daily_for(s, picks, h, cost=COST, mode='orig'):
    out = []
    for day, names in picks:
        if not names:
            out.append(0.0)
            continue
        idx = (s['day'].values == str(day))
        n = int(idx.sum())
        if n == 0:
            out.append(0.0)
            continue
        ww = min(0.90 / n, 0.45)
        z = s.loc[idx]
        op = z['op'].values
        L = op * (1.0 + h / 100.0)
        if h >= 0:
            fill = np.ones(len(z), dtype=bool)
            ent = op
        elif mode == 'round_tick':
            Lr = np.floor(L / 0.001 + 1e-9) * 0.001
            fill = z['path_low'].values <= Lr + 1e-12
            ent = Lr
        elif mode == 'two_tick_buffer':
            Lr = np.floor((L - 0.002) / 0.001 + 1e-9) * 0.001
            fill = z['path_low'].values <= Lr + 1e-12
            ent = Lr
        elif mode == 'strict_close_through':
            fill = z['path_min_close'].values <= L + 1e-12
            ent = L
        else:
            fill = z['path_low'].values <= L + 1e-9
            ent = L
        r = (z['c1030'].values / ent - 1.0 - cost) * 100.0
        out.append(float(np.sum(np.where(fill, r, 0.0)) * ww))
    return np.asarray(out, float)


def diff_stats(a, b):
    d = np.asarray(a, float) - np.asarray(b, float)
    return {
        'mean_diff_pct': _r(d.mean(), 4),
        'win_days': int((d > 1e-12).sum()),
        'lose_days': int((d < -1e-12).sum()),
        'tie_days': int((np.abs(d) <= 1e-12).sum()),
        'median_diff_pct': _r(np.median(d), 4),
        'q10_pct': _r(np.percentile(d, 10), 4),
        'q90_pct': _r(np.percentile(d, 90), 4),
    }


def h9_ci(z):
    b = v12.cluster_ols(z['g'].values, z['ro'].values, z['day'].values)
    se = b['cluster_se_slope']
    return {
        'slope': b['slope'], 'cluster_se': se,
        'ci95_normal': [_r(b['slope'] - 1.96 * se, 3), _r(b['slope'] + 1.96 * se, 3)],
        'n': b['n'], 'clusters': b['clusters'],
        'note': '正态近似区间，仅用于说明 H9 的估计不确定性；不是预注册确认性检验。',
    }


def main():
    if not os.path.isfile(bc.P):
        raise RuntimeError('minute panel not found; set CB_MIN_PATH: ' + bc.P)
    if not os.path.isfile(TICK):
        raise RuntimeError('tick panel not found; set CB_TICK_PATH: ' + TICK)
    t, R = at.load_data()
    picks = at.select_top5(t, R, 5)
    s = v12.build_trades(t, picks)
    s = v12.attach_minute_path(s)
    raw = pd.read_parquet(bc.P, columns=['sym', 'date', 'hhmm', 'c'])
    raw['date'] = pd.to_datetime(raw['date']).dt.date
    raw = raw[(raw['hhmm'] >= 931) & (raw['hhmm'] <= 1030)].copy()
    raw['day'] = raw['date'].astype(str)
    mc = raw.groupby(['sym', 'day'])['c'].min().rename('path_min_close').reset_index()
    s = s.merge(mc, on=['sym', 'day'], how='left')
    if s['path_min_close'].isna().any():
        raise RuntimeError('missing minute close path')

    days = sorted(s['day'].unique())
    split = days[len(days) // 2]
    base = daily_for(s, picks, 0.0)
    h01 = daily_for(s, picks, -0.1)
    h04 = daily_for(s, picks, -0.4)

    out = {
        'version': 'v1.2.1-robustness',
        'sample': {'days': int(len(base)), 'trade_days': int(s['day'].nunique()), 'trades': int(len(s))},
        'H9_confidence_intervals': {
            'full': h9_ci(s),
            'first_half': h9_ci(s[s['day'] < split]),
            'second_half': h9_ci(s[s['day'] >= split]),
        },
        'H11_selection_by_g_quartile_h_minus_0.1': [],
        'H12_robustness': {},
        'tick_prev_close_validation': [],
        'audit_checks': [
            '复核 v1.2 JSON 中 H9、H10、H11、H12 与容量数字，未发现算术或单位错误。',
            '新增 H9 聚类标准误正态区间、H11 分位数选择项、限价取整/严格穿价/两跳缓冲、成本 5/10/15bp 与前后半段稳定性。',
            'v1.2 的原始脚本与 JSON 保持不改；本文件只增加稳健性层。',
        ],
    }

    # H11 分位数选择项
    z = s.copy()
    z['gq'] = pd.qcut(z['g'], 4, labels=False)
    h = -0.1
    L = z['op'].values * (1.0 + h / 100.0)
    F = (z['path_low'].values <= L + 1e-9)
    W = (z['c1030'].values / L - 1.0 - COST) * 100.0
    for q in range(4):
        idx = (z['gq'].values == q)
        f = F[idx]
        w = W[idx]
        p = float(f.mean())
        unc = float(w.mean())
        cond = float(w[f].mean()) if f.any() else None
        cov = float(np.mean((f.astype(float) - p) * (w - unc)))
        sel = cov / p if p > 0 else None
        out['H11_selection_by_g_quartile_h_minus_0.1'].append({
            'quartile': q + 1, 'n': int(idx.sum()),
            'fill_rate_pct': _r(p * 100.0, 1),
            'conditional_net_pct': _r(cond, 3),
            'unconditional_hypothetical_net_pct': _r(unc, 3),
            'selection_term_pct': _r(sel, 3),
        })

    # H12 逐日基础结果
    out['H12_robustness']['baseline'] = {
        'h_0_daily_mean_pct': _r(base.mean(), 4),
        'h_minus_0.1_daily_mean_pct': _r(h01.mean(), 4),
        'h_minus_0.4_daily_mean_pct': _r(h04.mean(), 4),
        'h_minus_0.1_vs_0': diff_stats(h01, base),
        'h_minus_0.4_vs_0': diff_stats(h04, base),
    }
    # 成交假设
    fill_modes = {}
    for mode in ['round_tick', 'two_tick_buffer', 'strict_close_through']:
        rec = {}
        for h in [-0.1, -0.4]:
            a = daily_for(s, picks, h, mode=mode)
            rec['h_%+0.1f' % h] = {
                'daily_mean_pct': _r(a.mean(), 4),
                'diff_vs_base': diff_stats(a, base),
            }
        fill_modes[mode] = rec
    out['H12_robustness']['fill_rule_variants'] = fill_modes
    # 成本敏感性
    cost_rec = {}
    for cost in [0.0005, 0.0010, 0.0015]:
        b = daily_for(s, picks, 0.0, cost=cost)
        rec = {'base_h0': _r(b.mean(), 4)}
        for h in [-0.1, -0.4]:
            a = daily_for(s, picks, h, cost=cost)
            rec['h_%+0.1f' % h] = _r(a.mean(), 4)
            rec['diff_%+0.1f' % h] = _r((a - b).mean(), 4)
        cost_rec['%gbp' % (cost * 10000)] = rec
    out['H12_robustness']['cost_sensitivity'] = cost_rec
    # 前后半段
    halves = {}
    for label, zz in [('first_half', s[s['day'] < split]), ('second_half', s[s['day'] >= split])]:
        dset = set(zz['day'].unique())
        p2 = [(d, names) for d, names in picks if str(d) in dset]
        b = daily_for(zz, p2, 0.0)
        a01 = daily_for(zz, p2, -0.1)
        a04 = daily_for(zz, p2, -0.4)
        halves[label] = {
            'days': int(len(b)), 'trades': int(len(zz)),
            'base_h0': _r(b.mean(), 4), 'h_minus_0.1': _r(a01.mean(), 4),
            'h_minus_0.4': _r(a04.mean(), 4),
            'diff_h_minus_0.1': _r((a01 - b).mean(), 4),
            'diff_h_minus_0.4': _r((a04 - b).mean(), 4),
        }
    out['H12_robustness']['split_half'] = {'split_day': split, **halves}
    # 极端日剔除
    d = h01 - base
    order = np.argsort(d)
    out['H12_robustness']['tail_sensitivity_h_minus_0.1'] = {
        'exclude_5_worst_days_mean_diff_pct': _r(np.delete(d, order[:5]).mean(), 4),
        'exclude_5_best_days_mean_diff_pct': _r(np.delete(d, order[-5:]).mean(), 4),
        'exclude_both_10_mean_diff_pct': _r(np.delete(d, np.r_[order[:5], order[-5:]]).mean(), 4),
    }

    # tick 三日前收校验
    tick = pd.read_parquet(TICK, columns=['sym', 'ts', 'px'])
    tick['date'] = tick['ts'].dt.date.astype(str)
    tick['sym2'] = tick['sym'].str.replace('.', '_', regex=False)
    tick['tod'] = tick['ts'].dt.strftime('%H:%M:%S')
    m = tick[(tick['px'] > 0) & (tick['tod'] <= '15:00:00')]
    closes = m.groupby(['sym2', 'date'], sort=True).tail(1)[['sym2', 'date', 'px']].sort_values(['sym2', 'date'])
    closes['prev_tick'] = closes.groupby('sym2')['px'].shift(1)
    mp = pd.read_parquet(bc.P, columns=['sym', 'date', 'hhmm', 'c'])
    mp['date'] = pd.to_datetime(mp['date']).dt.date.astype(str)
    mclose = mp.sort_values(['sym', 'date', 'hhmm']).groupby(['sym', 'date']).tail(1)[['sym', 'date', 'c']]
    for td, prior in [('2026-12-07', '2026-12-04'), ('2026-12-08', '2026-12-07'), ('2026-12-09', '2026-12-08')]:
        tt = closes[(closes['date'] == td) & closes['prev_tick'].notna()].set_index('sym2')['prev_tick'].astype(float)
        mm = mclose[mclose['date'] == prior].set_index('sym')['c'].astype(float)
        common = tt.index.intersection(mm.index)
        err = (tt.loc[common] / mm.loc[common] - 1.0) * 10000.0
        out['tick_prev_close_validation'].append({
            'date': td, 'prior_date': prior, 'n_symbols': int(len(common)),
            'median_abs_error_bp': _r(np.median(np.abs(err)), 2),
            'mean_error_bp': _r(err.mean(), 2), 'std_error_bp': _r(err.std(), 2),
            'p95_abs_error_bp': _r(np.percentile(np.abs(err), 95), 2),
        })

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({
        'H9_ci_full': out['H9_confidence_intervals']['full'],
        'H11_gq': out['H11_selection_by_g_quartile_h_minus_0.1'],
        'fill_modes': fill_modes,
        'cost': cost_rec,
        'split': halves,
        'tail': out['H12_robustness']['tail_sensitivity_h_minus_0.1'],
        'tick_val': out['tick_prev_close_validation'],
    }, ensure_ascii=False, indent=2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()