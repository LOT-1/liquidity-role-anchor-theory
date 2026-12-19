# coding=utf-8
"""理论 v1.1 的探索性比较静态：毛收益-深度斜率与盈亏平衡回收坐标。

样本：v22/v23 的 99 日干净 top5 样本（97 个有成交日、476 笔）。
口径：g=(prev/open-1)*100；毛收益 r_o=(c1030/open-1)*100（未扣 10bp）。
输出：research/v25/comparative_statics.json。只读，不改生产。
"""
from __future__ import print_function

import io
import json
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bt_clean as bc  # noqa: E402

if os.environ.get('CB_MIN_PATH'):
    bc.P = os.environ['CB_MIN_PATH']

import anchor_theory_tests as at  # noqa: E402

OUT_DIR = os.path.join(BASE, 'research', 'v25')
OUT = os.path.join(OUT_DIR, 'comparative_statics.json')
COST_PCT = 0.10


def cluster_ols(x, y, groups):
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
        'intercept_pct': round(float(beta[0]), 4),
        'slope': round(float(beta[1]), 4),
        'ols_se_slope': round(float(ols_se), 4),
        'ols_t_slope': round(float(beta[1] / ols_se), 2),
        'cluster_se_intercept_pct': round(float(np.sqrt(V[0, 0])), 4),
        'cluster_se_slope': round(float(np.sqrt(V[1, 1])), 4),
        'cluster_t_slope': round(float(beta[1] / np.sqrt(V[1, 1])), 2),
        'r2': round(float(1.0 - (res @ res) / ((y - y.mean()) @ (y - y.mean()))), 4),
        'n': int(n), 'clusters': G,
        'pearson': round(float(np.corrcoef(x, y)[0, 1]), 4),
        'spearman': round(float(pd.Series(x).corr(pd.Series(y), method='spearman')), 4),
    }


def main():
    if not os.path.isfile(bc.P):
        raise RuntimeError('minute panel not found; set CB_MIN_PATH: ' + bc.P)
    t, R = at.load_data()
    picks = at.select_top5(t, R, 5)
    rows = []
    for day, names in picks:
        if not names:
            continue
        c = t[(t['date'] == day) & (t['sym'].isin(names))]
        for r in c.itertuples():
            if not np.isfinite(r.op) or r.op <= 0 or not np.isfinite(r.prev):
                continue
            rows.append((str(day), (float(r.prev) / float(r.op) - 1.0) * 100.0,
                         (float(r.c1030) / float(r.op) - 1.0) * 100.0))
    df = pd.DataFrame(rows, columns=['date', 'g', 'ro'])
    ols = cluster_ols(df['g'].values, df['ro'].values, df['date'].values)
    a, b = ols['intercept_pct'], ols['slope']
    # 精确边界下，若 r_o(g)=a+b*g（均为百分比单位），则 f*(g)=A/g+B。
    A = (a - COST_PCT) / (1.0 + COST_PCT / 100.0)
    B = b / (1.0 + COST_PCT / 100.0)

    df['quartile'] = pd.qcut(df['g'], 4, labels=['Q1_shallowest', 'Q2', 'Q3', 'Q4_deepest'])
    quartiles = []
    for q, z in df.groupby('quartile', sort=False):
        gm, ro = float(z['g'].mean()), float(z['ro'].mean())
        f_obs = ((1.0 + ro / 100.0) / (1.0 + COST_PCT / 100.0) - 1.0) / (gm / 100.0)
        f_fit = A / gm + B
        quartiles.append({
            'group': str(q), 'n': int(len(z)),
            'g_mean_pct': round(gm, 3), 'gross_mean_pct': round(ro, 3),
            'fstar_observed': round(float(f_obs), 3),
            'fstar_affine_fit': round(float(f_fit), 3),
            'fragility_elasticity_fit': round(float(1.0 - B / f_fit), 3),
        })

    curve = []
    for gm in [0.5, 1.0, 1.5, 2.0, 2.5, 3.0]:
        f_fit = A / gm + B
        curve.append({'g_pct': gm, 'fstar_affine_fit': round(float(f_fit), 3),
                      'fragility_elasticity_fit': round(float(1.0 - B / f_fit), 3)})

    res = {
        'sample': {
            'days': int(len(R)), 'trade_days': int(df['date'].nunique()),
            'trades': int(len(df)), 'cost_pct': COST_PCT,
            'note': 'v22/v23 干净 top5 样本；毛收益从开盘到 10:30 收盘，未扣 10bp。',
        },
        'affine_gross_return': ols,
        'affine_fstar_parameters': {
            'A_pct': round(float(A), 4), 'B': round(float(B), 4),
            'formula': 'f*(g)=A/g+B; A=(a-c)/(1+c), B=b/(1+c), 百分比单位',
        },
        'quartiles': quartiles,
        'break_even_curve': curve,
        'note': ('探索性描述：斜率在常规 OLS 与按日聚类标准误下均不显著，'
                 '不能把线性关系当作已证实的规律；曲线仅用于把 v1.0 的边界几何参数化，'
                 '并生成 v1.1 的 H9/H10 预注册检验。'),
    }
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()