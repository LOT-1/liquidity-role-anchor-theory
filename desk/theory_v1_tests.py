# coding=utf-8
"""理论 v1.0 的扩展实证：执行楔子的条件性、瞬时容量与信息时点误差。

数据：
  - 分钟面板 cb_min_all.parquet（经 bt_clean 生成 99 日干净样本）
  - 3 秒 tick 面板 cb_tick_5d.parquet（2026-12-04/07/08，60 只，5 档盘口）
  - 可用环境变量 CB_MIN_PATH / CB_TICK_PATH / CB_AUDIT_PATH 覆盖默认路径；
    缺少本机审计日志时自动回退到 research/v24/live_auction_fills_sanitized.jsonl。
输出：research/v24/theory_extensions.json。只读，不改生产。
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

TICK = os.environ.get(
    'CB_TICK_PATH',
    r'<DATA_ROOT>\tick\cb_tick_5d.parquet')
OUT_DIR = os.path.join(BASE, 'research', 'v24')
OUT = os.path.join(OUT_DIR, 'theory_extensions.json')
AUDIT = os.environ.get('CB_AUDIT_PATH', os.path.join(BASE, 'logs', 'cb_auction_audit.jsonl'))
if not os.path.isfile(AUDIT):
    AUDIT = os.path.join(OUT_DIR, 'live_auction_fills_sanitized.jsonl')
T0 = 9 * 3600


def pct(x, q):
    return round(float(np.nanpercentile(x, q)), 3)


def dist(x):
    arr = np.asarray(x, float)
    arr = arr[np.isfinite(arr)]
    if not len(arr):
        return None
    return {'n': int(len(arr)), 'mean': round(float(arr.mean()), 4),
            'median': round(float(np.median(arr)), 4),
            'p10': pct(arr, 10), 'p25': pct(arr, 25), 'p75': pct(arr, 75), 'p90': pct(arr, 90)}


def corr(x, y):
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 4:
        return {'n': int(ok.sum()), 'pearson': None, 'spearman': None}
    x, y = x[ok], y[ok]
    pr = float(np.corrcoef(x, y)[0, 1])
    rx = pd.Series(x).rank().values
    ry = pd.Series(y).rank().values
    sr = float(np.corrcoef(rx, ry)[0, 1])
    return {'n': int(ok.sum()), 'pearson': round(pr, 3), 'spearman': round(sr, 3)}


def bootstrap_ci(x, y, stat, n_boot=3000, seed=20261220):
    """Pairwise bootstrap 95% percentile CI for a two-sample/paired statistic."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    n = len(x)
    if n < 4:
        return {'n': int(n), 'estimate': None, 'ci95': [None, None]}
    rng = np.random.RandomState(seed)
    est = float(stat(x, y))
    vals = []
    for _ in range(n_boot):
        idx = rng.randint(0, n, n)
        v = stat(x[idx], y[idx])
        if np.isfinite(v):
            vals.append(float(v))
    lo, hi = np.percentile(vals, [2.5, 97.5]) if vals else (np.nan, np.nan)
    return {'n': int(n), 'estimate': round(est, 4), 'ci95': [round(float(lo), 4), round(float(hi), 4)]}


def ols_wedge_on_g(g, wedge):
    g, wedge = np.asarray(g, float), np.asarray(wedge, float)
    ok = np.isfinite(g) & np.isfinite(wedge)
    g, wedge = g[ok], wedge[ok]
    n = len(g)
    xm, ym = g.mean(), wedge.mean()
    sxx = float(((g - xm) ** 2).sum())
    if n < 4 or sxx <= 0:
        return None
    slope = float(((g - xm) * (wedge - ym)).sum() / sxx)
    intercept = float(ym - slope * xm)
    fitted = intercept + slope * g
    ssr = float(((wedge - fitted) ** 2).sum())
    sst = float(((wedge - ym) ** 2).sum())
    r2 = 1.0 - ssr / sst if sst > 0 else np.nan
    resid = wedge - fitted
    se_slope = float(np.sqrt((ssr / max(n - 2, 1)) / sxx)) if n > 2 else np.nan
    t_slope = slope / se_slope if se_slope > 0 else np.nan
    return {'n': int(n), 'slope': round(slope, 4), 'intercept_pct': round(intercept, 4),
            'r2': round(float(r2), 3) if r2 == r2 else None,
            'se_slope': round(se_slope, 4) if se_slope == se_slope else None,
            't_slope': round(float(t_slope), 2) if t_slope == t_slope else None}


def live_order_sizes():
    """从实盘竞价审计中读取每笔成交的名义金额（fill_px × fill_vol），不手填数字。"""
    sizes, details = [], []
    if not os.path.isfile(AUDIT):
        return sizes, details
    with io.open(AUDIT, 'r', encoding='utf-8') as fh:
        for ln in fh:
            ln = ln.strip()
            if not ln:
                continue
            try:
                d = json.loads(ln)
            except Exception:
                continue
            if not d.get('fill_px') or not d.get('fill_vol'):
                continue
            fv = float(d['fill_vol'])
            if fv <= 0:
                continue
            notional = float(d['fill_px']) * fv
            sizes.append(notional)
            details.append({'t': d.get('t'), 'symbol': d.get('symbol'),
                            'fill_px': float(d['fill_px']), 'fill_vol': fv,
                            'notional_yuan': round(notional, 0)})
    return sizes, details


def first_fill_in_window(c, cutoff, prev):
    """限价=昨收，09:30:00 后在卖一<=昨收时按卖一成交；超出cutoff不计。"""
    for r in c.itertuples(index=False):
        if r.sec > cutoff:
            break
        if r.ap0 > 0 and r.ap0 <= prev + 1e-9:
            return (float(r.sec), float(r.ap0), float(r.px))
    return None


def build_tick_sample(t):
    d = pd.read_parquet(TICK)
    d['date'] = d['ts'].dt.date
    d['sec'] = (d['ts'].dt.hour * 3600 + d['ts'].dt.minute * 60 + d['ts'].dt.second
                + d['ts'].dt.microsecond / 1e6)
    d = d.sort_values(['sym', 'date', 'sec']).reset_index(drop=True)
    t2 = t.copy()
    t2['date'] = pd.to_datetime(t2['date']).dt.date
    lookup = t2.set_index(['sym', 'date'])
    recs = []
    for (sym, day), g in d.groupby(['sym', 'date'], sort=False):
        key = (sym.replace('.', '_'), day)
        if key not in lookup.index:
            continue
        row = lookup.loc[key]
        prev = float(row['prev'])
        a = g[(g['sec'] >= T0 + 25 * 60) & (g['px'] > 0)]
        if not len(a):
            continue
        op = float(a.iloc[0]['px'])
        t_open = float(a.iloc[0]['sec'])
        pre = g[(g['sec'] < T0 + 25 * 60) & (g['bp0'] > 0)]

        def virt(sec):
            z = pre[pre['sec'] <= sec]
            return float(z.iloc[-1]['bp0']) if len(z) else np.nan

        v56, v58, v59 = (virt(T0 + 24 * 60 + 56), virt(T0 + 24 * 60 + 58), virt(T0 + 24 * 60 + 59))
        c = g[g['sec'] >= T0 + 30 * 60]
        if not len(c):
            continue
        c0 = c.iloc[0]
        fill_c = first_fill_in_window(c, T0 + 30 * 60 + 30, prev)
        fill_c50 = first_fill_in_window(c, T0 + 30 * 60 + 50, prev)
        z = c[c['sec'] <= T0 + 10 * 3600 + 30 * 60]
        px1030 = float(z.iloc[-1]['px']) if len(z) else np.nan
        recs.append(dict(
            sym=sym, date=str(day), prev=prev, open=op, gap=(op / prev - 1.0) * 100.0,
            v56=(v56 / prev - 1.0) * 100.0 if v56 == v56 else np.nan,
            v58=(v58 / prev - 1.0) * 100.0 if v58 == v58 else np.nan,
            v59=(v59 / prev - 1.0) * 100.0 if v59 == v59 else np.nan,
            first_ask=float(c0['ap0']), first_sec=float(c0['sec']),
            ask_vs_open=(float(c0['ap0']) / op - 1.0) * 100.0 if c0['ap0'] > 0 else np.nan,
            fill_sec=fill_c[0] if fill_c else np.nan,
            fill_px=fill_c[1] if fill_c else np.nan,
            fill_vs_open=(fill_c[1] / op - 1.0) * 100.0 if fill_c else np.nan,
            c1030=float(row['c1030']), px1030=px1030,
            ret1030=(px1030 / fill_c[1] - 1.0) * 100.0 - 0.10 if fill_c else np.nan,
            fill_sec_50=fill_c50[0] if fill_c50 else np.nan,
            fill_px_50=fill_c50[1] if fill_c50 else np.nan,
            fill_vs_open_50=(fill_c50[1] / op - 1.0) * 100.0 if fill_c50 else np.nan,
            ret1030_50=(px1030 / fill_c50[1] - 1.0) * 100.0 - 0.10 if fill_c50 else np.nan,
        ))
    return pd.DataFrame(recs), d


def depth_at_time(d, hhmm, side):
    """取指定时刻前最后一笔快照，返回五档名义深度（元）与逐档价格。"""
    parts = [int(x) for x in hhmm.split(':')]
    hh, mm = parts[0], parts[1]
    ss = parts[2] if len(parts) > 2 else 0
    cutoff = hh * 3600 + mm * 60 + ss
    z = d[d['sec'] <= cutoff].sort_values(['sym', 'date', 'sec']).groupby(['sym', 'date']).tail(1)
    pcols = ['%sp%d' % (side, i) for i in range(5)]
    vcols = ['%sv%d' % (side, i) for i in range(5)]
    px = z[pcols].values.astype(float)
    vol = z[vcols].values.astype(float)
    notional = (px * vol).sum(axis=1)
    return z[['sym', 'date']].copy(), px, vol, notional


def sweep(px, vol, order_yuan, is_sell):
    """静态五档扫单：返回(vwap, 覆盖率%, 滑点bp)。sell 吃 bid，滑点为相对买一价的损失。"""
    best = px[:, 0]
    rem = np.full(len(px), float(order_yuan))
    qty = np.zeros(len(px))
    amt = np.zeros(len(px))
    for j in range(5):
        lev = px[:, j] * vol[:, j]
        take = np.minimum(rem, lev)
        q = np.where(px[:, j] > 0, take / np.maximum(px[:, j], 1e-9), 0.0)
        qty += q
        amt += take
        rem -= take
    vwap = amt / np.maximum(qty, 1e-9)
    if is_sell:
        slip = (best / vwap - 1.0) * 1e4
    else:
        slip = (vwap / best - 1.0) * 1e4
    cover = np.where(rem <= 1e-6, 100.0, (1.0 - rem / float(order_yuan)) * 100.0)
    return vwap, cover, slip


def main():
    t = bc.build_clean()
    R, d = build_tick_sample(t)
    res = {'sample': {
        'tick_days': sorted(R['date'].unique().tolist()), 'syms': int(R['sym'].nunique()),
        'bond_days': int(len(R)),
        'note': 'tick 日期为 12-04/07/08 三个与分钟样本重叠的交易日；盘口量单位为张，已用 09:24 虚拟匹配量与首分钟成交量核对量级。',
    }}

    # 1) 低开候选的条件执行：按跳空深度分组
    sub = R[(R['gap'] <= -0.2) & (R['gap'] >= -6.0)].copy()
    sub['g'] = (sub['prev'] / sub['open'] - 1.0) * 100.0
    sub['f'] = sub['fill_vs_open'] / sub['g']
    sub['time_to_fill_s'] = sub['fill_sec'] - T0 - 30 * 60
    sub['filled'] = sub['fill_px'].notna()
    sub = sub.sort_values('g').reset_index(drop=True)
    n = len(sub)
    q = max(1, n // 4)
    groups = []
    for i in range(4):
        lo_i = i * q
        hi_i = n if i == 3 else (i + 1) * q
        x = sub.iloc[lo_i:hi_i]
        groups.append({
            'group': ['Q1_shallow', 'Q2', 'Q3', 'Q4_deep'][i], 'n': int(len(x)),
            'g_min_pct': round(float(x['g'].min()), 3), 'g_max_pct': round(float(x['g'].max()), 3),
            'g_mean_pct': round(float(x['g'].mean()), 3),
            'fill_rate_pct': round(float(x['filled'].mean() * 100.0), 1),
            'wedge_mean_pct': round(float(x['fill_vs_open'].mean()), 3) if x['filled'].any() else None,
            'wedge_median_pct': round(float(x['fill_vs_open'].median()), 3) if x['filled'].any() else None,
            'f_mean': round(float(x['f'].mean()), 3) if x['filled'].any() else None,
            'f_median': round(float(x['f'].median()), 3) if x['filled'].any() else None,
            'time_to_fill_median_s': round(float(x['time_to_fill_s'].median()), 1) if x['filled'].any() else None,
            'ret1030_mean_pct': round(float(x['ret1030'].mean()), 3) if x['filled'].any() else None,
        })
    res['conditional_execution_gap_quartiles'] = {
        'n': int(n),
        'note': 'gap=(open/prev-1)*100，低开为负；本文统一记号g=(prev/open-1)*100（低开为正）；f=wedge/g；仅成交样本计算f与ret1030。',
        'groups': groups,
    }
    filled = sub[sub['filled']].copy()
    width = res['conditional_execution_gap_quartiles']
    width['corr_g_vs_wedge'] = corr(filled['g'], filled['fill_vs_open'])
    width['corr_g_vs_f'] = corr(filled['g'], filled['f'])
    width['corr_g_vs_ret1030'] = corr(filled['g'], filled['ret1030'])
    width['corr_first_ask_vs_open_vs_wedge'] = corr(filled['ask_vs_open'], filled['fill_vs_open'])
    width['wedge_on_g_ols'] = ols_wedge_on_g(filled['g'], filled['fill_vs_open'])
    # 配对 bootstrap：Q4 深度组减 Q1 浅度组（组内不重抽，仅重抽个体以保留组结构）
    q1 = sub.iloc[:q]
    q4 = sub.iloc[3 * q:]
    q1f, q4f = q1[q1['filled']], q4[q4['filled']]
    width['q4_minus_q1_bootstrap'] = {
        'wedge_mean_pct': bootstrap_ci(q4f['fill_vs_open'], q1f['fill_vs_open'], lambda a, b: a.mean() - b.mean()),
        'wedge_median_pct': bootstrap_ci(q4f['fill_vs_open'], q1f['fill_vs_open'], lambda a, b: np.median(a) - np.median(b)),
        'f_mean': bootstrap_ci(q4f['f'], q1f['f'], lambda a, b: a.mean() - b.mean()),
        'ret1030_mean_pct': bootstrap_ci(q4f['ret1030'], q1f['ret1030'], lambda a, b: a.mean() - b.mean()),
        'note': '仅对已成交样本做独立组 bootstrap；n 很小，区间只用于提示不确定性。',
    }
    width['f_distribution_filled'] = {
        'p10': pct(filled['f'], 10), 'p25': pct(filled['f'], 25),
        'median': pct(filled['f'], 50), 'p75': pct(filled['f'], 75), 'p90': pct(filled['f'], 90),
        'min': round(float(filled['f'].min()), 3), 'max': round(float(filled['f'].max()), 3),
    }
    width['overall_by_fill'] = {
        'n_filled': int(sub['filled'].sum()),
        'wedge_mean_pct': round(float(sub['fill_vs_open'].mean()), 3),
        'wedge_median_pct': round(float(sub['fill_vs_open'].median()), 3),
        'f_mean': round(float(sub['f'].mean()), 3),
        'f_median': round(float(sub['f'].median()), 3),
        'time_to_fill_median_s': round(float(sub['time_to_fill_s'].median()), 1),
        'ret1030_mean_pct': round(float(sub['ret1030'].mean()), 3),
        'ret1030_note': 'ret1030=(10:30最后快照价/实际成交价-1)*100-0.10，只对已成交样本；扣10bp，非生产回测口径。',
    }
    # 生产撤单最晚09:30:50；主口径用09:30:30与v23一致，另报50秒窗口敏感性
    sub['filled50'] = sub['fill_px_50'].notna()
    sub['f50'] = sub['fill_vs_open_50'] / sub['g']
    width['cutoff_50s_sensitivity'] = {
        'n_filled': int(sub['filled50'].sum()),
        'fill_rate_pct': round(float(sub['filled50'].mean() * 100.0), 1),
        'wedge_mean_pct': round(float(sub['fill_vs_open_50'].mean()), 3),
        'wedge_median_pct': round(float(sub['fill_vs_open_50'].median()), 3),
        'f_mean': round(float(sub['f50'].mean()), 3),
        'ret1030_mean_pct': round(float(sub['ret1030_50'].mean()), 3),
        'note': '仅把成交观察窗从09:30:30放宽至09:30:50（生产撤单最晚时点），不改变限价或选券。',
    }

    # 2) 盘前虚拟价误差
    res['virtual_price_error_bp'] = {}
    for k in ['v56', 'v58', 'v59']:
        err = (R[k] - R['gap']) * 100.0
        e = err.dropna()
        res['virtual_price_error_bp'][k] = {
            'n': int(len(e)), 'mean_bp': round(float(e.mean()), 1),
            'median_bp': round(float(e.median()), 1), 'std_bp': round(float(e.std(ddof=1)), 1),
            'p5_bp': pct(e, 5), 'p10_bp': pct(e, 10), 'p25_bp': pct(e, 25),
            'p75_bp': pct(e, 75), 'p90_bp': pct(e, 90), 'p95_bp': pct(e, 95),
            'mean_abs_bp': round(float(e.abs().mean()), 1),
            'share_within_20bp_pct': round(float((e.abs() <= 20).mean() * 100.0), 1),
            'share_within_50bp_pct': round(float((e.abs() <= 50).mean() * 100.0), 1),
            'note': '误差=09:24:56/58/59虚拟价涨幅-实际开盘跳空涨幅，单位bp；负值表示虚拟价低于最终开盘。',
        }

    # 3) 10:30 卖盘瞬时容量：五档买盘深度与静态扫单
    keys, bpx, bvol, bnot = depth_at_time(d, '10:30:00', 'b')
    cap = {'snapshots': int(len(bnot)),
           'top5_bid_notional_yuan': {'mean': round(float(bnot.mean()), 0), 'median': round(float(np.median(bnot)), 0),
                                     'p25': round(float(np.percentile(bnot, 25)), 0),
                                     'p75': round(float(np.percentile(bnot, 75)), 0),
                                     'p90': round(float(np.percentile(bnot, 90)), 0)},
           'order_sweep': {}}
    for size in [50000, 100000, 200000, 220000, 450000]:
        _, cover, slip = sweep(bpx, bvol, size, is_sell=True)
        cap['order_sweep'][str(size)] = {
            'full_fill_within_5levels_pct': round(float((cover >= 99.999).mean() * 100.0), 1),
            'coverage_median_pct': round(float(np.median(cover)), 1),
            'slippage_median_bp': round(float(np.nanmedian(slip)), 2),
            'slippage_p75_bp': round(float(np.nanpercentile(slip, 75)), 2),
            'slippage_p90_bp': round(float(np.nanpercentile(slip, 90)), 2),
        }
    res['capacity_1030_bid_depth'] = cap

    # 4) 实盘订单名义规模 vs 静态五档深度
    live_sizes, live_details = live_order_sizes()
    if not live_sizes:
        raise RuntimeError('未从实盘审计中读到成交记录: %s' % AUDIT)
    live_sizes = [round(x, 0) for x in live_sizes]
    res['live_order_notional_vs_depth'] = {
        'n_fills': int(len(live_sizes)),
        'live_order_notional_yuan': live_sizes,
        'live_details': live_details,
        'live_median_yuan': round(float(np.median(live_sizes)), 0),
        'live_min_yuan': round(float(np.min(live_sizes)), 0),
        'live_max_yuan': round(float(np.max(live_sizes)), 0),
        'share_above_1030_p75': round(float(np.mean(np.array(live_sizes) > np.percentile(bnot, 75))), 3),
        'share_above_1030_p90': round(float(np.mean(np.array(live_sizes) > np.percentile(bnot, 90))), 3),
        'note': '订单规模从实盘竞价审计的fill_px×fill_vol读取；静态五档深度是瞬时下界，真实执行可拆分等待，但说明1/2仓位的冲击不可忽略。',
    }

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps({k: res[k] for k in ['conditional_execution_gap_quartiles',
                                          'virtual_price_error_bp',
                                          'live_order_notional_vs_depth']},
                     ensure_ascii=False, indent=2)[:5000])
    print('wrote', OUT)


if __name__ == '__main__':
    main()