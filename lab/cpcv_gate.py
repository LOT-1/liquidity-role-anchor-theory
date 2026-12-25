# coding=utf-8
"""CPCV / PBO / DSR 统计可信度门控。

设计目的
--------
v29→v45 的研究迭代未记账试验次数 N，因此 hold-out 与单一路径 OOS 的显著性
会被系统性高估。本模块把「试验次数」与「组合路径数」变成可计算的一等公民，
输出 PBO（回测过拟合概率）、DSR（Deflated Sharpe Ratio）、按日聚类 t 与
块状 bootstrap 区间，并给出明确的 PASS / FAIL 判定。

输入口径
--------
每个候选策略提供等长的日度收益序列（已按统一成交口径与成本口径计算）。
本模块不做参数拟合，因此对给定 OOS 收益序列做「组合交叉验证式重采样」：
把样本切成 n_groups 个连续组，枚举 C(n_groups, k) 个测试组组合，
在互补组上计算 IS Sharpe 选出最优策略，再在测试组上评估其 OOS 排名分位。
这与 Bailey & Lopez de Prado (2014) 的 PBO 定义一致；与完整 CPCV 的差别
在于本模块不重新拟合模型参数，因此不得把它宣称为「重训后的 CPCV」。

用法
----
    python lab/cpcv_gate.py --self-test
    python lab/cpcv_gate.py --csv oos_daily.csv --n-trials 17 --out gate.json

CSV 长表格式：date,strategy,ret（ret 为小数，如 0.003 表示 0.3%）。
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import sys
from itertools import combinations
from statistics import NormalDist

import numpy as np

ANNUAL = 252.0
GAMMA = 0.5772156649015329  # Euler-Mascheroni constant
ND = NormalDist()


def sharpe(r: np.ndarray, annual: float = ANNUAL) -> float:
    r = np.asarray(r, dtype=float)
    if r.size < 2:
        return float('nan')
    sd = float(np.std(r, ddof=1))
    if sd <= 0 or not np.isfinite(sd):
        return float('nan')
    return float(np.mean(r) / sd * math.sqrt(annual))


def skewed_kurtosis(r: np.ndarray) -> tuple[float, float]:
    r = np.asarray(r, dtype=float)
    sd = float(np.std(r, ddof=1))
    if sd <= 0:
        return 0.0, 3.0
    z = (r - np.mean(r)) / sd
    skew = float(np.mean(z ** 3))
    kurt = float(np.mean(z ** 4))
    return skew, kurt


def deflated_sharpe(sr_obs: float, sr_variance: float, n_trials: int,
                    skew: float, kurt: float, n_obs: int,
                    risk_free: float = 0.0) -> float:
    """Bailey & Lopez de Prado (2014) DSR，返回 P(SR_true > 0) 的置信度。

    sr_variance 为候选策略族 Sharpe 的方差；无组合路径时可用 1/n_obs 作为
    Lo (2002) 近似并在报告中标注 approx_sr_variance=True。
    """
    if n_trials is None or n_trials < 1:
        raise ValueError('n_trials 必须显式给出，不能缺省推断试验次数')
    if sr_variance is None or not np.isfinite(sr_variance) or sr_variance < 0:
        raise ValueError('sr_variance 必须为非负有限值')
    n = max(int(n_trials), 2)
    z1 = ND.inv_cdf(1.0 - 1.0 / n)
    z2 = ND.inv_cdf(1.0 - 1.0 / (n * math.e))
    sr0 = math.sqrt(sr_variance) * ((1.0 - GAMMA) * z1 + GAMMA * z2)
    sr = float(sr_obs) - float(risk_free)
    denom = math.sqrt(max(1e-12, 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr))
    t_stat = (sr - sr0) * math.sqrt(max(1, n_obs - 1)) / denom
    return float(ND.cdf(t_stat))


def clustered_t(r: np.ndarray, cluster: np.ndarray) -> float:
    """按簇汇总的均值 t 统计量（按日聚类时 cluster 即日期编号）。"""
    r = np.asarray(r, dtype=float)
    cluster = np.asarray(cluster)
    if r.size == 0:
        return float('nan')
    uni, inv = np.unique(cluster, return_inverse=True)
    sums = np.bincount(inv, weights=r)
    counts = np.bincount(inv)
    cluster_means = sums / np.maximum(counts, 1)
    n_cl = cluster_means.size
    if n_cl < 2:
        return float('nan')
    se = float(np.std(cluster_means, ddof=1) / math.sqrt(n_cl))
    if se <= 0:
        return float('nan')
    return float(np.mean(r) / se)


def block_bootstrap_ci(r: np.ndarray, block: int = 10, n_boot: int = 1000,
                       alpha: float = 0.05, seed: int = 7) -> dict:
    """移动块状 bootstrap 的均值置信区间。"""
    r = np.asarray(r, dtype=float)
    n = r.size
    if n < block:
        block = max(1, n)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - block + 1, size=(n_boot, math.ceil(n / block)))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(n_boot, -1)[:, :n]
    boot = np.mean(r[idx], axis=1)
    lo, hi = np.percentile(boot, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return {'point': float(np.mean(r)), 'lo': float(lo), 'hi': float(hi),
            'block': block, 'n_boot': n_boot}


def _groups(n_obs: int, n_groups: int) -> list[np.ndarray]:
    edges = np.linspace(0, n_obs, n_groups + 1).astype(int)
    return [np.arange(edges[i], edges[i + 1]) for i in range(n_groups)
            if edges[i + 1] > edges[i]]


def cscv_paths(series: dict[str, np.ndarray], n_groups: int = 8, k: int = 2,
               embargo: int = 5) -> dict:
    """组合式重采样：枚举 C(n_groups,k) 个测试组组合，输出 PBO 与 OOS 路径。

    embargo 仅用于把测试组边界在 IS 中的相邻样本剔除；本模块不拟合参数，
    因此 embargo 只影响 IS 评估窗口，不改变 OOS 收益本身。
    """
    names = sorted(series.keys())
    arrays = {name: np.asarray(series[name], dtype=float) for name in names}
    n_obs = len(arrays[names[0]])
    if any(len(a) != n_obs for a in arrays.values()):
        raise ValueError('所有策略序列长度必须一致')
    if n_groups < 3 or k < 1 or k >= n_groups:
        raise ValueError('要求 n_groups >= 3 且 1 <= k < n_groups')
    groups = _groups(n_obs, n_groups)
    ng = len(groups)
    combos = list(combinations(range(ng), k))
    rows = []
    # 每个组在每个测试组合中的 OOS 收益累加器（用于拼完整 OOS 路径）
    path_acc = {name: np.zeros(n_obs, dtype=float) for name in names}
    path_cnt = np.zeros(n_obs, dtype=float)

    for test in combos:
        test_idx = np.concatenate([groups[i] for i in test])
        is_idx = np.concatenate([groups[i] for i in range(ng) if i not in test])
        if embargo > 0 and is_idx.size:
            lo, hi = int(test_idx.min()), int(test_idx.max())
            mask = (is_idx < lo - embargo) | (is_idx > hi + embargo)
            is_eval = is_idx[mask]
        else:
            is_eval = is_idx
        if is_eval.size < 5 or test_idx.size < 5:
            continue
        is_sr = {name: sharpe(arrays[name][is_eval]) for name in names}
        best = max(is_sr, key=lambda nm: (is_sr[nm] if np.isfinite(is_sr[nm]) else -1e9))
        oos_sr = {name: sharpe(arrays[name][test_idx]) for name in names}
        ranked = sorted(names, key=lambda nm: (oos_sr[nm] if np.isfinite(oos_sr[nm]) else -1e9))
        rank_pct = (ranked.index(best) + 1) / len(ranked)
        rows.append({
            'test_groups': list(test),
            'is_best': best,
            'is_sr': is_sr[best],
            'oos_rank_pct': rank_pct,
            'oos_sr_best': oos_sr[best],
            'oos_sr_median': float(np.median([v for v in oos_sr.values() if np.isfinite(v)])),
        })
        for name in names:
            path_acc[name][test_idx] += arrays[name][test_idx]
        path_cnt[test_idx] += 1.0

    paths = {name: (path_acc[name] / np.maximum(path_cnt, 1.0))
             for name in names}
    pbo = float(np.mean([1.0 if row['oos_rank_pct'] < 0.5 else 0.0 for row in rows])) if rows else float('nan')
    return {
        'n_obs': n_obs, 'n_groups': ng, 'k': k, 'embargo': embargo,
        'n_combos': len(rows), 'pbo': pbo, 'combos': rows,
        'paths': paths,
    }


def evaluate(series: dict[str, np.ndarray], n_trials: int | None,
             n_groups: int = 8, k: int = 2, embargo: int = 5,
             cost_bp: float = 0.0,
             pbo_max: float = 0.05, dsr_min: float = 0.95,
             cluster: np.ndarray | None = None, seed: int = 7) -> dict:
    """统一门控：PBO、DSR、按簇 t、块状 bootstrap；n_trials 缺省即 FAIL。"""
    if not series:
        raise ValueError('至少需要一个策略序列')
    names = sorted(series.keys())
    arrays = {nm: np.asarray(series[nm], dtype=float) for nm in names}
    if cost_bp:
        arrays = {nm: v - cost_bp / 10000.0 for nm, v in arrays.items()}
    res = cscv_paths(arrays, n_groups=n_groups, k=k, embargo=embargo)
    sel = max(names, key=lambda nm: sharpe(arrays[nm]))
    r = arrays[sel]
    skew, kurt = skewed_kurtosis(r)
    path_srs = [sharpe(v) for v in res['paths'].values() if np.isfinite(sharpe(v))]
    sr_var = float(np.var(path_srs, ddof=1)) if len(path_srs) > 1 else 1.0 / max(r.size, 2)
    approx_sr_var = len(path_srs) <= 1
    dsr = None
    if n_trials is not None and int(n_trials) >= 1:
        dsr = deflated_sharpe(sharpe(r), sr_var, int(n_trials), skew, kurt, r.size)
    cl = cluster if cluster is not None else np.arange(r.size)
    ct = clustered_t(r, cl)
    ci = block_bootstrap_ci(r, block=10, seed=seed)
    reasons = []
    if n_trials is None or int(n_trials) < 1:
        reasons.append('n_trials 未显式记账，无法计算 DSR')
    if not (res['pbo'] < pbo_max):
        reasons.append('PBO=%.3f >= %.3f' % (res['pbo'], pbo_max))
    if dsr is None or dsr < dsr_min:
        reasons.append('DSR=%s < %.3f' % ('NA' if dsr is None else '%.3f' % dsr, dsr_min))
    if not np.isfinite(ct) or ct <= 1.96:
        reasons.append('按簇 t=%.3f <= 1.96' % ct)
    return {
        'selected': sel,
        'n_trials': n_trials,
        'sharpe_observed': sharpe(r),
        'sr_variance': sr_var,
        'approx_sr_variance': approx_sr_var,
        'skew': skew, 'kurtosis': kurt, 'n_obs': int(r.size),
        'pbo': res['pbo'], 'n_combos': res['n_combos'],
        'dsr': dsr, 'clustered_t': ct,
        'bootstrap_ci': ci,
        'cost_bp': cost_bp,
        'gate': 'PASS' if not reasons else 'FAIL',
        'reasons': reasons,
        'per_strategy_sharpe': {nm: sharpe(arrays[nm]) for nm in names},
    }


def load_csv(path: str) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """读取长表 date,strategy,ret，返回按日期对齐的序列与日期标签。"""
    dates, strat = set(), set()
    raw = {}
    with io.open(path, encoding='utf-8') as f:
        for row in csv.DictReader(f):
            d = row['date'].strip()
            s = row['strategy'].strip()
            dates.add(d)
            strat.add(s)
            raw[(d, s)] = float(row['ret'])
    ds = sorted(dates)
    ss = sorted(strat)
    series = {s: np.array([raw.get((d, s), np.nan) for d in ds]) for s in ss}
    valid = np.all([np.isfinite(v) for v in series.values()], axis=0)
    return {s: v[valid] for s, v in series.items()}, np.array([d for d in ds])[valid]


def self_test() -> dict:
    """合成对照：真信号族应过门，纯噪声族应因 n_trials 缺省或 PBO 失败。"""
    rng = np.random.default_rng(20261225)
    n = 1008
    base = rng.normal(0.0, 0.01, n)
    good = {
        's1': base + 0.0018,
        's2': base * 0.9 + 0.0012,
        's3': base * 1.1 + 0.0006,
    }
    noise = {('n%d' % i): rng.normal(0.0, 0.01, n) for i in range(5)}
    out = {
        'no_n_trials': evaluate(good, n_trials=None),
        'good_with_n': evaluate(good, n_trials=17),
        'noise_with_n': evaluate(noise, n_trials=17),
    }
    assert out['no_n_trials']['gate'] == 'FAIL'
    assert out['no_n_trials']['dsr'] is None
    assert out['good_with_n']['dsr'] is not None
    assert out['good_with_n']['gate'] == 'PASS'
    assert out['noise_with_n']['gate'] == 'FAIL'
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description='CPCV/PBO/DSR 统计可信度门控')
    ap.add_argument('--csv', help='长表 CSV：date,strategy,ret')
    ap.add_argument('--n-trials', type=int, default=None, help='显式试验次数 N（必填才可过门）')
    ap.add_argument('--n-groups', type=int, default=8)
    ap.add_argument('--k', type=int, default=2)
    ap.add_argument('--embargo', type=int, default=5)
    ap.add_argument('--cost-bp', type=float, default=0.0)
    ap.add_argument('--out', help='报告 JSON 输出路径')
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()

    if args.self_test:
        rep = self_test()
    else:
        if not args.csv:
            ap.error('需要 --csv 或 --self-test')
        series, dates = load_csv(args.csv)
        rep = evaluate(series, n_trials=args.n_trials,
                       n_groups=args.n_groups, k=args.k,
                       embargo=args.embargo, cost_bp=args.cost_bp,
                       cluster=dates)
    txt = json.dumps(rep, ensure_ascii=False, indent=2, sort_keys=True)
    if args.out:
        with io.open(args.out, 'w', encoding='utf-8', newline='\n') as f:
            f.write(txt + '\n')
    print(txt)
    return 0


if __name__ == '__main__':
    sys.exit(main())
