# coding=utf-8
"""v36 锚定弹性异质性检验：985 只转债 × 900 只正股，H31 的探索性日线代理检验。

公开仓库不存原始行情。运行前设置：
  CB_DAILY_DIR  —— 可转债日线 CSV 目录
  CB_STOCK_DIR  —— 正股日线 CSV 目录（文件名六位代码）
  CB_STOCK_MAP  —— 转债代码到正股代码映射（默认 research/v35/cb_stock_map.csv）

核心对象：
  lambda_i,t = 过去 60 个交易日的可转债日收益对正股日收益的滚动 Beta，
               至少 40 个有效观测，整体滞后 1 日，截断到 [0, 1.5]。
  A = -gap_CB > 0；u = gap_stock；D = A + u；B = |D|。
  u_eff = lambda * u；D_eff = A + lambda * u；B_eff = |D_eff|。

H31（全部 B 级探索性日线代理，不是因果识别，不修改生产）：
  H31a 锚定加载：u 对盘中收益的斜率随 lambda 上升（u*lambda_c > 0）。
  H31b 条件斜率：在控制 u 后，A 的斜率随 lambda 上升（A*lambda_c > 0）。
  H31c 有效分歧：B 的负溢价集中在高 lambda 券（B*lambda_c < 0）；
                 B_eff 比原始 B 有更高的横截面拟合度。
"""
from __future__ import print_function

import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v36')
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, HERE)
import large_sample_v30 as L
import fundamental_split_v34 as V

SEED = 20261222
U_LIMIT = 0.11
MIN_DAY_N = 10
STUDY_START = '2019-01-01'
STUDY_END = '2026-12-18'
BETA_WIN = 60
BETA_MIN = 40
BETA_LO = 0.0
BETA_HI = 1.5
LAM_CENTER = 0.5


def pct(x):
    return round(float(x) * 100.0, 4)


def add_rolling_beta(cb_df, stocks, win=BETA_WIN, minp=BETA_MIN):
    """用 t-1 及之前的日收益估计转债对正股的滚动 Beta，严禁使用当日信息。"""
    cb = cb_df[['symbol', 'cb_code', 'stock', 'date', 'ret_day']].copy()
    st = stocks[['stock', 'date', 'close', 'pre_close', 'sgap']].copy()
    st['sret'] = st['close'] / st['pre_close'] - 1.0
    st = st.replace([np.inf, -np.inf], np.nan).dropna(subset=['sret'])
    st['sret'] = st['sret'].clip(-0.20, 0.20)
    m = cb.merge(st[['stock', 'date', 'sret', 'sgap']], on=['stock', 'date'], how='inner')
    m = m.replace([np.inf, -np.inf], np.nan).dropna(subset=['ret_day', 'sret'])
    m['cbre'] = m['ret_day'].clip(-0.20, 0.20)
    m = m.sort_values(['symbol', 'date']).reset_index(drop=True)
    betas = np.full(len(m), np.nan)
    r2s = np.full(len(m), np.nan)
    for _, idx in m.groupby('symbol', sort=False).groups.items():
        g = m.loc[idx]
        x = g['sret']
        y = g['cbre']
        cov = y.rolling(win, min_periods=minp).cov(x).shift(1)
        var = x.rolling(win, min_periods=minp).var().shift(1)
        b = cov / var.where(var > 1e-12)
        c = y.rolling(win, min_periods=minp).corr(x).shift(1)
        betas[idx] = b.values
        r2s[idx] = (c ** 2).values
    m['lam_raw'] = betas
    m['beta_r2'] = r2s
    m['lam'] = m['lam_raw'].clip(BETA_LO, BETA_HI)
    return m[['symbol', 'date', 'lam_raw', 'lam', 'beta_r2', 'sgap']]


def fm_series(band, cols):
    rows = []
    r2s = []
    dates = []
    for dt, g in band.groupby('date'):
        if len(g) < MIN_DAY_N:
            continue
        y = g['r'].values.astype(float)
        mats = []
        for c in cols:
            if c == 'const':
                mats.append(np.ones(len(g)))
            else:
                mats.append(g[c].values.astype(float))
        X = np.column_stack(mats)
        if np.linalg.matrix_rank(X) < X.shape[1]:
            continue
        beta = np.linalg.lstsq(X, y, rcond=None)[0]
        e = y - X @ beta
        ss = float(np.sum((y - y.mean()) ** 2))
        r2s.append(1.0 - float(e @ e) / ss if ss > 0 else np.nan)
        dates.append(dt)
        rows.append((dt,) + tuple(beta))
    ser = pd.DataFrame(rows, columns=['date'] + cols).set_index('date')
    return ser, pd.Series(r2s, index=dates), (float(np.nanmean(r2s)) if r2s else None)


def summarize_fm(ser, r2):
    out = {}
    for c in ser.columns:
        out[c] = V.nw_mean(ser[c].values)
    out['r2_mean'] = round(float(r2), 4) if r2 is not None else None
    out['n_days'] = int(len(ser))
    return out


def compare_r2(ser_a, r2_a, ser_b, r2_b):
    common = r2_a.index.intersection(r2_b.index)
    d = (r2_b.loc[common] - r2_a.loc[common]).dropna()
    st = V.nw_mean(d.values)
    return {
        'common_days': int(len(common)),
        'r2_a': round(float(r2_a.loc[common].mean()), 4),
        'r2_b': round(float(r2_b.loc[common].mean()), 4),
        'r2_diff_b_minus_a_pct': round(float(d.mean() * 100.0), 4),
        'r2_diff_nw_t': st['nw_t'],
    }


def quintile_slopes(band, by_col, sort_col, nq=5, vars_=('A', 'u')):
    bx = band.copy()
    bx['grp'] = bx.groupby('date')[sort_col].transform(
        lambda s: pd.qcut(s.rank(method='first', ascending=True), nq, labels=False)
        if len(s) >= nq else np.nan)
    out = {}
    for q in range(nq):
        gq = bx[bx['grp'] == q]
        specs = {
            'A_u': ['const', 'A', 'u'],
            'A_B': ['const', 'A', 'B'],
            'A_Beff': ['const', 'A', 'B_eff'],
        }
        if 'lam_c' in bx.columns:
            specs['A_u_lambda'] = ['const', 'A', 'u', 'lam_c', 'Axlam', 'uxlam']
        res = {'n_rows': int(len(gq)), 'n_days': int(gq['date'].nunique())}
        for name, cols in specs.items():
            sub = gq.dropna(subset=[c for c in cols if c != 'const'])
            ser, _, r2 = fm_series(sub, cols)
            res[name] = summarize_fm(ser, r2) if len(ser) else None
        out['Q%d' % q] = res
    return out, bx


def two_by_two_sort(band, sort_second, first='lam', first_name='Lam'):
    """每日按 first、sort_second 各自中位数切成 2x2，每格内取 A 前 5 只。"""
    recs = []
    for dt, g in band.groupby('date'):
        if len(g) < 20:
            continue
        lam_med = g[first].median()
        sec_med = g[sort_second].median()
        for lo in (0, 1):  # 0 low, 1 high
            for so in (0, 1):
                gg = g[((g[first] >= lam_med) if lo else (g[first] < lam_med)) &
                       ((g[sort_second] >= sec_med) if so else (g[sort_second] < sec_med))]
                if len(gg) == 0:
                    continue
                top = gg.sort_values('A', ascending=False).head(min(5, len(gg)))
                recs.append((dt, lo, so, float(top['ret_oc'].mean()) * 100.0,
                             float(gg['ret_oc'].mean()) * 100.0, int(len(gg))))
    z = pd.DataFrame(recs, columns=['date', 'lo', 'so', 'top', 'band', 'n']).pivot(
        index='date', columns=['lo', 'so'], values=['top', 'band'])
    out = {}
    ex = {}
    for lo in (0, 1):
        for so in (0, 1):
            key = '%s_%s' % ('High' + first_name if lo else 'Low' + first_name,
                             'High' + sort_second if so else 'Low' + sort_second)
            t = z['top'][(lo, so)]
            b = z['band'][(lo, so)]
            e = (t - b).dropna()
            ex[(lo, so)] = e
            out[key] = {
                'top_gross_pct': pct(t.mean() / 100.0),
                'cell_band_pct': pct(b.mean() / 100.0),
                'excess_pct': pct(e.mean() / 100.0),
                'excess_nw_t': V.nw_mean(e.values)['nw_t'],
                'n_days': int(t.notna().sum()),
            }
    for lo in (0, 1):
        d = (ex[(lo, 1)] - ex[(lo, 0)]).dropna()
        out['%s_HighMinusLow' % ('High' + first_name if lo else 'Low' + first_name)] = {
            'excess_diff_pct': pct(d.mean() / 100.0),
            'nw_t': V.nw_mean(d.values)['nw_t'], 'n_days': int(len(d)),
        }
    did = (ex[(1, 1)] - ex[(1, 0)] - ex[(0, 1)] + ex[(0, 0)]).dropna()
    out['DiD_High%s_minus_Low%s' % (first_name, first_name)] = {
        'excess_diff_pct': pct(did.mean() / 100.0),
        'nw_t': V.nw_mean(did.values)['nw_t'], 'n_days': int(len(did)),
    }
    return out


def prepare_band(df, beta):
    merged = df.merge(beta, on=['symbol', 'date'], how='left')
    u = merged[(merged.prev_ret >= -0.05) & (merged.prev_amt20 >= 2e7) &
               (merged.prev_range <= 0.20) & (merged.pre_close >= 90) &
               (merged.pre_close <= 250) & merged.prev_mom5.notna()].copy()
    band_all = u[(u.gap >= -0.06) & (u.gap <= -0.002)].copy()
    band0 = band_all[band_all.sgap.abs() <= U_LIMIT].copy()
    band0 = band0[(band0.date >= STUDY_START) & (band0.date <= STUDY_END)].copy()
    band0['A'] = -band0['gap'] * 100.0
    band0['u'] = band0['sgap'] * 100.0
    band0['D'] = band0['A'] + band0['u']
    band0['B'] = band0['D'].abs()
    band0['r'] = band0['ret_oc'] * 100.0
    band0['log_amt'] = np.log(band0['prev_amt20'])
    band0['mom5'] = band0['prev_mom5']
    band0['rng'] = band0['prev_range']
    band0['pc'] = band0['pre_close']
    bl = band0.dropna(subset=['lam']).copy()
    bl['lam_c'] = bl['lam'] - LAM_CENTER
    bl['Axlam'] = bl['A'] * bl['lam_c']
    bl['uxlam'] = bl['u'] * bl['lam_c']
    bl['Bxlam'] = bl['B'] * bl['lam_c']
    bl['u_eff'] = bl['lam'] * bl['u']
    bl['D_eff'] = bl['A'] + bl['u_eff']
    bl['B_eff'] = bl['D_eff'].abs()
    bl['B_eff_x_lam'] = bl['B_eff'] * bl['lam_c']
    pc_med = bl.groupby('date')['pc'].transform('median')
    bl['pc_c'] = (bl['pc'] - pc_med) / 10.0
    bl['Apc'] = bl['A'] * bl['pc_c']
    bl['upc'] = bl['u'] * bl['pc_c']
    bl['Bpc'] = bl['B'] * bl['pc_c']
    bl['mom5x'] = bl['mom5'] * bl['lam_c']
    bl['log_amtx'] = bl['log_amt'] * bl['lam_c']
    bl['rngx'] = bl['rng'] * bl['lam_c']
    bl['pcx'] = bl['pc'] * bl['lam_c']
    bl['cnt'] = bl.groupby('date')['A'].transform('size')
    b = bl[bl['cnt'] >= MIN_DAY_N].copy()
    return band_all, band0, bl, b


def main():
    stock_dir = os.environ.get('CB_STOCK_DIR', '')
    map_path = os.environ.get('CB_STOCK_MAP', os.path.join(ROOT, 'research', 'v35', 'cb_stock_map.csv'))
    df = L.load_daily()
    code_map = V.load_mapping(map_path)
    df['cb_code'] = df['symbol'].str.split('.').str[-1].str.zfill(6)
    df['stock'] = df['cb_code'].map(code_map)
    st = V.load_stocks(stock_dir)
    beta = add_rolling_beta(df, st)
    band_all, band0, band_with_lam, b = prepare_band(df, beta)

    specs = {
        'M1_raw_au': ['const', 'A', 'u'],
        'M2_anchor_loading': ['const', 'A', 'u', 'lam_c', 'Axlam', 'uxlam'],
        'M3_anchor_loading_plain_controls': ['const', 'A', 'u', 'lam_c', 'Axlam', 'uxlam',
                                             'mom5', 'log_amt', 'rng', 'pc'],
        'M3b_anchor_loading_full_controls': ['const', 'A', 'u', 'lam_c', 'Axlam', 'uxlam',
                                             'mom5', 'log_amt', 'rng', 'pc',
                                             'mom5x', 'log_amtx', 'rngx', 'pcx'],
        'M4_raw_B_plain': ['const', 'A', 'B', 'lam_c', 'Axlam'],
        'M5_raw_B_inter': ['const', 'A', 'B', 'lam_c', 'Axlam', 'Bxlam'],
        'M5b_raw_B_inter_controls': ['const', 'A', 'B', 'lam_c', 'Axlam', 'Bxlam',
                                     'mom5', 'log_amt', 'rng', 'pc'],
        'M6_eff_B_plain': ['const', 'A', 'B_eff', 'lam_c', 'Axlam'],
        'M7_eff_B_inter': ['const', 'A', 'B_eff', 'lam_c', 'Axlam', 'B_eff_x_lam'],
        'M8_raw_u_scale': ['const', 'A', 'u', 'lam_c', 'Axlam'],
        'M9_eff_u_scale': ['const', 'A', 'u_eff', 'lam_c', 'Axlam'],
    }
    fm, ser, r2s = {}, {}, {}
    for name, cols in specs.items():
        ser[name], r2s[name], r2_mean = fm_series(b, cols)
        fm[name] = summarize_fm(ser[name], r2_mean)

    # 价格水位作为横截面股权属性代理（前一交易日收盘价，日度去中位数，每 10 元）
    # 高价格转债更偏股权属性，低价格转债更偏纯债属性。
    pc_specs = {
        'P1_A_u_price': ['const', 'A', 'u', 'pc_c', 'Apc', 'upc'],
        'P2_A_u_price_controls': ['const', 'A', 'u', 'pc_c', 'Apc', 'upc',
                                  'mom5', 'log_amt', 'rng'],
        'P3_A_B_price': ['const', 'A', 'B', 'pc_c', 'Apc', 'Bpc'],
        'P4_A_B_price_controls': ['const', 'A', 'B', 'pc_c', 'Apc', 'Bpc',
                                  'mom5', 'log_amt', 'rng'],
        'P5_A_Beff_price': ['const', 'A', 'B_eff', 'pc_c', 'Apc'],
        'P6_A_ueff_price': ['const', 'A', 'u_eff', 'pc_c', 'Apc'],
    }
    fm_pc = {}
    for name, cols in pc_specs.items():
        s1, _, r21 = fm_series(b, cols)
        fm_pc[name] = summarize_fm(s1, r21)
    pc_quint, _ = quintile_slopes(b, 'grp', 'pc', 5)
    sort_price_B = two_by_two_sort(b, 'B', first='pc', first_name='Price')
    sort_price_Beff = two_by_two_sort(b, 'B_eff', first='pc', first_name='Price')

    # 按 lambda 五等分的条件回归
    lam_quint, bx = quintile_slopes(b, 'lam', 'lam', 5)
    # 2x2 双排序：lambda × B / lambda × B_eff
    sort_B = two_by_two_sort(b, 'B')
    sort_Beff = two_by_two_sort(b, 'B_eff')

    # 稳健性：120 日滚动 Beta（至少 80 个有效观测）
    beta120 = add_rolling_beta(df, st, win=120, minp=80)
    _, band0_120, bl120, b120 = prepare_band(df, beta120)
    rob_specs = {
        'M2_anchor_loading': specs['M2_anchor_loading'],
        'M3_anchor_loading_plain_controls': specs['M3_anchor_loading_plain_controls'],
        'M5_raw_B_inter': specs['M5_raw_B_inter'],
        'M5b_raw_B_inter_controls': specs['M5b_raw_B_inter_controls'],
    }
    rob_fm = {}
    for name, cols in rob_specs.items():
        s1, _, r21 = fm_series(b120, cols)
        rob_fm[name] = summarize_fm(s1, r21)
    rob_sort = two_by_two_sort(b120, 'B')
    robustness_beta120 = {
        'sample': {
            'band_rows_with_lambda': int(len(bl120)),
            'fm_rows': int(len(b120)),
            'fm_days': int(b120['date'].nunique()),
            'start': str(b120['date'].min().date()),
            'end': str(b120['date'].max().date()),
            'lam_raw_p50': round(float(np.nanpercentile(bl120['lam_raw'], 50)), 4),
        },
        'fm_models': rob_fm,
        'two_by_two_lambda_B': rob_sort,
    }

    # 年度稳定性：核心交互项
    years = {}
    price_years = {}
    for y in sorted(set(b['date'].dt.year.unique())):
        gy = b[b['date'].dt.year == y]
        entry = {'n_rows': int(len(gy)), 'n_days': int(gy['date'].nunique())}
        s2, _, _ = fm_series(gy, specs['M2_anchor_loading'])
        s4, _, _ = fm_series(gy, specs['M5_raw_B_inter'])
        if len(s2):
            entry['uxlam'] = round(float(s2['uxlam'].mean()), 4)
            entry['uxlam_t'] = V.nw_mean(s2['uxlam'].values)['nw_t']
            entry['Axlam'] = round(float(s2['Axlam'].mean()), 4)
            entry['Axlam_t'] = V.nw_mean(s2['Axlam'].values)['nw_t']
        if len(s4):
            entry['Bxlam'] = round(float(s4['Bxlam'].mean()), 4)
            entry['Bxlam_t'] = V.nw_mean(s4['Bxlam'].values)['nw_t']
        years[str(int(y))] = entry
        pentry = {'n_rows': int(len(gy)), 'n_days': int(gy['date'].nunique())}
        sp1, _, _ = fm_series(gy, pc_specs['P1_A_u_price'])
        sp3, _, _ = fm_series(gy, pc_specs['P3_A_B_price'])
        if len(sp1):
            pentry['upc'] = round(float(sp1['upc'].mean()), 4)
            pentry['upc_t'] = V.nw_mean(sp1['upc'].values)['nw_t']
            pentry['Apc'] = round(float(sp1['Apc'].mean()), 4)
            pentry['Apc_t'] = V.nw_mean(sp1['Apc'].values)['nw_t']
        if len(sp3):
            pentry['Bpc'] = round(float(sp3['Bpc'].mean()), 4)
            pentry['Bpc_t'] = V.nw_mean(sp3['Bpc'].values)['nw_t']
        sort_py = two_by_two_sort(gy, 'B', first='pc', first_name='Price')
        if 'DiD_HighPrice_minus_LowPrice' in sort_py:
            pentry['DiD'] = sort_py['DiD_HighPrice_minus_LowPrice']
        price_years[str(int(y))] = pentry

    raw_lam = band_with_lam['lam_raw'].values
    sample = {
        'cb_daily_rows': int(len(df)), 'cb_bonds': int(df.symbol.nunique()),
        'mapped_stocks': int(len(set(code_map.values()))),
        'band_rows_before_u_filter': int(len(band_all)),
        'band_rows_u_filter': int(len(band0)),
        'band_rows_with_lambda': int(len(band_with_lam)),
        'lambda_coverage_pct': round(100.0 * len(band_with_lam) / max(1, len(band0)), 2),
        'fm_rows': int(len(b)), 'fm_days': int(b.date.nunique()),
        'start': str(b.date.min().date()), 'end': str(b.date.max().date()),
        'lam_raw_mean': round(float(np.nanmean(raw_lam)), 4),
        'lam_raw_p10': round(float(np.nanpercentile(raw_lam, 10)), 4),
        'lam_raw_p50': round(float(np.nanpercentile(raw_lam, 50)), 4),
        'lam_raw_p90': round(float(np.nanpercentile(raw_lam, 90)), 4),
        'lam_clip_lo_share_pct': round(100.0 * float((raw_lam < BETA_LO).mean()), 2),
        'lam_clip_hi_share_pct': round(100.0 * float((raw_lam > BETA_HI).mean()), 2),
        'beta_r2_mean': round(float(np.nanmean(band_with_lam['beta_r2'])), 4),
        'mean_A_pct': round(float(band_with_lam['A'].mean()), 4),
        'mean_u_pct': round(float(band_with_lam['u'].mean()), 4),
        'mean_B_pct': round(float(band_with_lam['B'].mean()), 4),
        'mean_Beff_pct': round(float(band_with_lam['B_eff'].mean()), 4),
        'corr_lam_A': round(float(band_with_lam['lam'].corr(band_with_lam['A'])), 4),
        'corr_lam_u': round(float(band_with_lam['lam'].corr(band_with_lam['u'])), 4),
        'corr_lam_B': round(float(band_with_lam['lam'].corr(band_with_lam['B'])), 4),
        'corr_lam_ret': round(float(band_with_lam['lam'].corr(band_with_lam['ret_oc'])), 4),
    }
    h31 = {
        'uxlam_M2': fm['M2_anchor_loading']['uxlam'],
        'Axlam_M2': fm['M2_anchor_loading']['Axlam'],
        'uxlam_M3_plain_controls': fm['M3_anchor_loading_plain_controls']['uxlam'],
        'Axlam_M3_plain_controls': fm['M3_anchor_loading_plain_controls']['Axlam'],
        'Bxlam_M5b_controls': fm['M5b_raw_B_inter_controls']['Bxlam'],
        'Bxlam_M5': fm['M5_raw_B_inter']['Bxlam'],
        'B_eff_M6': fm['M6_eff_B_plain']['B_eff'],
        'B_raw_M4': fm['M4_raw_B_plain']['B'],
        'raw_u_vs_eff_u_r2': compare_r2(ser['M8_raw_u_scale'], r2s['M8_raw_u_scale'],
                                        ser['M9_eff_u_scale'], r2s['M9_eff_u_scale']),
        'raw_B_vs_eff_B_r2': compare_r2(ser['M4_raw_B_plain'], r2s['M4_raw_B_plain'],
                                        ser['M6_eff_B_plain'], r2s['M6_eff_B_plain']),
    }
    out = {
        'version': 'v36.0', 'generated_for': 'theory v2.5.0', 'seed': SEED,
        'method_note': 'B-level exploratory daily close-anchor proxy; lambda is prior 60-day '
                       'rolling beta of CB close-to-close return on stock return (min 40 obs, '
                       'lagged 1 day, clipped [0,1.5]); 120-day beta robustness included; '
                       'Fama-MacBeth with Newey-West(5); no causal identification; not a production signal.',
        'sample_profile': sample,
        'fm_models': fm,
        'lambda_quintile_models': lam_quint,
        'two_by_two_lambda_B': sort_B,
        'two_by_two_lambda_Beff': sort_Beff,
        'price_proxy_models': fm_pc,
        'price_quintile_models': pc_quint,
        'two_by_two_price_B': sort_price_B,
        'two_by_two_price_Beff': sort_price_Beff,
        'by_year': years,
        'price_by_year': price_years,
        'h31_summary': h31,
        'price_proxy_summary': {
            'P1_upc': fm_pc['P1_A_u_price']['upc'],
            'P2_upc_controls': fm_pc['P2_A_u_price_controls']['upc'],
            'P3_Bpc': fm_pc['P3_A_B_price']['Bpc'],
            'P4_Bpc_controls': fm_pc['P4_A_B_price_controls']['Bpc'],
            'DiD_Price_B': sort_price_B['DiD_HighPrice_minus_LowPrice'],
        },
        'robustness_beta120': robustness_beta120,
    }
    with open(os.path.join(OUT, 'anchor_elasticity_v36.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print('v36 done:', json.dumps({'sample': sample, 'h31': h31}, ensure_ascii=False))
    print('M2:', json.dumps(fm['M2_anchor_loading'], ensure_ascii=False))
    print('M3a:', json.dumps(fm['M3_anchor_loading_plain_controls'], ensure_ascii=False))
    print('M5b:', json.dumps(fm['M5b_raw_B_inter_controls'], ensure_ascii=False))
    print('rob120:', json.dumps({'M2_uxlam': rob_fm['M2_anchor_loading'].get('uxlam'),
                                 'M3a_uxlam': rob_fm['M3_anchor_loading_plain_controls'].get('uxlam'),
                                 'M5b_Bxlam': rob_fm['M5b_raw_B_inter_controls'].get('Bxlam'),
                                 'DiD': rob_sort.get('DiD_HighLam_minus_LowLam')}, ensure_ascii=False))
    print('price:', json.dumps({'P1_upc': fm_pc['P1_A_u_price'].get('upc'),
                                'P2_upc': fm_pc['P2_A_u_price_controls'].get('upc'),
                                'P3_Bpc': fm_pc['P3_A_B_price'].get('Bpc'),
                                'P4_Bpc': fm_pc['P4_A_B_price_controls'].get('Bpc'),
                                'DiD': sort_price_B.get('DiD_HighPrice_minus_LowPrice')}, ensure_ascii=False))


if __name__ == '__main__':
    main()