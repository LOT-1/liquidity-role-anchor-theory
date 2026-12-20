# coding=utf-8
"""v32 八年状态依赖检验：资本稀缺状态是否放大开盘折价选择收益。

公开仓库不存原始行情。运行前设置 CB_DAILY_DIR 指向可转债日线 CSV 目录：
  symbol,open,high,low,close,amount,pre_close,bob

设计（全部为事前可得变量）：
- 市场压力状态 stress 由四个开盘可见分量合成：负跳空广度、市场平均跳空、
  前 5 日市场收益、前 20 日市场波动；各分量用扩展窗口（最少 60 日）标准化，
  避免全样本标准化带来的轻微前视。
- 候选带、价格过滤、流动性过滤与 v30 完全一致（生产昨收口径）。
- 输出日度 top5 毛收益、候选带等权收益、top5 相对候选带的超额、深度低开
  rank IC，并按压力五分位、中位数高低组与年度报告。
- 仅用日线收盘锚定代理，不涉及 RRST 与 10:30 窗口；结论属于 B 级跨周期证据。
"""
from __future__ import print_function
import json, math, os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v32')
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, HERE)
import large_sample_v30 as L

SEED = 20261220
COST = 0.001


def pct(x):
    return round(float(x) * 100.0, 4)


def zscore(s):
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd > 1e-12 else s * 0.0


def nw_ols(y, x, lag=5):
    """单变量 OLS + Newey-West(lag) t；返回 beta/se/t。"""
    y = np.asarray(y, float); x = np.asarray(x, float)
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    X = np.column_stack([np.ones(len(x)), x])
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    XX = np.linalg.inv(X.T @ X)
    G = X.T @ (X * (e * e)[:, None])
    for k in range(1, lag + 1):
        w = 1.0 - k / (lag + 1.0)
        u = X[k:].T @ (e[k:] * e[:-k])[:, None]
        G += w * (u + u.T)
    cov = XX @ G @ XX
    se = np.sqrt(np.diag(cov))
    return {'n': int(len(x)), 'beta': float(b[1]), 'se': float(se[1]),
            't': float(b[1] / se[1]) if se[1] > 0 else 0.0}


def diff_t(a, b):
    a = np.asarray(a, float); b = np.asarray(b, float)
    a = a[np.isfinite(a)]; b = b[np.isfinite(b)]
    if len(a) < 2 or len(b) < 2:
        return 0.0, 0.0
    d = a.mean() - b.mean()
    se = math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    return float(d), float(d / se) if se > 0 else 0.0


def quintile_table(d, y, bins='q'):
    g = d.groupby(bins)[y]
    out = {int(k): {'n_days': int(v.size), 'mean': round(float(v.mean()), 6)}
           for k, v in g}
    if len(out) >= 2:
        lo = d.loc[d[bins] == min(out), y].dropna()
        hi = d.loc[d[bins] == max(out), y].dropna()
        diff, t = diff_t(hi.values, lo.values)
        out['q4_minus_q0'] = {'diff': round(diff, 6), 't': round(t, 2)}
    return out


def main():
    df = L.load_daily()
    # 日度压力状态（均在开盘时可得；prev_* 已滞后一日）
    day = df.groupby('date').agg(
        mkt_gap=('gap', 'mean'),
        neg_breadth=('gap', lambda s: (s <= -0.005).mean()),
        mkt_oc=('ret_oc', 'mean'),
        mkt_disp=('gap', lambda s: s.std(ddof=0)),
    )
    day['prev_ret5'] = day['mkt_oc'].rolling(5).mean().shift(1)
    day['prev_vol20'] = day['mkt_oc'].rolling(20).std().shift(1)

    def ez(s):
        return (s - s.expanding(60).mean()) / s.expanding(60).std()

    comps = {
        'neg_breadth': day['neg_breadth'],
        'neg_mkt_gap': -day['mkt_gap'],
        'neg_prev_ret5': -day['prev_ret5'],
        'prev_vol20': day['prev_vol20'],
        'mkt_disp': day['mkt_disp'],
    }
    z_parts = [ez(comps[k]) for k in ['neg_breadth', 'neg_mkt_gap', 'neg_prev_ret5', 'prev_vol20']]
    day['stress'] = sum(z_parts) / 4.0

    # 生产口径候选池
    u = df[(df.prev_ret >= -0.05) & (df.prev_amt20 >= 2e7) & (df.prev_range <= 0.20) &
           (df.pre_close >= 90) & (df.pre_close <= 250) & df.prev_mom5.notna()].copy()
    band = u[(u.gap >= -0.06) & (u.gap <= -0.002)].copy()
    for c, z in [('gap', 'zg'), ('prev_mom5', 'zm'), ('prev_amt20', 'za')]:
        band[z] = band.groupby('date')[c].transform(zscore)
    band['score'] = -0.4 * band.zg + 0.4 * band.zm + 0.2 * band.za
    band['gap_rank'] = -band.zg  # 深度低开得分：越深越高

    def top(d, col, name):
        s = d.sort_values(['date', col], ascending=[True, False]).groupby('date').head(5)
        return s.groupby('date')['ret_oc'].mean().rename(name)

    base = top(band, 'score', 'base')
    pure = top(band, 'gap_rank', 'pure')
    bandavg = band.groupby('date')['ret_oc'].mean().rename('bandavg')

    def daily_ic(x):
        if x['gap_rank'].std() > 0 and x['ret_oc'].std() > 0:
            return x['gap_rank'].corr(x['ret_oc'])
        return np.nan

    ic = band.groupby('date').apply(daily_ic).rename('ic_gap')

    d = pd.concat([day, base, pure, bandavg, ic], axis=1).dropna(
        subset=['stress', 'base', 'pure', 'bandavg'])
    d['base_ex_band'] = d['base'] - d['bandavg']
    d['pure_ex_band'] = d['pure'] - d['bandavg']
    d['q'] = pd.qcut(d['stress'], 5, labels=False)
    d['q_abs_gap'] = pd.qcut(d['neg_breadth'], 5, labels=False, duplicates='drop')

    outcomes = ['base', 'pure', 'bandavg', 'base_ex_band', 'pure_ex_band', 'ic_gap']
    quint = {y: quintile_table(d, y, 'q') for y in outcomes}
    regs = {y: nw_ols(d[y], d['stress']) for y in outcomes}

    med = d['stress'].median()
    hi = d[d['stress'] > med]
    lo = d[d['stress'] <= med]
    high_low = {}
    for y in outcomes:
        a, b = hi[y].dropna(), lo[y].dropna()
        diff, t = diff_t(a.values, b.values)
        high_low[y] = {
            'n_high_days': int(len(a)), 'n_low_days': int(len(b)),
            'high_mean': round(float(a.mean()), 6), 'high_t': round(float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))), 2) if len(a) > 1 and a.std(ddof=1) > 0 else 0.0,
            'low_mean': round(float(b.mean()), 6), 'low_t': round(float(b.mean() / (b.std(ddof=1) / math.sqrt(len(b)))), 2) if len(b) > 1 and b.std(ddof=1) > 0 else 0.0,
            'diff_high_minus_low': round(diff, 6), 'diff_t': round(t, 2),
        }

    # 各压力分量单独看：是否由单一分量驱动
    comp_out = {}
    for name, s in comps.items():
        tmp = pd.DataFrame({'stress': s, 'c': s, 'pure_ex_band': d['pure_ex_band'],
                            'base_ex_band': d['base_ex_band'], 'ic_gap': d['ic_gap']}).dropna(subset=['c', 'pure_ex_band'])
        if len(tmp) < 100:
            continue
        q = pd.qcut(tmp['c'], 5, labels=False)
        qhi = tmp.loc[q == 4, 'pure_ex_band']; qlo = tmp.loc[q == 0, 'pure_ex_band']
        diff, t = diff_t(qhi.values, qlo.values)
        comp_out[name] = {
            'n_days': int(len(tmp)),
            'spearman_pure_ex_band': round(float(tmp['c'].corr(tmp['pure_ex_band'], method='spearman')), 4),
            'spearman_ic_gap': round(float(tmp['c'].corr(tmp['ic_gap'], method='spearman')), 4),
            'pure_ex_q4': round(float(qhi.mean()), 6), 'pure_ex_q0': round(float(qlo.mean()), 6),
            'pure_ex_q4_minus_q0': round(diff, 6), 'diff_t': round(t, 2),
        }

    # 年度：高/低压力组（年内中位数）与全样本中位数口径并存，避免跨年漂移
    yearly = {}
    for yr in sorted(d.index.year.unique()):
        x = d[d.index.year == yr]
        if len(x) < 20:
            continue
        m = x['stress'].median()
        h = x[x['stress'] > m]; l = x[x['stress'] <= m]
        bd, bt = diff_t(h['base_ex_band'].values, l['base_ex_band'].values)
        pdiff, pt = diff_t(h['pure_ex_band'].values, l['pure_ex_band'].values)
        yearly[str(int(yr))] = {
            'n_days': int(len(x)), 'mean_stress': round(float(x['stress'].mean()), 3),
            'base_gross_pct': pct(x['base'].mean()), 'pure_gross_pct': pct(x['pure'].mean()),
            'bandavg_pct': pct(x['bandavg'].mean()),
            'base_ex_band_pct': pct(x['base_ex_band'].mean()),
            'pure_ex_band_pct': pct(x['pure_ex_band'].mean()),
            'ic_gap_mean': round(float(x['ic_gap'].mean()), 4),
            'high_pure_ex_pct': pct(h['pure_ex_band'].mean()),
            'low_pure_ex_pct': pct(l['pure_ex_band'].mean()),
            'high_minus_low_pure_ex_pp': round(pdiff * 100.0, 4), 'high_minus_low_pure_t': round(pt, 2),
            'high_minus_low_base_ex_pp': round(bd * 100.0, 4),
        }

    sample = {
        'symbols': int(df.symbol.nunique()), 'rows': int(len(df)), 'all_dates': int(df.date.nunique()),
        'stress_dates': int(day['stress'].notna().sum()),
        'used_days': int(len(d)),
        'no_band_days_with_stress': int(day['stress'].notna().sum() - len(d)),
        'start_used': str(d.index.min().date()), 'end_used': str(d.index.max().date()),
        'eligible_band_rows': int(len(band)), 'eligible_band_days': int(band.date.nunique()),
        'average_band_names_per_day': round(float(band.groupby('date').size().mean()), 2),
    }

    out = {
        'version': 'v32.0', 'generated_for': 'theory v2.1.0', 'seed': SEED,
        'method': 'Daily open-to-close close-anchored proxy; stress from open-observable market gap/breadth plus lagged 5d return and 20d vol, expanding z (min 60d); top5 within production-like band; no RRST or 10:30 execution.',
        'sample': sample,
        'summary': {
            'base_gross_pct': pct(d['base'].mean()), 'base_net_pct': pct(d['base'].mean() - COST),
            'pure_gross_pct': pct(d['pure'].mean()), 'pure_net_pct': pct(d['pure'].mean() - COST),
            'bandavg_gross_pct': pct(d['bandavg'].mean()),
            'base_ex_band_pp': pct(d['base_ex_band'].mean()),
            'pure_ex_band_pp': pct(d['pure_ex_band'].mean()),
            'ic_gap_mean': round(float(d['ic_gap'].mean()), 4),
            'ic_gap_t': round(float(d['ic_gap'].mean() / (d['ic_gap'].std(ddof=1) / math.sqrt(len(d['ic_gap'].dropna())))), 2),
        },
        'quintile_means': quint,
        'stress_regression_nw5': regs,
        'median_high_low': high_low,
        'components': comp_out,
        'yearly': yearly,
    }
    with open(os.path.join(OUT, 'state_dependence_v32.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print('SAMPLE', json.dumps(sample, ensure_ascii=False))
    print('SUMMARY', json.dumps(out['summary'], ensure_ascii=False))
    print('QUINT', json.dumps(quint, ensure_ascii=False))
    print('REGS', json.dumps(regs, ensure_ascii=False))
    print('HIGHLOW', json.dumps({k: v for k, v in high_low.items() if k in ['base_ex_band', 'pure_ex_band', 'ic_gap']}, ensure_ascii=False))
    print('COMP', json.dumps(comp_out, ensure_ascii=False))
    print('SAVED', os.path.join(OUT, 'state_dependence_v32.json'))


if __name__ == '__main__':
    main()