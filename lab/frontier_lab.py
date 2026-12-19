# coding=utf-8
"""v1.3 执行前沿实验台：命题 14 阈值恒等式、v1.2 数据核算与合成市场仿真。

说明：
- 真实数据部分只重读 `research/v26/execution_frontier.json`，是对既有 v1.2 结果的会计重写，不是新的经验检验。
- 合成部分用可复现的随机路径演示命题 14 的边界解与内点解条件，不构成对真实市场的证据。
"""
from __future__ import print_function

import io
import json
import os

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
FRONTIER = os.path.join(BASE, 'research', 'v26', 'execution_frontier.json')
OUT_DIR = os.path.join(BASE, 'research', 'v27')
OUT = os.path.join(OUT_DIR, 'simulation_lab.json')
COST = 0.0010  # 10bp 总成本，按目标名义本金计，decimal
Q_GRID = [0.0, 0.0005, 0.0010, 0.0015, 0.0020, 0.0025, 0.0030,
          0.0040, 0.0050, 0.0060, 0.0080, 0.0100, 0.0150, 0.0200]


def _r(x, nd=6):
    if x is None:
        return None
    return round(float(x), nd)


def evaluate_paths(r, dip, qs=None, c=COST):
    """给定路径的毛收益 r（decimal）与最大下探深度 dip（decimal），计算前沿。

    返回 (mu, rows)；q 为相对开盘价的折价（decimal）。q=0 视为按开盘价保证成交，
    q>0 视为仅当 dip>=q 时成交、成交价为开盘价的 (1-q) 倍。
    """
    if qs is None:
        qs = Q_GRID
    r = np.asarray(r, float)
    dip = np.asarray(dip, float)
    w0 = r - c
    mu = float(w0.mean())
    rows = []
    for q in qs:
        if q <= 0.0:
            f = np.ones(len(r), dtype=bool)
            w = w0
            m = mu
            cond = mu
            p = 1.0
            s = 0.0
            u = mu
            sstar = None
            gap = None
            err = 0.0
        else:
            f = dip >= q
            p = float(f.mean())
            w = (1.0 + r) / (1.0 - q) - 1.0 - c
            m = float(w.mean())
            if p > 0:
                cond = float(w[f].mean())
                s = cond - m
                u = p * cond
                sstar = mu / p - m
                gap = s - sstar
                err = abs((u - mu) - p * gap)
            else:
                cond = None
                s = None
                u = 0.0
                sstar = None
                gap = None
                err = 0.0
        rows.append({
            'q_pct': _r(q * 100.0, 3),
            'fill_rate_pct': _r(p * 100.0, 2),
            'conditional_net_pct': _r(None if cond is None else cond * 100.0, 4),
            'unconditional_hypothetical_net_pct': _r(m * 100.0, 4),
            'selection_term_pct': _r(None if s is None else s * 100.0, 4),
            'threshold_s_star_pct': _r(None if sstar is None else sstar * 100.0, 4),
            'threshold_gap_pct': _r(None if gap is None else gap * 100.0, 4),
            'expected_net_pct': _r(u * 100.0, 4),
            'U_minus_U0_pct': _r((u - mu) * 100.0, 4),
            'identity_error': err,
        })
    return mu, rows


def real_data_accounting():
    d = json.load(io.open(FRONTIER, encoding='utf-8'))
    fb = d['H11_selection_and_H12_frontier']['frontier_by_h']
    base = fb['0.00']
    mu = base['trade_conditional_net_pct'] / 100.0
    base_portfolio = base['portfolio_daily']['mean_pct']
    rows = []
    identity_max = 0.0
    sign_match = 0
    n_sign = 0
    for key in sorted(fb.keys(), key=lambda x: float(x)):
        h = float(key)
        v = fb[key]
        q = -h / 100.0
        p = v['fill_rate_pct'] / 100.0
        s = v['selection_term_pct'] / 100.0
        m = v['trade_unconditional_hypothetical_net_pct'] / 100.0
        cond = v['trade_conditional_net_pct'] / 100.0
        u = p * cond
        if q > 0 and p > 0:
            sstar = mu / p - m
            gap = s - sstar
            pred = p * gap
            err = abs((u - mu) - pred)
            identity_max = max(identity_max, err)
            actual_port_diff = v['portfolio_daily']['mean_pct'] - base_portfolio
            pred_sign = np.sign(pred)
            actual_sign = np.sign(actual_port_diff)
            if pred_sign == actual_sign:
                sign_match += 1
            n_sign += 1
        else:
            sstar = None
            gap = None
            pred = 0.0
            err = 0.0
            actual_port_diff = 0.0
        rows.append({
            'h_pct': h,
            'q_pct': _r(q * 100.0, 2),
            'fill_rate_pct': _r(p * 100.0, 2),
            'selection_term_pct': _r(s * 100.0, 4),
            'unconditional_net_pct': _r(m * 100.0, 4),
            'threshold_s_star_pct': _r(None if sstar is None else sstar * 100.0, 4),
            'threshold_gap_pct': _r(None if gap is None else gap * 100.0, 4),
            'predicted_trade_U_minus_U0_pct': _r(pred * 100.0, 4),
            'actual_trade_U_minus_U0_pct': _r((u - mu) * 100.0, 4),
            'actual_portfolio_diff_vs_h0_pct': _r(actual_port_diff, 4),
            'identity_error': err,
        })
    return {
        'source': 'research/v26/execution_frontier.json',
        'mu_trade_pct': _r(mu * 100.0, 4),
        'cost_bp': COST * 10000.0,
        'identity_max_abs_error_decimal': identity_max,
        'identity_precision_note': '源 JSON 的百分比字段保留 4 位小数，重写恒等式的最大误差 6.5e-6（decimal）来自这一舍入，不是模型误差。',
        'sign_agreement_with_portfolio_diff': '%d/%d' % (sign_match, n_sign),
        'note': '这是对既有 v1.2 分钟路径结果的会计重写；交易层期望差与组合日均差存在权重和入选只数差异，只比较符号。',
        'rows': rows,
    }


def _simulate(pi0, dip_median_pct, dip_sigma_log, mean_non_pct, mean_dip_pct,
              sigma_r_pct, n_paths, seed):
    rng = np.random.default_rng(seed)
    non = rng.random(n_paths) < pi0
    z = rng.standard_normal(n_paths)
    dip = np.where(
        non,
        0.0,
        np.exp(np.log(dip_median_pct / 100.0) + dip_sigma_log * z),
    )
    r = np.where(
        non,
        mean_non_pct / 100.0,
        mean_dip_pct / 100.0,
    ) + (sigma_r_pct / 100.0) * rng.standard_normal(n_paths)
    return r, dip


def run_regime(name, params, n_paths=200000, seed=20261220):
    r, dip = _simulate(n_paths=n_paths, seed=seed, **params)
    mu, rows = evaluate_paths(r, dip)
    best = max(rows, key=lambda x: x['expected_net_pct'])
    qbest = best['q_pct']
    if abs(qbest) < 1e-12:
        kind = 'boundary_q0'
    elif abs(qbest - rows[-1]['q_pct']) < 1e-12:
        kind = 'upper_boundary'
    else:
        kind = 'interior'
    errs = [x['identity_error'] for x in rows if x['threshold_gap_pct'] is not None]
    return {
        'name': name,
        'params': params,
        'n_paths': n_paths,
        'seed': seed,
        'mu_trade_pct': _r(mu * 100.0, 4),
        'best_q_pct': qbest,
        'best_classification': kind,
        'U0_pct': _r(rows[0]['expected_net_pct'], 4),
        'U_best_pct': _r(best['expected_net_pct'], 4),
        'best_fill_rate_pct': best['fill_rate_pct'],
        'identity_max_abs_error_decimal': max(errs) if errs else 0.0,
        'grid': rows,
    }


def main():
    real = real_data_accounting()

    detailed_params = {
        'negative_selection_boundary': dict(
            pi0=0.24, dip_median_pct=0.86, dip_sigma_log=1.36,
            mean_non_pct=1.50, mean_dip_pct=0.30, sigma_r_pct=0.40),
        'near_full_liquidity_interior': dict(
            pi0=0.005, dip_median_pct=2.00, dip_sigma_log=0.90,
            mean_non_pct=0.80, mean_dip_pct=0.80, sigma_r_pct=0.40),
        'positive_selection_interior': dict(
            pi0=0.05, dip_median_pct=1.00, dip_sigma_log=1.00,
            mean_non_pct=0.30, mean_dip_pct=1.30, sigma_r_pct=0.40),
        'deep_dip_recovery_upper_boundary': dict(
            pi0=0.24, dip_median_pct=0.86, dip_sigma_log=1.36,
            mean_non_pct=1.00, mean_dip_pct=0.20, sigma_r_pct=0.40),
    }
    detailed = []
    for i, (name, params) in enumerate(detailed_params.items()):
        detailed.append(run_regime(name, params, n_paths=200000, seed=20261220 + i))

    # 二维机制图：非下探概率 pi0 × 下探组收益差（百分点）
    regime_map = []
    for pi0 in [0.005, 0.02, 0.05, 0.10, 0.24]:
        for delta in [-1.0, 0.0, 1.0]:
            params = dict(
                pi0=pi0, dip_median_pct=1.00, dip_sigma_log=1.10,
                mean_non_pct=0.80, mean_dip_pct=0.80 + delta,
                sigma_r_pct=0.40)
            res = run_regime('map_pi0_%s_delta_%+.1f' % (pi0, delta),
                             params, n_paths=120000, seed=20261220)
            regime_map.append({
                'pi0': pi0, 'dip_return_delta_pp': delta,
                'best_q_pct': res['best_q_pct'],
                'best_classification': res['best_classification'],
                'mu_trade_pct': res['mu_trade_pct'],
                'U0_pct': res['U0_pct'],
                'U_best_pct': res['U_best_pct'],
                'identity_max_abs_error_decimal': res['identity_max_abs_error_decimal'],
            })

    all_errs = [real['identity_max_abs_error_decimal']]
    synthetic_errs = [x['identity_max_abs_error_decimal'] for x in detailed]
    synthetic_errs += [x['identity_max_abs_error_decimal'] for x in regime_map]
    all_errs += synthetic_errs

    out = {
        'version': 'v1.3-lab',
        'purpose': '命题 14 执行前沿边界判据的数值验证与合成机制图；非新经验检验，不构成收益证据。',
        'proposition': {
            'name': '命题 14（执行前沿的边界判据）',
            'notation': 'q=-h>=0；p(q)=成交概率；m(q)=E[W*(q)]；s(q)=E[W*(q)|F=1]-m(q)；mu=E[W(0)]',
            'identity': 'U(q)-U(0) = p(q) * [s(q) - s*(q)], 其中 s*(q) = mu/p(q) - m(q)',
            'threshold': 'q>0 优于 q=0 当且仅当 s(q) > s*(q)',
            'corollary': 'm(q) = [mu + (1+c)q]/(1-q)，故 s*(q) = mu/p(q) - [mu+(1+c)q]/(1-q)',
        },
        'real_data_accounting_check': real,
        'synthetic_regimes': detailed,
        'synthetic_regime_map': regime_map,
        'max_identity_abs_error_decimal_all': max(all_errs),
        'synthetic_max_identity_abs_error_decimal': max(synthetic_errs),
        'boundary_note': '合成实验只使用假设参数与随机路径，用来演示恒等式与解的形态；不说明真实市场处于哪一参数区。真实数据部分只是对 v1.2 既有结果重写。',
    }
    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(out, ensure_ascii=False, indent=2))

    print(json.dumps({
        'real_sign_agreement': real['sign_agreement_with_portfolio_diff'],
        'real_identity_error': real['identity_max_abs_error_decimal'],
        'real_h_minus_0.1': [r for r in real['rows'] if abs(r['h_pct'] + 0.1) < 1e-9],
        'synthetic_summary': [{
            'name': x['name'], 'best_q_pct': x['best_q_pct'],
            'class': x['best_classification'], 'U0': x['U0_pct'],
            'Ubest': x['U_best_pct'], 'err': x['identity_max_abs_error_decimal']}
            for x in detailed],
        'regime_map': [{'pi0': x['pi0'], 'delta': x['dip_return_delta_pp'],
                        'q': x['best_q_pct'], 'cls': x['best_classification']}
                       for x in regime_map],
    }, ensure_ascii=False, indent=2))
    print('wrote', OUT)


if __name__ == '__main__':
    main()