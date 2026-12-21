# -*- coding: utf-8 -*-
"""v1.6 影子检验分析器（预注册主终点 + 次要点）。

依据：
  research/v30/PREREGISTRATION_v1_6.md
  research/v30/AMENDMENT_01_20261221.md

设计原则：
  1. 未达到预注册样本门槛前，默认不计算主终点（防止提前窥视）；调试/监控必须显式加
     --interim，输出中 confirmatory=false，不得作为确认性证据引用。
  2. 主终点只使用 daily.csv 中 status=valid 的交易日，按日期排序，取固定窗口：
     40 个有效交易日；若 40 日累计候选券日（n_pool 之和）< 600，则按预注册 §1 顺延至
     候选券日达到 600 为止（不因结果好坏调整窗口）。若存在多采的 valid 行，截断到窗口。
  3. 成本基准 10bp 双边（=0.10 个百分点），并用 gross_pct 推导 5bp / 15bp 敏感性。
  4. 只用标准库；分析输出不含账户、密钥、真实 UUID、本机路径等敏感字段。
"""
from __future__ import print_function, absolute_import, unicode_literals

import argparse
import csv
import datetime as _dt
import io
import json
import math
import os
import random
import sys

ANALYZER_VERSION = 'shadow_v16_analyze.py v1.0 (2026-12-21)'
PREREG_SHA256 = 'cc75c31f2e83e2297676ceb2de84f34624f7c08d4f2933d99fb45880ade96eab'
AMENDMENT_SHA256 = 'd97a0c65d5a9763c9dce8e9ab9c68d1ef3fe4cce1da8db7e7f021831a9f02f63'

TARGET_VALID_DAYS = 40
TARGET_CANDIDATE_BOND_DAYS = 600
MIN_CONFIRMATORY_TRADES = 200
NON_INFERIORITY_MARGIN_PP = -0.01      # 百分点/日
MDD_WORSEN_LIMIT_PP = 20.0             # 百分点
BOOTSTRAP_DRAWS = 2000
BOOTSTRAP_SEED = 20261220
COST_BASE_BPS = 10
COST_SENSITIVITY_BPS = (5, 10, 15)
ANNUALIZATION_DAYS = 242
VARIANTS = ('v0', 'v1', 'v2', 'v3')
DISPLAY = {'v0': 'V0', 'v1': 'V1', 'v2': 'V2', 'v3': 'V3'}


# ------------------------------------------------------------------ numeric helpers
def _num(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
        return float(value)
    s = str(value).strip().replace(',', '')
    if not s:
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return v


def _mean(xs):
    return sum(xs) / float(len(xs)) if xs else None


def _sd(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / float(n)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / float(n - 1))


# ------------------------------------------------------------------ Student t (stdlib)
def _betacf(a, b, x):
    maxit, eps, fpmin = 200, 3.0e-14, 1.0e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def _betai(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def t_two_sided_p(t, df):
    if t is None or df is None or df <= 0:
        return None
    return _betai(df / 2.0, 0.5, df / (df + t * t))


def t_critical_95(df):
    """双侧 95% 的 t 临界值（二分求解），避免依赖 scipy。"""
    if df <= 0:
        return None
    lo, hi = 0.0, 1000.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        p = t_two_sided_p(mid, df)
        if p is not None and p > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _sample_stats(xs):
    """单样本/配对差分的均值、标准差、t、双侧 p、t 95% CI。"""
    xs = [float(x) for x in xs if x is not None]
    out = {'n': len(xs), 'mean': None, 'sd': None, 't': None, 'p_two_sided': None,
           'ci95_t_low': None, 'ci95_t_high': None}
    if not xs:
        return out
    m = _mean(xs)
    sd = _sd(xs)
    out['mean'] = m
    out['sd'] = sd
    if len(xs) >= 2 and sd is not None and sd > 0:
        t = m / (sd / math.sqrt(len(xs)))
        out['t'] = t
        out['p_two_sided'] = t_two_sided_p(t, len(xs) - 1)
        tc = t_critical_95(len(xs) - 1)
        if tc is not None:
            half = tc * sd / math.sqrt(len(xs))
            out['ci95_t_low'] = m - half
            out['ci95_t_high'] = m + half
    return out


def _quantile(sorted_vals, q):
    if not sorted_vals:
        return None
    n = len(sorted_vals)
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _bootstrap_ci_matrix(series_by_name, draws, seed):
    """配对日聚类 bootstrap：同一次重采样索引同时用于所有变体差分。"""
    names = list(series_by_name.keys())
    if not names:
        return {}
    n = len(series_by_name[names[0]])
    if n == 0 or any(len(series_by_name[k]) != n for k in names):
        return {}
    rng = random.Random(int(seed))
    means = {k: [] for k in names}
    for _ in range(int(draws)):
        idx = [rng.randrange(n) for _ in range(n)]
        for k in names:
            vals = series_by_name[k]
            means[k].append(sum(vals[i] for i in idx) / float(n))
    out = {}
    for k in names:
        arr = sorted(means[k])
        out[k] = {
            'bootstrap_draws': int(draws),
            'bootstrap_seed': int(seed),
            'ci95_low': _quantile(arr, 0.025),
            'ci95_high': _quantile(arr, 0.975),
            'bootstrap_mean': _mean(arr),
            'bootstrap_sd': _sd(arr),
        }
    return out


# ------------------------------------------------------------------ metrics
def _max_drawdown_pct(rets_pct):
    eq = 1.0
    peak = 1.0
    mdd = 0.0
    for r in rets_pct:
        eq *= (1.0 + r / 100.0)
        if eq > peak:
            peak = eq
        dd = (eq / peak - 1.0) * 100.0
        if dd < mdd:
            mdd = dd
    return mdd


def _cumulative_return_pct(rets_pct):
    eq = 1.0
    for r in rets_pct:
        eq *= (1.0 + r / 100.0)
    return (eq - 1.0) * 100.0


def _sharpe(rets_pct):
    n = len(rets_pct)
    if n < 2:
        return None
    sd = _sd(rets_pct)
    if not sd or sd <= 0:
        return None
    return (_mean(rets_pct) / sd) * math.sqrt(ANNUALIZATION_DAYS)


def _variant_metrics(rows, key):
    """rows 是窗口内的 valid 行（已按日期排序）。"""
    gross = [_num(r.get('gross_%s_pct' % key)) for r in rows]
    net = [_num(r.get('net_%s_pct' % key)) for r in rows]
    picks = [_num(r.get('n_picks_%s' % key)) for r in rows]
    if any(v is None for v in gross) or any(v is None for v in net):
        return None
    net = [float(v) for v in net]
    gross = [float(v) for v in gross]
    picks_n = int(sum(v for v in picks if v is not None))
    st = _sample_stats(net)
    out = {
        'n_days': len(rows),
        'n_trades_proxy': picks_n,
        'mean_gross_pct': _mean(gross),
        'mean_net_pct': _mean(net),
        'median_net_pct': sorted(net)[len(net) // 2] if len(net) % 2 else
        (sorted(net)[len(net) // 2 - 1] + sorted(net)[len(net) // 2]) / 2.0 if net else None,
        'std_net_pct': _sd(net),
        't_stat': st['t'],
        'p_two_sided': st['p_two_sided'],
        'ci95_t_low': st['ci95_t_low'],
        'ci95_t_high': st['ci95_t_high'],
        'sharpe_annualized': _sharpe(net),
        'win_rate_daily': (sum(1 for x in net if x > 0) / float(len(net))) if net else None,
        'cumulative_return_pct': _cumulative_return_pct(net),
        'max_drawdown_pct': _max_drawdown_pct(net),
        'net_pct_by_cost_bps': {},
    }
    for bps in COST_SENSITIVITY_BPS:
        # 10bp 双边 = 0.10 个百分点；gross 为未扣成本收益（百分点）
        vals = [g - bps * 0.01 for g in gross]
        out['net_pct_by_cost_bps'][str(bps)] = _mean(vals)
    return out


def _read_daily(path):
    if not os.path.exists(path):
        raise RuntimeError('daily.csv 不存在：%s' % path)
    with io.open(path, 'r', encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def _read_json(path):
    with io.open(path, 'r', encoding='utf-8') as fh:
        return json.load(fh)


def _raw_secondary(window_rows, raw_dir):
    """从 raw 逐券记录汇总描述性指标；raw 缺失只记录，不改变主终点。"""
    out = {
        'raw_missing_dates': [],
        'raw_loaded_days': 0,
        'fill_rate_prod': None,
        'prod_orders_total': 0,
        'prod_filled_total': 0,
        'prod_match_rate': None,
        'audit_mismatch_dates': [],
        'unfilled_orders': 0,
        'unfilled_opportunity_cost_mean_pct': None,
        'unfilled_opportunity_cost_median_pct': None,
        'unfilled_positive_rate': None,
        'pick_win_rate': {},
        'pick_mean_net_pct': {},
        'v2_trigger_n': 0,
        'v2_trigger_rate': None,
        'v2_trigger_open_to_0931_mean_pct': None,
        'definitions': {
            'fill_rate_prod': 'sum(prod_n_filled)/sum(prod_n_orders) on valid window days',
            'unfilled_opportunity_cost':
                '(p_1030/limit - 1)*100 for production orders without a same-day auction trade; '
                'positive = 10:30 price above limit (missed upside), negative = avoided loss',
            'v2_trigger_open_to_0931_mean_pct':
                'mean (p_0931/open_0925 - 1)*100 for V2 picks actually exited at 09:31; '
                'shadow proxy, not broker execution slippage',
        },
    }
    orders_total = filled_total = 0
    match_n = match_ok = 0
    unfilled_vals = []
    pick_win = {k: [0, 0] for k in VARIANTS}   # wins, total
    pick_net = {k: [] for k in VARIANTS}
    v2_trig_vals = []
    v2_picks_total = 0
    for row in window_rows:
        day = str(row.get('date') or '')
        raw_path = os.path.join(raw_dir, '%s.json' % day)
        if not os.path.isfile(raw_path):
            out['raw_missing_dates'].append(day)
            continue
        try:
            raw = _read_json(raw_path)
        except Exception:
            out['raw_missing_dates'].append(day)
            continue
        out['raw_loaded_days'] += 1
        # 生产委托/成交率与一致性
        n_ord = _num(row.get('prod_n_orders'))
        n_fill = _num(row.get('prod_n_filled'))
        if n_ord is not None and n_fill is not None:
            orders_total += int(n_ord)
            filled_total += int(n_fill)
        pm = _num(row.get('prod_match_v0'))
        if pm is not None:
            match_n += 1
            if int(pm) == 1:
                match_ok += 1
        computed = raw.get('computed') or {}
        if computed.get('prod_match_v0') is False or pm == 0:
            out['audit_mismatch_dates'].append(day)
        # 未成交订单 10:30 前向机会成本
        auction = raw.get('auction') or {}
        orders = auction.get('orders') or {}
        trades = raw.get('trades_auction_today') or []
        filled_syms = set(str(t.get('symbol')) for t in trades if isinstance(t, dict))
        prices = raw.get('prices') or {}
        for sym, o in orders.items():
            if sym in filled_syms:
                continue
            if not isinstance(o, dict):
                continue
            limit = _num(o.get('limit'))
            p1030 = _num((prices.get(sym) or {}).get('p_1030'))
            if limit and limit > 0 and p1030 and p1030 > 0:
                unfilled_vals.append((p1030 / limit - 1.0) * 100.0)
        # 逐券胜率/均值
        for key in VARIANTS:
            ev = computed.get(key) or {}
            for pk in (ev.get('picks') or []):
                if not isinstance(pk, dict):
                    continue
                npct = _num(pk.get('net_pct'))
                if npct is None:
                    continue
                pick_net[key].append(npct)
                pick_win[key][1] += 1
                if npct > 0:
                    pick_win[key][0] += 1
                if key == 'v2':
                    v2_picks_total += 1
                    if pk.get('exit_rule') != '10:30':
                        out['v2_trigger_n'] += 1
                        op = _num(pk.get('entry_px'))
                        ex = _num(pk.get('exit_px'))
                        if op and op > 0 and ex and ex > 0:
                            v2_trig_vals.append((ex / op - 1.0) * 100.0)
    if orders_total > 0:
        out['prod_orders_total'] = orders_total
        out['prod_filled_total'] = filled_total
        out['fill_rate_prod'] = filled_total / float(orders_total)
    if match_n > 0:
        out['prod_match_rate'] = match_ok / float(match_n)
    out['unfilled_orders'] = len(unfilled_vals)
    if unfilled_vals:
        out['unfilled_opportunity_cost_mean_pct'] = _mean(unfilled_vals)
        out['unfilled_opportunity_cost_median_pct'] = sorted(unfilled_vals)[len(unfilled_vals) // 2]
        out['unfilled_positive_rate'] = sum(1 for x in unfilled_vals if x > 0) / float(len(unfilled_vals))
    for key in VARIANTS:
        wins, total = pick_win[key]
        out['pick_win_rate'][DISPLAY[key]] = (wins / float(total)) if total else None
        out['pick_mean_net_pct'][DISPLAY[key]] = _mean(pick_net[key])
    if v2_picks_total > 0:
        out['v2_trigger_rate'] = out['v2_trigger_n'] / float(v2_picks_total)
    if v2_trig_vals:
        out['v2_trigger_open_to_0931_mean_pct'] = _mean(v2_trig_vals)
    return out


def _window(valid_rows):
    """按预注册 §1 + 修正案 01 构造固定窗口。"""
    if not valid_rows:
        return [], 'no_valid_days'
    # 至少 40 个有效交易日；若 40 日累计候选券日仍不足 600，继续按日期纳入后续有效日
    window = list(valid_rows[:TARGET_VALID_DAYS])
    pool_sum = sum(int(_num(r.get('n_pool')) or 0) for r in window)
    reason = '40_valid_days'
    if len(valid_rows) >= TARGET_VALID_DAYS and pool_sum < TARGET_CANDIDATE_BOND_DAYS:
        idx = TARGET_VALID_DAYS
        while idx < len(valid_rows) and pool_sum < TARGET_CANDIDATE_BOND_DAYS:
            window.append(valid_rows[idx])
            pool_sum += int(_num(valid_rows[idx].get('n_pool')) or 0)
            idx += 1
        reason = ('extended_for_candidate_bond_days'
                  if pool_sum >= TARGET_CANDIDATE_BOND_DAYS else 'awaiting_candidate_bond_days')
    elif len(valid_rows) < TARGET_VALID_DAYS:
        reason = 'awaiting_valid_days'
    return window, reason


def analyze(daily_path, raw_dir=None, bootstrap_draws=BOOTSTRAP_DRAWS,
            bootstrap_seed=BOOTSTRAP_SEED, interim=False, as_of=None):
    rows = _read_daily(daily_path)
    rows.sort(key=lambda r: str(r.get('date') or ''))
    if as_of:
        rows = [r for r in rows if str(r.get('date') or '') <= str(as_of)]
    if raw_dir is None:
        raw_dir = os.path.join(os.path.dirname(os.path.abspath(daily_path)), 'raw')

    invalid = []
    valid_all = []
    for r in rows:
        status = str(r.get('status') or '').strip().lower()
        if status == 'valid':
            valid_all.append(r)
        else:
            invalid.append({
                'date': str(r.get('date') or ''),
                'status': status or 'unknown',
                'invalid_reason': str(r.get('invalid_reason') or ''),
            })

    window, window_reason = _window(valid_all)
    valid_days = len(window)
    candidate_bond_days = int(sum(int(_num(r.get('n_pool')) or 0) for r in window))
    sample_ready = (valid_days >= TARGET_VALID_DAYS
                    and candidate_bond_days >= TARGET_CANDIDATE_BOND_DAYS)
    extra_valid_after_window = max(0, len(valid_all) - len(window)) if sample_ready else 0

    base = {
        'analyzer': ANALYZER_VERSION,
        'protocol': 'research/v30/PREREGISTRATION_v1_6.md',
        'amendment': 'research/v30/AMENDMENT_01_20261221.md',
        'protocol_sha256': PREREG_SHA256,
        'amendment_sha256': AMENDMENT_SHA256,
        'generated_at': _dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'as_of': as_of or '',
        'cost_base_bps': COST_BASE_BPS,
        'cost_sensitivity_bps': list(COST_SENSITIVITY_BPS),
        'bootstrap_draws': int(bootstrap_draws),
        'bootstrap_seed': int(bootstrap_seed),
        'targets': {
            'valid_days': TARGET_VALID_DAYS,
            'candidate_bond_days': TARGET_CANDIDATE_BOND_DAYS,
            'confirmatory_trades_proxy': MIN_CONFIRMATORY_TRADES,
        },
        'window': {
            'valid_days': valid_days,
            'candidate_bond_days': candidate_bond_days,
            'reason': window_reason,
            'first_date': str(window[0].get('date')) if window else '',
            'last_date': str(window[-1].get('date')) if window else '',
            'extra_valid_after_window_ignored': extra_valid_after_window,
            'sample_ready': sample_ready,
        },
        'invalid_days': invalid,
        'n_invalid_days': len(invalid),
    }

    if not sample_ready and not interim:
        base.update({
            'status': 'incomplete',
            'confirmatory': False,
            'note': ('预注册观察窗尚未完成：需 40 个有效交易日且候选券日 >= 600。'
                     '为避免提前窥视，默认不计算主终点；调试请加 --interim（结果不得作确认性引用）。'),
            'variants': None,
            'relative_to_v0': None,
            'verdicts': None,
            'secondary': None,
        })
        return base

    if not window:
        base.update({
            'status': 'interim' if interim else 'no_valid_days',
            'confirmatory': False,
            'note': '窗口内没有 status=valid 的交易日，无法计算任何主终点。',
            'variants': None,
            'relative_to_v0': None,
            'verdicts': None,
            'secondary': None,
        })
        return base

    # 主终点：各变体绝对指标
    variants = {}
    data_errors = []
    for key in VARIANTS:
        vm = _variant_metrics(window, key)
        if vm is None:
            data_errors.append('valid 行缺少 %s 的 gross/net 字段或 picks 字段格式异常' % DISPLAY[key])
        else:
            variants[DISPLAY[key]] = vm
    if data_errors:
        base.update({
            'status': 'data_error',
            'confirmatory': False,
            'errors': data_errors,
            'variants': None,
            'relative_to_v0': None,
            'verdicts': None,
            'secondary': None,
        })
        return base

    # 主终点：相对 V0 逐日净收益差（百分点）
    net0 = [_num(r.get('net_v0_pct')) for r in window]
    deltas = {}
    for key in ('v1', 'v2', 'v3'):
        netv = [_num(r.get('net_%s_pct' % key)) for r in window]
        deltas[DISPLAY[key]] = [a - b for a, b in zip(netv, net0)]
    boot = _bootstrap_ci_matrix(deltas, bootstrap_draws, bootstrap_seed)

    rel = {}
    for key in ('V1', 'V2', 'V3'):
        st = _sample_stats(deltas[key])
        b = boot.get(key) or {}
        rel[key] = {
            'delta_net_pct_mean': st['mean'],
            'delta_net_pct_sd': st['sd'],
            'paired_t': st['t'],
            'paired_p_two_sided': st['p_two_sided'],
            'ci95_t_low': st['ci95_t_low'],
            'ci95_t_high': st['ci95_t_high'],
            'ci95_bootstrap_low': b.get('ci95_low'),
            'ci95_bootstrap_high': b.get('ci95_high'),
            'bootstrap_draws': b.get('bootstrap_draws', int(bootstrap_draws)),
            'bootstrap_seed': b.get('bootstrap_seed', int(bootstrap_seed)),
            'bootstrap_mean': b.get('bootstrap_mean'),
            'n_days': st['n'],
            'n_days_positive': sum(1 for x in deltas[key] if x > 0),
            'n_days_negative': sum(1 for x in deltas[key] if x < 0),
            'definition': 'daily (net_variant_pct - net_v0_pct), percentage points per day',
        }

    mdd0 = variants['V0']['max_drawdown_pct']
    verdicts = {}
    for key in ('V1', 'V2'):
        r = rel[key]
        v = variants[key]
        ci_low = r['ci95_bootstrap_low']
        ci_high = r['ci95_bootstrap_high']
        mean_d = r['delta_net_pct_mean']
        sig_neg = (mean_d is not None and mean_d < 0
                   and r['paired_p_two_sided'] is not None
                   and r['paired_p_two_sided'] < 0.05)
        non_inferior = (ci_low is not None and ci_low > NON_INFERIORITY_MARGIN_PP
                        and not sig_neg)
        mdd_not_worse = (mdd0 is not None and v['max_drawdown_pct'] is not None
                         and (v['max_drawdown_pct'] - mdd0) >= -MDD_WORSEN_LIMIT_PP)
        mdd_improved = (mdd0 is not None and v['max_drawdown_pct'] is not None
                        and v['max_drawdown_pct'] > mdd0)
        trades_ok = v['n_trades_proxy'] >= MIN_CONFIRMATORY_TRADES
        confirmatory_pass = bool(
            sample_ready and ci_low is not None and ci_low > 0
            and valid_days >= TARGET_VALID_DAYS and trades_ok
            and mdd_not_worse and (mdd_improved if key == 'V2' else True)
        )
        verdicts[key] = {
            'non_inferiority_margin_pp': NON_INFERIORITY_MARGIN_PP,
            'point_estimate_significantly_negative': bool(sig_neg),
            'non_inferiority_pass': bool(non_inferior),
            'ci95_low_gt_zero': bool(ci_low is not None and ci_low > 0),
            'valid_days_ok': bool(valid_days >= TARGET_VALID_DAYS),
            'trades_proxy_ok': bool(trades_ok),
            'trades_proxy_n': v['n_trades_proxy'],
            'max_drawdown_not_worse_than_20pp': bool(mdd_not_worse),
            'max_drawdown_improved_required': bool(key == 'V2'),
            'max_drawdown_improved': bool(mdd_improved),
            'confirmatory_pass': confirmatory_pass,
            'requires_production_review': True,
            'note': ('确认性通过仅表示达到预注册统计门槛，不自动切换生产；'
                     '生产切换须另行审查。'),
        }
    r3 = rel['V3']
    lo3, hi3 = r3['ci95_bootstrap_low'], r3['ci95_bootstrap_high']
    verdicts['V3'] = {
        'diagnostic_only': True,
        'eligible_for_production': False,
        'scope_split_unresolved': bool(lo3 is not None and hi3 is not None
                                       and lo3 <= 0.0 <= hi3),
        'note': ('V3 为诊断项；若相对 V0 的 95% CI 跨零，记为口径分裂未解决；'
                 '无论结果如何不得据此切换生产。'),
    }

    secondary = _raw_secondary(window, raw_dir)
    # 用 daily 行补充成交率（即使 raw 缺失）
    if secondary.get('fill_rate_prod') is None:
        ords = int(sum(int(_num(r.get('prod_n_orders')) or 0) for r in window))
        fills = int(sum(int(_num(r.get('prod_n_filled')) or 0) for r in window))
        if ords > 0:
            secondary['prod_orders_total'] = ords
            secondary['prod_filled_total'] = fills
            secondary['fill_rate_prod'] = fills / float(ords)
    pm = [_num(r.get('prod_match_v0')) for r in window if _num(r.get('prod_match_v0')) is not None]
    if secondary.get('prod_match_rate') is None and pm:
        secondary['prod_match_rate'] = sum(1 for x in pm if int(x) == 1) / float(len(pm))
    secondary['valid_days_in_window'] = valid_days
    secondary['note'] = '次要终点仅作描述性报告，不参与主判定。'

    status = 'complete' if sample_ready else 'interim'
    base.update({
        'status': status,
        'confirmatory': bool(sample_ready and not interim),
        'note': ('达到预注册样本门槛；以下为按冻结规则计算的主终点与判定。'
                 if sample_ready else
                 'INTERIM ONLY：样本未达预注册门槛，以下结果仅供调试，不得作确认性引用。'),
        'variants': variants,
        'relative_to_v0': rel,
        'verdicts': verdicts,
        'secondary': secondary,
    })
    return base


def _summary_lines(result):
    w = result['window']
    lines = [
        'status=%s confirmatory=%s valid_days=%d/%d candidate_bond_days=%d/%d reason=%s' % (
            result.get('status'), result.get('confirmatory'),
            w['valid_days'], TARGET_VALID_DAYS, w['candidate_bond_days'],
            TARGET_CANDIDATE_BOND_DAYS, w['reason']),
    ]
    if not result.get('variants'):
        lines.append('note: %s' % result.get('note'))
        return lines
    for k in ('V0', 'V1', 'V2', 'V3'):
        v = result['variants'][k]
        lines.append('%s: mean_net=%.4f%% mdd=%.2f%% sharpe=%s trades_proxy=%d' % (
            k, v['mean_net_pct'], v['max_drawdown_pct'],
            ('%.2f' % v['sharpe_annualized']) if v['sharpe_annualized'] is not None else 'NA',
            v['n_trades_proxy']))
    for k in ('V1', 'V2', 'V3'):
        r = result['relative_to_v0'][k]
        lines.append('%s-V0: delta_mean=%.4fpp t=%s p=%s boot_CI=[%s, %s]' % (
            k, r['delta_net_pct_mean'],
            ('%.2f' % r['paired_t']) if r['paired_t'] is not None else 'NA',
            ('%.4f' % r['paired_p_two_sided']) if r['paired_p_two_sided'] is not None else 'NA',
            ('%.4f' % r['ci95_bootstrap_low']) if r['ci95_bootstrap_low'] is not None else 'NA',
            ('%.4f' % r['ci95_bootstrap_high']) if r['ci95_bootstrap_high'] is not None else 'NA'))
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description='v1.6 shadow test analyzer (frozen protocol)')
    ap.add_argument('--daily', required=True, help='path to shadow_v16 daily.csv')
    ap.add_argument('--raw-dir', default='', help='path to raw/ (default: sibling raw/ of daily)')
    ap.add_argument('--out', default='', help='output JSON path (default: analysis.json next to daily)')
    ap.add_argument('--bootstrap', type=int, default=BOOTSTRAP_DRAWS)
    ap.add_argument('--seed', type=int, default=BOOTSTRAP_SEED)
    ap.add_argument('--as-of', default='', help='only use rows with date <= YYYY-MM-DD')
    ap.add_argument('--interim', action='store_true',
                    help='compute endpoints before sample_ready (debug only, confirmatory=false)')
    args = ap.parse_args(argv)
    daily = os.path.abspath(args.daily)
    raw_dir = os.path.abspath(args.raw_dir) if args.raw_dir else os.path.join(
        os.path.dirname(daily), 'raw')
    out_path = os.path.abspath(args.out) if args.out else os.path.join(
        os.path.dirname(daily), 'analysis.json')
    result = analyze(daily, raw_dir=raw_dir, bootstrap_draws=args.bootstrap,
                     bootstrap_seed=args.seed, interim=args.interim,
                     as_of=args.as_of or None)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + '.tmp'
    with io.open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
        fh.write('\n')
    os.replace(tmp, out_path)
    log_path = os.path.join(os.path.dirname(daily), 'analysis.log')
    try:
        with io.open(log_path, 'a', encoding='utf-8') as fh:
            fh.write('[%s] %s\n' % (result.get('generated_at'), ' | '.join(_summary_lines(result))))
    except Exception:
        pass
    for ln in _summary_lines(result):
        print(ln)
    print('written: %s' % out_path)
    return 0


if __name__ == '__main__':
    sys.exit(main())