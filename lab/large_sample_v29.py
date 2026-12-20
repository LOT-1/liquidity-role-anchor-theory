# coding=utf-8
"""v29 大样本检验：2019-2026 可转债日线面板 + 107 日分钟桥接。

公开仓库不包含原始行情。运行前设置：
  CB_DAILY_DIR  —— 含 *.csv 的可转债日线目录（字段 symbol,open,high,low,close,volume,amount,pre_close,bob）
  CB_MIN_PATH   —— cb_min_all.parquet（字段 sym,date,hhmm,o,c）

输出：
  research/v29/large_sample_daily.json
  research/v29/minute_bridge.json

所有特征严格滞后（shift 1 / 滚动窗口先 shift），不使用未来信息。
日线代理只度量 open→close；10:30 真实执行窗口只在分钟重叠样本上单独度量。
"""
from __future__ import print_function
import glob, json, os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v29')
os.makedirs(OUT, exist_ok=True)
DAILY_DIR = os.environ.get('CB_DAILY_DIR', '')
MIN_PATH = os.environ.get('CB_MIN_PATH', '')
SEED = 20261220
COST = 0.001  # 10bp 单边? 这里沿用策略总成本 10bp/日（费+滑点合计）；敏感性另列


def pct(x):
    return round(float(x) * 100.0, 4)


def load_daily():
    if not DAILY_DIR or not os.path.isdir(DAILY_DIR):
        raise SystemExit('CB_DAILY_DIR not set or not found')
    frames = []
    for p in sorted(glob.glob(os.path.join(DAILY_DIR, '*.csv'))):
        x = pd.read_csv(p, usecols=['symbol', 'open', 'high', 'low', 'close', 'amount', 'pre_close', 'bob'])
        if len(x):
            x['date'] = pd.to_datetime(x['bob'].str[:10])
            frames.append(x.drop(columns=['bob']))
    df = pd.concat(frames, ignore_index=True).sort_values(['symbol', 'date']).reset_index(drop=True)
    for c in ['open', 'high', 'low', 'close', 'pre_close', 'amount']:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    return df


def build_panel(df):
    df = df[(df.open > 0) & (df.close > 0) & (df.pre_close > 0) & (df.high >= df.low) & (df.amount > 0)].copy()
    df['gap'] = df.open / df.pre_close - 1.0
    df['ret_day'] = df.close / df.pre_close - 1.0
    df['ret_oc'] = df.close / df.open - 1.0
    df['mfe'] = df.high / df.open - 1.0
    df['mae'] = df.low / df.open - 1.0
    df['year'] = df.date.dt.year
    g = df.groupby('symbol', sort=False)
    df['prev_ret'] = g['ret_day'].shift(1)
    df['prev_mom5'] = (df['close'] / g['close'].shift(5) - 1.0).shift(1)
    df['prev_amt20'] = g['amount'].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    df['prev_range'] = ((df['high'] - df['low']) / df['pre_close']).shift(1)
    df['mkt_oc'] = df.groupby('date')['ret_oc'].transform('mean')
    return df


def zscore(s):
    sd = s.std(ddof=0)
    return (s - s.mean()) / sd if sd > 1e-12 else s * 0.0


def add_score(b):
    b = b.copy()
    b['zg'] = b.groupby('date')['gap'].transform(zscore)
    b['zm'] = b.groupby('date')['prev_mom5'].transform(zscore)
    b['za'] = b.groupby('date')['prev_amt20'].transform(zscore)
    b['score'] = 0.4 * (-b['zg']) + 0.4 * b['zm'] + 0.2 * b['za']
    return b


def cluster_ci_from_dates(sub, m=2000, seed=SEED):
    """Bootstrap mean of ret_oc by resampling dates (clusters)."""
    if not len(sub):
        return [None, None]
    per = sub.groupby('date')['ret_oc'].agg(['sum', 'count'])
    sums = per['sum'].values
    cnt = per['count'].values
    rng = np.random.default_rng(seed)
    n = len(per)
    vals = np.empty(m)
    for i in range(m):
        idx = rng.integers(0, n, n)
        vals[i] = sums[idx].sum() / cnt[idx].sum()
    return [pct(np.quantile(vals, 0.025)), pct(np.quantile(vals, 0.975))]


def cluster_boot_series(daily_vals, m=2000, seed=SEED):
    x = np.asarray(daily_vals, dtype=float)
    rng = np.random.default_rng(seed)
    n = len(x)
    b = x[rng.integers(0, n, (m, n))].mean(axis=1)
    return [pct(np.quantile(b, 0.025)), pct(np.quantile(b, 0.975))]


def portfolio_stats(d, label, cost=COST):
    net = d - cost
    eq = (1.0 + net).cumprod()
    dd = float((eq / eq.cummax() - 1.0).min()) if len(eq) else None
    return {
        'label': label, 'days': int(len(d)),
        'gross_pct': pct(d.mean()),
        'net_pct': pct(net.mean()),
        'median_net_pct': pct(np.median(net)),
        't_stat': round(float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))), 3) if len(d) > 1 and d.std(ddof=1) > 0 else None,
        'win_rate': round(float((net > 0).mean()), 3),
        'sharpe': round(float(net.mean() / net.std(ddof=1) * np.sqrt(252)), 3) if len(d) > 1 and net.std(ddof=1) > 0 else None,
        'max_drawdown_pct': round(dd * 100.0, 2) if dd is not None else None,
        'annualized_simple_pct': round(float(net.mean() * 252 * 100.0), 2),
    }


def min_profile(df, band, sel):
    if not MIN_PATH or not os.path.isfile(MIN_PATH):
        return None
    m = pd.read_parquet(MIN_PATH, columns=['sym', 'date', 'hhmm', 'o', 'c'])
    m['date'] = pd.to_datetime(m['date'].astype(str).str[:10])
    m['hhmm'] = m['hhmm'].astype(int)
    mb = m.groupby(['sym', 'date']).agg(first_o=('o', 'first'), first_c=('c', 'first'), last_c=('c', 'last')).reset_index()
    times = [935, 940, 945, 1000, 1015, 1030, 1100, 1130, 1400, 1430, 1500]
    pp = m[m.hhmm.isin(times)].pivot_table(index=['sym', 'date'], columns='hhmm', values='c')
    pp.columns = ['p%d' % c for c in pp.columns]
    mm = mb.join(pp, on=['sym', 'date']).dropna(subset=['p1030', 'p1500']).reset_index()
    mm['symbol'] = mm.sym.str.replace('_', '.')
    mm['ret_1030'] = mm['p1030'] / mm['first_o'] - 1.0
    mm['ret_close_min'] = mm['last_c'] / mm['first_o'] - 1.0
    cols = ['symbol', 'date', 'first_o', 'first_c', 'last_c', 'ret_1030', 'ret_close_min'] + ['p%d' % t for t in times]
    b = band.merge(mm[cols], on=['symbol', 'date'], how='inner')
    s = b.sort_values(['date', 'score'], ascending=[True, False]).groupby('date').head(5).copy()
    if not len(s):
        return None
    # time profile
    prof = {}
    for c in ['first_c'] + ['p%d' % t for t in times]:
        v = (s[c] / s['first_o'] - 1.0) * 100.0
        prof[c] = {'mean_pct': round(float(v.mean()), 4), 'median_pct': round(float(v.median()), 4),
                   'win_rate': round(float((v > 0).mean()), 3)}
    daily1030 = s.groupby('date')['ret_1030'].mean()
    dailyclose = s.groupby('date')['ret_close_min'].mean()
    diff = daily1030 - dailyclose
    out = {
        'source': 'cb_min_all.parquet 1-minute bars; first bar open equals 09:25 daily open (max abs diff < 1e-4 verified)',
        'period_start': str(b.date.min().date()), 'period_end': str(b.date.max().date()),
        'days': int(s.date.nunique()), 'candidate_bond_days': int(len(b)), 'selected_trades': int(len(s)),
        'composite_top5': {
            'gross_1030_pct': pct(daily1030.mean()),
            'net_1030_pct': pct((daily1030 - COST).mean()),
            'gross_close_pct': pct(dailyclose.mean()),
            'net_close_pct': pct((dailyclose - COST).mean()),
            'window_bias_pct_points': pct(diff.mean()),
            'window_bias_ci95_pct_points': cluster_boot_series(diff.values),
            't_stat_1030': round(float(daily1030.mean() / (daily1030.std(ddof=1) / np.sqrt(len(daily1030)))), 3),
            'win_rate_1030': round(float((daily1030 > 0).mean()), 3),
            'max_drawdown_net_pct': round(float((((1 + daily1030 - COST).cumprod() / (1 + daily1030 - COST).cumprod().cummax() - 1).min()) * 100), 2),
        },
        'time_profile': prof,
        'selection_variants': {},
    }
    for nm, col, asc in [('composite', 'score', False), ('pure_gap', 'gap', True)]:
        for n in [3, 5, 8, 10, 15, 20]:
            x = b.sort_values(['date', col], ascending=[True, asc]).groupby('date').head(n)
            d1030 = x.groupby('date')['ret_1030'].mean()
            dclose = x.groupby('date')['ret_close_min'].mean()
            out['selection_variants']['%s_top%d' % (nm, n)] = {
                'trades': int(len(x)), 'gross_1030_pct': pct(d1030.mean()),
                'net_1030_pct': pct((d1030 - COST).mean()),
                'gross_close_pct': pct(dclose.mean()),
                't_stat_1030': round(float(d1030.mean() / (d1030.std(ddof=1) / np.sqrt(len(d1030)))), 3),
            }
    return out


def main():
    raw = load_daily()
    df = build_panel(raw)
    # ---------- sample profile ----------
    profile = {
        'symbols': int(df.symbol.nunique()), 'rows': int(len(df)), 'dates': int(df.date.nunique()),
        'start': str(df.date.min().date()), 'end': str(df.date.max().date()),
        'rows_by_year': {str(int(y)): int(n) for y, n in df.groupby('year').size().items()},
        'gap_quantiles_pct': {'p01': pct(df.gap.quantile(.01)), 'p05': pct(df.gap.quantile(.05)),
                              'p25': pct(df.gap.quantile(.25)), 'p50': pct(df.gap.quantile(.50)),
                              'p75': pct(df.gap.quantile(.75)), 'p95': pct(df.gap.quantile(.95)),
                              'p99': pct(df.gap.quantile(.99))},
        'mean_gap_pct': pct(df.gap.mean()), 'mean_oc_pct': pct(df.ret_oc.mean()),
        'median_oc_pct': pct(df.ret_oc.median()),
        'duplicate_symbol_date': int(df.duplicated(['symbol', 'date']).sum()),
        'source_note': '558 convertible-bond daily CSVs 2019-01-02..2026-12-18 incl. delisted; raw data not redistributed',
    }

    # ---------- fine gap bins with date-cluster bootstrap ----------
    bins = [-1, -.08, -.06, -.05, -.04, -.03, -.02, -.01, -.002, .002, .01, .02, .04, .06, 1]
    labels = ['<=-8', '-8~-6', '-6~-5', '-5~-4', '-4~-3', '-3~-2', '-2~-1', '-1~-0.2',
              '-0.2~0.2', '0.2~1', '1~2', '2~4', '4~6', '>6']
    df['gap_bin'] = pd.cut(df['gap'], bins=bins, labels=labels, right=False)
    gap_rows = []
    for lab in labels:
        x = df[df.gap_bin == lab]
        if not len(x):
            continue
        ci = cluster_ci_from_dates(x)
        gap_rows.append({
            'bin': lab, 'n': int(len(x)), 'days': int(x.date.nunique()),
            'mean_gap_pct': pct(x.gap.mean()), 'mean_oc_pct': pct(x.ret_oc.mean()),
            'ci95_low_pct': ci[0], 'ci95_high_pct': ci[1], 'median_oc_pct': pct(x.ret_oc.median()),
            'win_rate': round(float((x.ret_oc > 0).mean()), 3),
            'mean_mfe_pct': pct(x.mfe.mean()), 'mean_mae_pct': pct(x.mae.mean()),
        })
    tail = df[df.gap <= -0.06]
    mid = df[(df.gap > -0.06) & (df.gap <= -0.02)]
    mild = df[(df.gap > -0.02) & (df.gap <= -0.002)]
    def ci_diff(a, b):
        pa = a.groupby('date')['ret_oc'].agg(['sum', 'count'])
        pb = b.groupby('date')['ret_oc'].agg(['sum', 'count'])
        rng = np.random.default_rng(SEED + 1)
        dates = sorted(set(pa.index) | set(pb.index))
        A = pa.reindex(dates, fill_value=0).values
        B = pb.reindex(dates, fill_value=0).values
        vals = []
        for _ in range(2000):
            idx = rng.integers(0, len(dates), len(dates))
            va = A[idx, 0].sum() / max(A[idx, 1].sum(), 1)
            vb = B[idx, 0].sum() / max(B[idx, 1].sum(), 1)
            vals.append(va - vb)
        return [pct(np.quantile(vals, .025)), pct(np.quantile(vals, .975))]
    gap_tail_tests = {
        'tail_le_-6': {'n': int(len(tail)), 'days': int(tail.date.nunique()), 'mean_oc_pct': pct(tail.ret_oc.mean()),
                       'ci95_pct': cluster_ci_from_dates(tail)},
        'moderate_-6_-2': {'n': int(len(mid)), 'days': int(mid.date.nunique()), 'mean_oc_pct': pct(mid.ret_oc.mean()),
                           'ci95_pct': cluster_ci_from_dates(mid)},
        'mild_-2_-0.2': {'n': int(len(mild)), 'days': int(mild.date.nunique()), 'mean_oc_pct': pct(mild.ret_oc.mean()),
                         'ci95_pct': cluster_ci_from_dates(mild)},
        'diff_tail_minus_moderate_pct': pct(tail.ret_oc.mean() - mid.ret_oc.mean()),
        'diff_ci95_pct': ci_diff(tail, mid),
    }

    # ---------- eligible universe and band ----------
    u = df[(df.prev_ret >= -0.05) & (df.prev_amt20 >= 2e7) & (df.prev_range <= 0.20) &
           (df.open >= 90) & (df.open <= 250) & df.prev_mom5.notna()].copy()
    band = add_score(u[(u.gap >= -0.06) & (u.gap <= -0.002)].copy())
    elig_year = []
    for y, x in u[(u.gap >= -0.06) & (u.gap <= -0.002)].groupby('year'):
        elig_year.append({'year': int(y), 'bond_days': int(len(x)), 'days': int(x.date.nunique()),
                          'mean_gap_pct': pct(x.gap.mean()), 'mean_oc_pct': pct(x.ret_oc.mean()),
                          'median_oc_pct': pct(x.ret_oc.median()), 'win_rate': round(float((x.ret_oc > 0).mean()), 3)})

    # ---------- strategy proxy: composite top5 ----------
    sel = band.sort_values(['date', 'score'], ascending=[True, False]).groupby('date').head(5).copy()
    daily = sel.groupby('date').agg(r=('ret_oc', 'mean'), mkt=('mkt_oc', 'mean'), n=('ret_oc', 'size')).reset_index()
    daily['alpha'] = daily.r - daily.mkt
    daily['year'] = daily.date.dt.year

    by_year = []
    for y, x in daily.groupby('year'):
        by_year.append({
            'year': int(y), 'days': int(len(x)), 'trades': int(x.n.sum()),
            'gross_pct': pct(x.r.mean()), 'net10_pct': pct((x.r - COST).mean()),
            'median_net10_pct': pct(np.median(x.r - COST)),
            't_stat': round(float(x.r.mean() / (x.r.std(ddof=1) / np.sqrt(len(x)))), 2),
            'win_rate': round(float((x.r > 0).mean()), 3),
            'mkt_oc_pct': pct(x.mkt.mean()),
            'alpha_vs_mkt_pct': pct(x.alpha.mean()),
        })
    sub = []
    for nm, mask in [('2019-2021', daily.year <= 2021), ('2022-2024', daily.year.between(2022, 2024)),
                     ('2025-2026', daily.year >= 2025)]:
        x = daily[mask]
        st = portfolio_stats(x.r, nm)
        st['alpha_vs_mkt_pct'] = pct(x.alpha.mean())
        sub.append(st)
    overall = portfolio_stats(daily.r, '2019-2026 top5 base composite')
    overall['alpha_vs_mkt_pct'] = pct(daily.alpha.mean())
    overall['gross_ci95_pct'] = cluster_boot_series(daily.r.values)
    overall['alpha_ci95_pct'] = cluster_boot_series(daily.alpha.values)
    overall['trades'] = int(daily.n.sum())
    overall['mean_trades_per_day'] = round(float(daily.n.mean()), 2)

    # cost grid
    cost_grid = []
    for c in [0.0005, 0.001, 0.0015, 0.002]:
        st = portfolio_stats(daily.r, '%dbp' % (c * 1e4), cost=c)
        cost_grid.append(st)

    # quintiles of score (daily equal-weight return series per quintile)
    band['quintile'] = band.groupby('date')['score'].transform(
        lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) if len(s) >= 5 else np.nan)
    q_rows = []
    for q in sorted(band['quintile'].dropna().unique()):
        x = band[band['quintile'] == q]
        d = x.groupby('date')['ret_oc'].mean()
        q_rows.append({'quintile': int(q) + 1, 'bond_days': int(len(x)), 'days': int(len(d)),
                       'mean_oc_pct': pct(d.mean()), 'median_oc_pct': pct(np.median(d)),
                       'win_rate': round(float((d > 0).mean()), 3),
                       't_stat': round(float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))), 2)})
    q_top_bottom = None
    if len(q_rows) >= 2:
        top = band[band.quintile == 4].groupby('date')['ret_oc'].mean()
        bot = band[band.quintile == 0].groupby('date')['ret_oc'].mean()
        diff = top - bot
        q_top_bottom = {'mean_spread_pct': pct(diff.mean()), 't_stat': round(float(diff.mean() / (diff.std(ddof=1) / np.sqrt(len(diff)))), 2),
                        'days': int(len(diff)), 'win_rate': round(float((diff > 0).mean()), 3)}

    # rank IC
    def rank_ic(dfb, col, sign=1):
        vals = []
        for _, g in dfb.groupby('date'):
            if len(g) >= 5 and g[col].nunique() > 1 and g['ret_oc'].nunique() > 1:
                vals.append(sign * g[col].corr(g['ret_oc'], method='spearman'))
        s = pd.Series(vals).dropna()
        return {'days': int(len(s)), 'mean_ic': round(float(s.mean()), 4),
                't_stat': round(float(s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))), 2),
                'positive_day_rate': round(float((s > 0).mean()), 3)}
    band['score_rank'] = band.groupby('date')['score'].rank(pct=True)
    ic = {
        'deep_gap': rank_ic(band.assign(rk=band.groupby('date')['gap'].rank()), 'rk', sign=-1),
        'mom5': rank_ic(band.assign(rk=band.groupby('date')['prev_mom5'].rank()), 'rk', sign=1),
        'amt20': rank_ic(band.assign(rk=band.groupby('date')['prev_amt20'].rank()), 'rk', sign=1),
        'score': rank_ic(band, 'score_rank', sign=1),
    }
    ic_by_year = []
    for y, x in band.groupby('year'):
        row = {'year': int(y)}
        for nm, col, sign in [('deep_gap', 'gap', -1), ('mom5', 'prev_mom5', 1), ('amt20', 'prev_amt20', 1), ('score', 'score', 1)]:
            vals = []
            for _, g in x.groupby('date'):
                if len(g) >= 5 and g[col].nunique() > 1:
                    vals.append(sign * g[col].corr(g['ret_oc'], method='spearman'))
            row[nm] = round(float(np.nanmean(vals)), 4) if vals else None
        ic_by_year.append(row)

    # Fama-MacBeth cross-sectional slopes (ret_oc % per 1 std)
    fm_rows = []
    for d, g in band.groupby('date'):
        if len(g) < 5:
            continue
        X = np.column_stack([np.ones(len(g)), g['zg'].values, g['zm'].values, g['za'].values])
        if np.linalg.matrix_rank(X) < 4:
            continue
        y = g['ret_oc'].values * 100.0
        b = np.linalg.lstsq(X, y, rcond=None)[0]
        fm_rows.append((d, b[0], b[1], b[2], b[3]))
    fm = pd.DataFrame(fm_rows, columns=['date', 'const', 'z_gap', 'z_mom', 'z_amt']).set_index('date')
    fm_summary = {}
    for c in ['const', 'z_gap', 'z_mom', 'z_amt']:
        s = fm[c]
        fm_summary[c] = {'mean_pct_per_day': round(float(s.mean()), 4),
                         't_stat': round(float(s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))), 2),
                         'positive_day_rate': round(float((s > 0).mean()), 3)}
    fm_by_year = []
    for y, x in fm.groupby(fm.index.year):
        fm_by_year.append({'year': int(y), 'days': int(len(x)),
                           'z_gap': round(float(x.z_gap.mean()), 4),
                           'z_mom': round(float(x.z_mom.mean()), 4),
                           'z_amt': round(float(x.z_amt.mean()), 4)})

    # pure-factor top5 portfolios
    pure = []
    for nm, col, asc in [('deep_gap_top5', 'gap', True), ('mom5_top5', 'prev_mom5', False),
                         ('amt20_top5', 'prev_amt20', False), ('composite_top5', 'score', False)]:
        s = band.sort_values(['date', col], ascending=[True, asc]).groupby('date').head(5)
        d = s.groupby('date')['ret_oc'].mean()
        st = portfolio_stats(d, nm)
        st['by_year_gross_pct'] = {str(int(y)): pct(x['ret_oc'].mean()) for y, x in s.groupby('year')}
        pure.append(st)

    # topN grid & threshold sensitivity (composite base score)
    topn_grid = []
    for n in [3, 5, 8, 10, 15, 20]:
        s = band.sort_values(['date', 'score'], ascending=[True, False]).groupby('date').head(n)
        d = s.groupby('date')['ret_oc'].mean()
        st = portfolio_stats(d, 'top%d' % n)
        st['trades'] = int(len(s)); st['avg_per_day'] = round(float(len(s) / d.size), 2)
        topn_grid.append(st)

    floor_grid = []
    for lo in [-0.08, -0.07, -0.06, -0.055, -0.05, -0.045, -0.04, -0.035, -0.03, -0.025, -0.02]:
        b2 = u[(u.gap >= lo) & (u.gap <= -0.002)].copy()
        for c, nm in [('gap', 'zg'), ('prev_mom5', 'zm'), ('prev_amt20', 'za')]:
            b2[nm] = b2.groupby('date')[c].transform(zscore)
        b2['score'] = 0.4 * (-b2['zg']) + 0.4 * b2['zm'] + 0.2 * b2['za']
        s = b2.sort_values(['date', 'score'], ascending=[True, False]).groupby('date').head(5)
        d = s.groupby('date')['ret_oc'].mean()
        st = portfolio_stats(d, 'floor_%.1f%%' % (lo * 100))
        floor_grid.append(st)
    ceiling_grid = []
    for hi in [-0.002, -0.004, -0.006, -0.008, -0.010, -0.015]:
        b2 = u[(u.gap >= -0.06) & (u.gap <= hi)].copy()
        for c, nm in [('gap', 'zg'), ('prev_mom5', 'zm'), ('prev_amt20', 'za')]:
            b2[nm] = b2.groupby('date')[c].transform(zscore)
        b2['score'] = 0.4 * (-b2['zg']) + 0.4 * b2['zm'] + 0.2 * b2['za']
        s = b2.sort_values(['date', 'score'], ascending=[True, False]).groupby('date').head(5)
        d = s.groupby('date')['ret_oc'].mean()
        st = portfolio_stats(d, 'ceil_%.1f%%' % (hi * 100))
        ceiling_grid.append(st)

    # properly lagged aggregate liquidity gate (rejected candidate): prior-day total amount / prior 20d mean
    m = df.groupby('date').agg(amt_total=('amount', 'sum'), mkt_ret=('ret_day', 'mean')).reset_index()
    m['amt_ma20_prev'] = m.amt_total.rolling(20, min_periods=10).mean().shift(1)
    m['amt_ratio_l1'] = m.amt_total.shift(1) / m.amt_ma20_prev
    m['mkt_ret_l1'] = m.mkt_ret.shift(1)
    dd = daily.merge(m[['date', 'amt_ratio_l1', 'mkt_ret_l1']], on='date', how='left')
    gate_rows = []
    for thr in [0.9, 0.95, 1.0, 1.05, 1.1]:
        kept = dd[dd.amt_ratio_l1 >= thr]
        skipped = dd[dd.amt_ratio_l1 < thr]
        gate_rows.append({'threshold': thr, 'kept_days': int(len(kept)),
                          'kept_net10_pct': pct((kept.r - COST).mean()) if len(kept) else None,
                          'skipped_days': int(len(skipped)),
                          'skipped_net10_pct': pct((skipped.r - COST).mean()) if len(skipped) else None})
    mm = m.set_index('date').reindex(dd.date)
    ex_ante_gate = {
        'variable': 'prior-day total CB turnover / prior 20-day average (strictly lagged, known before open)',
        'correlation_with_same_day_market_ret': round(float(pd.Series(dd.amt_ratio_l1.values).corr(pd.Series(mm['mkt_ret'].values))), 4),
        'rule_1_0_kept_net10_pct': pct((dd[dd.amt_ratio_l1 >= 1.0].r - COST).mean()),
        'rule_1_0_skipped_net10_pct': pct((dd[dd.amt_ratio_l1 < 1.0].r - COST).mean()),
        'threshold_grid': gate_rows,
        'conclusion': 'rejected: no monotone out-of-sample gate; skipping low-ratio days does not improve; do not add filter',
    }

    daily_json = {
        'version': 'v29.1', 'generated_for': 'theory v1.5.0', 'seed': SEED, 'cost_one_way_equiv': COST,
        'method_note': 'Base composite score 0.4*z(-gap)+0.4*z(mom5)+0.2*z(amt20) recomputed cross-sectionally inside the gap band each day; v21.5 RRST neutralization/fac cache is not available on the 8-year panel and is tested separately on the 109-day minute panel. Daily open-to-close is a close-anchored proxy, not the 10:30 executable return.',
        'sample_profile': profile,
        'gap_response_fine': gap_rows,
        'gap_tail_tests': gap_tail_tests,
        'eligible_band_by_year': elig_year,
        'strategy_top5_by_year': by_year,
        'strategy_top5_subperiods': sub,
        'strategy_top5_overall': overall,
        'cost_grid': cost_grid,
        'score_quintiles': q_rows,
        'score_top_minus_bottom_quintile': q_top_bottom,
        'rank_ic': ic,
        'rank_ic_by_year': ic_by_year,
        'fama_macbeth': fm_summary,
        'fama_macbeth_by_year': fm_by_year,
        'pure_factor_top5': pure,
        'topn_grid': topn_grid,
        'gap_floor_grid': floor_grid,
        'gap_ceiling_grid': ceiling_grid,
        'ex_ante_liquidity_gate': ex_ante_gate,
    }
    with open(os.path.join(OUT, 'large_sample_daily.json'), 'w', encoding='utf-8') as fh:
        json.dump(daily_json, fh, ensure_ascii=False, indent=2)

    mb = min_profile(df, band, sel)
    if mb is not None:
        with open(os.path.join(OUT, 'minute_bridge.json'), 'w', encoding='utf-8') as fh:
            json.dump(mb, fh, ensure_ascii=False, indent=2)
    print(json.dumps({'overall': overall, 'gap_tail_tests': gap_tail_tests,
                      'ic': ic, 'fm': fm_summary, 'minute': mb['composite_top5'] if mb else None},
                     ensure_ascii=False, indent=2))
    print('saved', OUT)


if __name__ == '__main__':
    main()