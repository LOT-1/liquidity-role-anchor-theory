# coding=utf-8
"""v1.4 阈值曲线实验：命题 14 的等价形式、日聚类 bootstrap 与分半可迁移性。

数据与 v1.2 完全同源：99 日 top5，分钟路径触价反事实，10bp 总成本，10:30 退出。
本脚本只读数据，输出 research/v28/threshold_curves.json；不修改生产文件。

用法：
    CB_MIN_PATH=/path/to/cb_min_all.parquet python lab/threshold_curves.py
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
DESK = os.path.join(BASE, 'desk')
if DESK not in sys.path:
    sys.path.insert(0, DESK)

import theory_v1_2_tests as t12  # noqa: E402

OUT_DIR = os.path.join(BASE, 'research', 'v28')
OUT = os.path.join(OUT_DIR, 'threshold_curves.json')
COST = 0.0010
SEED = 20261220
N_BOOT = 2000
Q_GRID = [0.0005, 0.0010, 0.0015, 0.0020, 0.0025, 0.0030,
          0.0040, 0.0050, 0.0060, 0.0080, 0.0100]


def _r(x, nd=4):
    if x is None:
        return None
    if isinstance(x, (float, np.floating)):
        if not np.isfinite(float(x)):
            return None
        return round(float(x), nd)
    return x


def curve_rows(df, q_grid=Q_GRID, cost=COST):
    """逐 q 计算命题 14/15 的阈值曲线（单候选等权口径，小数换算为 pct 输出）。"""
    op = df['op'].to_numpy(float)
    c1030 = df['c1030'].to_numpy(float)
    low = df['path_low'].to_numpy(float)
    w0 = c1030 / op - 1.0 - cost
    mu = float(w0.mean())
    rows = []
    for q in q_grid:
        lim = op * (1.0 - q)
        fill = low <= lim + 1e-9
        p = float(fill.mean())
        pot = c1030 / lim - 1.0 - cost
        m = float(pot.mean())
        if p > 0:
            cond = float(pot[fill].mean())
            s = cond - m
            sstar = mu / p - m
            gap = cond - mu / p
            u_diff = p * cond - mu
            err = abs(gap - (s - sstar))
        else:
            cond = s = sstar = gap = u_diff = None
            err = None
        rows.append({
            'q_pct': _r(q * 100.0, 2),
            'p_pct': _r(p * 100.0, 2),
            'fill_conditional_net_pct': _r(None if cond is None else cond * 100.0, 4),
            'unconditional_hypothetical_net_pct': _r(m * 100.0, 4),
            'selection_term_pct': _r(None if s is None else s * 100.0, 4),
            'threshold_s_star_pct': _r(None if sstar is None else sstar * 100.0, 4),
            'gap_pct': _r(None if gap is None else gap * 100.0, 4),
            'U_diff_pct': _r(None if u_diff is None else u_diff * 100.0, 4),
            'gap_identity_error': err,
        })
    valid = [r for r in rows if r['U_diff_pct'] is not None]
    best = max([{'q_pct': 0.0, 'U_diff_pct': 0.0}] + valid,
               key=lambda r: r['U_diff_pct'])
    return {
        'n_trades': int(len(df)),
        'n_days': int(df['day'].nunique()),
        'cost_bp': _r(cost * 10000.0, 2),
        'mu_trade_pct': _r(mu * 100.0, 4),
        'best_q_pct': best['q_pct'],
        'best_U_diff_pct': best['U_diff_pct'],
        'all_gaps_negative': bool(all(r['gap_pct'] < 0 for r in valid)),
        'n_gaps_negative': int(sum(r['gap_pct'] < 0 for r in valid)),
        'n_q': int(len(valid)),
        'curves': rows,
    }


def subset_summary(row):
    valid = [r for r in row['curves'] if r['gap_pct'] is not None]
    mx = max(valid, key=lambda r: r['gap_pct'])
    return {
        'n_trades': row['n_trades'],
        'n_days': row['n_days'],
        'mu_trade_pct': row['mu_trade_pct'],
        'best_q_pct': row['best_q_pct'],
        'best_U_diff_pct': row['best_U_diff_pct'],
        'all_gaps_negative': row['all_gaps_negative'],
        'n_gaps_negative': row['n_gaps_negative'],
        'n_q': row['n_q'],
        'max_gap_pct': mx['gap_pct'],
        'max_gap_q_pct': mx['q_pct'],
        'gap_by_q_pct': {'%.2f' % r['q_pct']: r['gap_pct'] for r in valid},
    }


def bootstrap_day_cluster(df, q_grid=Q_GRID, cost=COST, n_boot=N_BOOT, seed=SEED):
    op = df['op'].to_numpy(float)
    c1030 = df['c1030'].to_numpy(float)
    low = df['path_low'].to_numpy(float)
    w0 = c1030 / op - 1.0 - cost
    n = len(df)
    fill_mat = np.zeros((n, len(q_grid)), dtype=bool)
    pot_mat = np.zeros((n, len(q_grid)), dtype=float)
    for j, q in enumerate(q_grid):
        lim = op * (1.0 - q)
        fill_mat[:, j] = low <= lim + 1e-9
        pot_mat[:, j] = c1030 / lim - 1.0 - cost
    days = df['day'].astype(str).to_numpy()
    uniq = sorted(set(days))
    groups = [np.where(days == d)[0] for d in uniq]
    nd = len(groups)
    rng = np.random.RandomState(seed)
    gap_b = np.empty((n_boot, len(q_grid)))
    u_b = np.empty((n_boot, len(q_grid)))
    q0_best = np.zeros(n_boot, dtype=bool)
    for b in range(n_boot):
        take = rng.randint(0, nd, nd)
        idx = np.concatenate([groups[j] for j in take])
        mu_b = float(w0[idx].mean())
        f = fill_mat[idx]
        pot = pot_mat[idx]
        cnt = f.sum(axis=0).astype(float)
        p = cnt / len(idx)
        with np.errstate(divide='ignore', invalid='ignore'):
            cond = np.where(cnt > 0, (pot * f).sum(axis=0) / cnt, np.nan)
        gap = cond - mu_b / p
        u = p * cond - mu_b
        gap_b[b] = gap
        u_b[b] = u
        q0_best[b] = bool(np.all(u <= 0))
    out_rows = []
    for j, q in enumerate(q_grid):
        g = gap_b[:, j]
        u = u_b[:, j]
        g = g[np.isfinite(g)]
        u = u[np.isfinite(u)]
        out_rows.append({
            'q_pct': _r(q * 100.0, 2),
            'gap_ci95_low_pct': _r(np.percentile(g, 2.5) * 100.0, 4),
            'gap_ci95_high_pct': _r(np.percentile(g, 97.5) * 100.0, 4),
            'share_boot_gap_negative_pct': _r((g < 0).mean() * 100.0, 2),
            'U_diff_ci95_low_pct': _r(np.percentile(u, 2.5) * 100.0, 4),
            'U_diff_ci95_high_pct': _r(np.percentile(u, 97.5) * 100.0, 4),
            'share_boot_U_positive_pct': _r((u > 0).mean() * 100.0, 2),
        })
    return {
        'method': '按交易日整群有放回重采样（97 个交易日），每次保留日内全部候选；百分位区间。',
        'n_boot': n_boot,
        'seed': seed,
        'n_days_clusters': nd,
        'share_boot_q0_best_pct': _r(q0_best.mean() * 100.0, 2),
        'curves': out_rows,
    }


def decomposition_halves(first, second):
    rows = []
    a = {r['q_pct']: r for r in first['curves']}
    b = {r['q_pct']: r for r in second['curves']}
    for q in [r['q_pct'] for r in first['curves']]:
        ra, rb = a[q], b[q]
        pA, pB = ra['p_pct'] / 100.0, rb['p_pct'] / 100.0
        cA, cB = ra['fill_conditional_net_pct'] / 100.0, rb['fill_conditional_net_pct'] / 100.0
        muA, muB = first['mu_trade_pct'] / 100.0, second['mu_trade_pct'] / 100.0
        DA = pA * cA - muA
        DB = pB * cB - muB
        delta = DB - DA
        pbar = 0.5 * (pA + pB)
        cbar = 0.5 * (cA + cB)
        comp_c = pbar * (cB - cA)
        comp_p = cbar * (pB - pA)
        comp_mu = -(muB - muA)
        err = abs(delta - (comp_c + comp_p + comp_mu))
        rows.append({
            'q_pct': q,
            'p_first_pct': ra['p_pct'], 'p_second_pct': rb['p_pct'],
            'conditional_first_pct': ra['fill_conditional_net_pct'],
            'conditional_second_pct': rb['fill_conditional_net_pct'],
            'D_first_pct': _r(DA * 100.0, 4),
            'D_second_pct': _r(DB * 100.0, 4),
            'delta_D_pct': _r(delta * 100.0, 4),
            'conditional_return_component_pct': _r(comp_c * 100.0, 4),
            'fill_rate_component_pct': _r(comp_p * 100.0, 4),
            'baseline_mean_component_pct': _r(comp_mu * 100.0, 4),
            'identity_error': err,
        })
    return rows


def h15_sign_transfer(train, test):
    rows = []
    ok = 0
    all_neg_ok = 0
    n = 0
    train_gaps, test_udiffs = [], []
    for rt, rs in zip(train['curves'], test['curves']):
        if rt['gap_pct'] is None or rs['U_diff_pct'] is None:
            continue
        pred_neg = rt['gap_pct'] < 0
        actual_neg = rs['U_diff_pct'] < 0
        ok += int(pred_neg == actual_neg)
        all_neg_ok += int(actual_neg)
        n += 1
        train_gaps.append(rt['gap_pct'])
        test_udiffs.append(rs['U_diff_pct'])
        rows.append({
            'q_pct': rt['q_pct'],
            'train_gap_pct': rt['gap_pct'],
            'predicted_sign': 'negative' if pred_neg else 'positive',
            'test_U_diff_pct': rs['U_diff_pct'],
            'test_sign': 'negative' if actual_neg else 'positive',
            'match': bool(pred_neg == actual_neg),
        })
    corr = None
    if len(train_gaps) > 2:
        corr = {
            'pearson_gap_vs_test_U_diff': _r(np.corrcoef(train_gaps, test_udiffs)[0, 1]),
            'spearman_gap_vs_test_U_diff': _r(pd.Series(train_gaps).corr(pd.Series(test_udiffs), method='spearman')),
        }
    return {
        'n_q': n,
        'sign_accuracy': '%d/%d' % (ok, n),
        'always_negative_baseline': '%d/%d' % (all_neg_ok, n),
        'matched_always_negative_baseline': bool(ok == all_neg_ok),
        'correlations': corr,
        'rows': rows,
    }


def main():
    if not os.environ.get('CB_MIN_PATH') and not os.path.isfile(t12.bc.P):
        raise RuntimeError('minute panel not found; set CB_MIN_PATH')
    t, R = t12.at.load_data()
    picks = t12.at.select_top5(t, R, 5)
    s = t12.build_trades(t, picks)
    s = t12.attach_minute_path(s)
    if s['path_low'].isna().any():
        raise RuntimeError('missing minute path for %d trades' % int(s['path_low'].isna().sum()))

    full = curve_rows(s)
    days = sorted(s['day'].unique())
    split = days[len(days) // 2]
    s1 = s[s['day'] < split].copy()
    s2 = s[s['day'] >= split].copy()
    first = curve_rows(s1)
    second = curve_rows(s2)
    dec = decomposition_halves(first, second)

    # g 四分位（按全样本 g 排序分组；仅作描述性异质性，不是独立样本外检验）
    sq = s.copy()
    sq['g_q'] = pd.qcut(sq['g'], 4, labels=False, duplicates='drop')
    quartiles = []
    for k in sorted(sq['g_q'].dropna().unique()):
        sub = sq[sq['g_q'] == k]
        cr = curve_rows(sub)
        qsum = subset_summary(cr)
        qsum.update({
            'quartile': int(k) + 1,
            'g_min_pct': _r(sub['g'].min(), 3),
            'g_max_pct': _r(sub['g'].max(), 3),
            'g_mean_pct': _r(sub['g'].mean(), 3),
        })
        quartiles.append(qsum)

    # 候选池宽度：top3 / top5 / top10（同一打分与分钟路径协议）
    top_n = []
    for n in [3, 5, 10]:
        if n == 5:
            dfn = s
            raw_n = len(dfn)
        else:
            pk = t12.at.select_top5(t, R, n)
            dfn = t12.build_trades(t, pk)
            dfn = t12.attach_minute_path(dfn)
            raw_n = len(dfn)
            dfn = dfn[dfn['path_low'].notna()].copy()
        cr = curve_rows(dfn)
        qsum = subset_summary(cr)
        qsum['top_n'] = n
        qsum['n_dropped_missing_path'] = int(raw_n - len(dfn))
        top_n.append(qsum)

    # 成本敏感性
    costs = []
    for c in [0.0005, 0.0010, 0.0015]:
        cr = curve_rows(s, cost=c)
        qsum = subset_summary(cr)
        qsum['cost_bp'] = _r(c * 10000.0, 2)
        qsum['mu_trade_pct'] = cr['mu_trade_pct']
        costs.append(qsum)

    boot = bootstrap_day_cluster(s)
    h15_12 = h15_sign_transfer(first, second)
    h15_21 = h15_sign_transfer(second, first)

    out = {
        'version': 'v1.4-exploratory',
        'sample': {
            'days_total': int(len(R)), 'trade_days': int(s['day'].nunique()),
            'trades': int(len(s)), 'cost_bp': COST * 10000.0,
            'q_grid_pct': [r['q_pct'] for r in full['curves']],
            'source': 'v1.2 99 日 top5 分钟路径反事实；10:30 退出；单候选等权口径',
            'note': '只读复算，不改生产参数；分钟触价代理的识别边界同 v1.2。',
        },
        'pre_registration': {
            'H15': '前半样本估计的阈值差距符号，应能预测后半样本各折价档相对 q=0 的优劣方向；反向同理。若测试半样本的符号全为负，则同时报告“恒预测为负”的基线准确率，不把退化一致性当作支持。',
            'fixed_before_split_results': True,
            'note': 'H15 为探索性方向检验（B/C 级），不是确认性样本外检验。',
        },
        'full': full,
        'halves': {
            'split_day': str(split),
            'first_half': first,
            'second_half': second,
            'decomposition': dec,
        },
        'gap_quartiles_h': quartiles,
        'top_n': top_n,
        'cost_sensitivity': costs,
        'bootstrap': boot,
        'H15_sign_transfer': {
            'train_first_test_second': h15_12,
            'train_second_test_first': h15_21,
            'note': '符号预测若全为负，则与“恒预测为负”完全退化；需结合 bootstrap 区间与跨半样本差异解读。',
        },
        'limitations': [
            '分钟低点触价是成交代理，未进入排队与逐笔顺序；阈值差距的绝对值会随真实成交率变化。',
            'bootstrap 仅反映 97 个交易日的抽样不确定性，不覆盖制度变化、券池变化与模型设定误差。',
            'top3/top5/top10 与 g 四分位是同一 99 日样本内的描述性切分，不是独立样本外检验。',
            '所有结果为 B/C 级探索性证据，不足以修改生产限价或仓位。',
        ],
        'note': 'v1.4 阈值曲线与不确定性实验；命题 15 的等价形式与分解见理论 v1.4。',
    }
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(out, ensure_ascii=False, indent=2))

    print(json.dumps({
        'full': subset_summary(full),
        'split_day': str(split),
        'first_best_q': first['best_q_pct'], 'second_best_q': second['best_q_pct'],
        'first_min_max_gap': [min(r['gap_pct'] for r in first['curves']), max(r['gap_pct'] for r in first['curves'])],
        'second_min_max_gap': [min(r['gap_pct'] for r in second['curves']), max(r['gap_pct'] for r in second['curves'])],
        'quartiles': [{k: v for k, v in q.items() if k != 'gap_by_q_pct'} for q in quartiles],
        'top_n': [{k: v for k, v in q.items() if k != 'gap_by_q_pct'} for q in top_n],
        'costs': [{k: v for k, v in q.items() if k != 'gap_by_q_pct'} for q in costs],
        'boot_share_q0_best': boot['share_boot_q0_best_pct'],
        'boot_rows': boot['curves'],
        'H15_12': {k: v for k, v in h15_12.items() if k != 'rows'},
        'H15_21': {k: v for k, v in h15_21.items() if k != 'rows'},
    }, ensure_ascii=False, indent=2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()