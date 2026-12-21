# coding=utf-8
"""v35 分歧锚边界检验：985 只转债 × 900 只正股，H30 的探索性日线代理检验。

公开仓库不存原始行情。运行前设置：
  CB_DAILY_DIR  —— 可转债日线 CSV 目录
  CB_STOCK_DIR  —— 正股日线 CSV 目录
  CB_STOCK_MAP  —— 可转债代码到正股代码的映射 CSV（默认 research/v35/cb_stock_map.csv）

定义：
  A = -gap_CB > 0（转债低开深度，百分点）
  u = gap_stock（正股开盘跳空，百分点）
  D = u + A = gap_stock - gap_CB（股债开盘分歧，百分点）
  B = |D|（绝对分歧）

检验 H30：
  H30a 水平：控制 A 后，B 越高，收盘相对开盘收益越低。
  H30b 条件斜率：A 的条件斜率随 B 呈单峰，在最高 B 组趋近于零。
  H30c 选择溢价：按 B 五等分，组内取 A 前 5 只，相对同组候选带的超额随 B 收窄。

方法沿用 v34：生产口径候选带，|u| <= 11%，每日至少 10 只候选，
Fama--MacBeth 日度横截面回归，Newey--West(5)。全部为收盘锚定 B 级探索性证据。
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
OUT = os.path.join(ROOT, 'research', 'v35')
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, HERE)
import large_sample_v30 as L
import fundamental_split_v34 as V

SEED = 20261221
U_LIMIT = 0.11
MIN_DAY_N = 10
STUDY_START = '2019-01-01'
STUDY_END = '2026-12-18'


def pct(x):
    return round(float(x) * 100.0, 4)


def fm_series(band, cols):
    rows = []
    r2s = []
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
        rows.append((dt,) + tuple(beta))
    return pd.DataFrame(rows, columns=['date'] + cols).set_index('date'), float(np.nanmean(r2s)) if r2s else None


def summarize_fm(ser, r2):
    out = {}
    for c in ser.columns:
        out[c] = V.nw_mean(ser[c].values)
    out['r2_mean'] = round(float(r2), 4) if r2 is not None else None
    out['n_days'] = int(len(ser))
    return out


def double_sort(band, sort_var, nq=5, topn=5, ascending=True):
    bx = band.copy()
    bx['grp'] = bx.groupby('date')[sort_var].transform(
        lambda s: pd.qcut(s.rank(method='first', ascending=ascending), nq, labels=False)
        if len(s) >= nq else np.nan)
    recs = []
    for dt, g in bx.dropna(subset=['grp']).groupby('date'):
        for q in range(nq):
            gg = g[g['grp'] == q]
            if len(gg) == 0:
                continue
            top = gg.sort_values('A', ascending=False).head(min(topn, len(gg)))
            recs.append((dt, int(q), float(top['ret_oc'].mean()),
                         float(gg['ret_oc'].mean()), int(len(top)), int(len(gg))))
    z = pd.DataFrame(recs, columns=['date', 'q', 'top', 'band', 'ntop', 'n']).pivot(
        index='date', columns='q', values=['top', 'band'])
    return bx, z


def summarize_sort(z, nq=5):
    out = {}
    for q in range(nq):
        ex = (z['top'][q] - z['band'][q]).dropna()
        out['Q%d' % q] = {
            'top_gross_pct': pct(z['top'][q].mean()),
            'band_gross_pct': pct(z['band'][q].mean()),
            'excess_pct': pct(ex.mean()),
            'excess_nw_t': V.nw_mean(ex.values)['nw_t'],
            'n_days': int(z['top'][q].notna().sum()),
        }
    return out


def sort_diffs(z, pairs):
    out = {}
    for label, a, b in pairs:
        ga = (z['top'][a] - z['top'][b]).dropna()
        ex = ((z['top'][a] - z['band'][a]) - (z['top'][b] - z['band'][b])).dropna()
        out[label] = {
            'top_gross_diff_pct': pct(ga.mean()),
            'top_gross_nw_t': V.nw_mean(ga.values)['nw_t'],
            'excess_diff_pct': pct(ex.mean()),
            'excess_nw_t': V.nw_mean(ex.values)['nw_t'],
            'n_days': int(len(ga)),
        }
    return out


def main():
    daily_dir = os.environ.get('CB_DAILY_DIR', '')
    stock_dir = os.environ.get('CB_STOCK_DIR', '')
    map_path = os.environ.get('CB_STOCK_MAP', os.path.join(OUT, 'cb_stock_map.csv'))
    df = L.load_daily()
    code_map = V.load_mapping(map_path)
    df['cb_code'] = df['symbol'].str.split('.').str[-1].str.zfill(6)
    df['stock'] = df['cb_code'].map(code_map)
    st = V.load_stocks(stock_dir)
    merged = df.merge(st[['stock', 'date', 'sgap']], on=['stock', 'date'], how='inner')

    u = merged[(merged.prev_ret >= -0.05) & (merged.prev_amt20 >= 2e7) &
               (merged.prev_range <= 0.20) & (merged.pre_close >= 90) &
               (merged.pre_close <= 250) & merged.prev_mom5.notna()].copy()
    band_all = u[(u.gap >= -0.06) & (u.gap <= -0.002)].copy()
    band = band_all[band_all.sgap.abs() <= U_LIMIT].copy()
    band = band[(band.date >= STUDY_START) & (band.date <= STUDY_END)].copy()
    band['A'] = -band['gap'] * 100.0
    band['u'] = band['sgap'] * 100.0
    band['D'] = band['A'] + band['u']
    band['absD'] = band['D'].abs()
    band['r'] = band['ret_oc'] * 100.0
    band['log_amt'] = np.log(band['prev_amt20'])
    band['mom5'] = band['prev_mom5']
    band['rng'] = band['prev_range']
    band['pc'] = band['pre_close']
    band['u2'] = band['u'] ** 2
    band['AD'] = band['A'] * band['absD'] / 100.0
    band['cnt'] = band.groupby('date')['A'].transform('size')
    b = band[band['cnt'] >= MIN_DAY_N].copy()

    specs = {
        'M1_raw': ['const', 'A'],
        'M2_A_u': ['const', 'A', 'u'],
        'M3_A_u_characteristics': ['const', 'A', 'u', 'mom5', 'log_amt', 'rng', 'pc'],
        'M6_A_absD': ['const', 'A', 'absD'],
        'M7_A_absD_characteristics': ['const', 'A', 'absD', 'mom5', 'log_amt', 'rng', 'pc'],
        'M8_A_u_absD_characteristics': ['const', 'A', 'u', 'absD', 'mom5', 'log_amt', 'rng', 'pc'],
        'M9_A_absD_interaction_characteristics': ['const', 'A', 'absD', 'AD', 'mom5', 'log_amt', 'rng', 'pc'],
        'M10_A_u_quadratic': ['const', 'A', 'u', 'u2'],
    }
    fm, fmser = {}, {}
    for name, cols in specs.items():
        ser, r2 = fm_series(b, cols)
        fmser[name] = ser
        fm[name] = summarize_fm(ser, r2)

    # 绝对分歧五等分：主表（前 5）、前 3/前 10 稳健性
    _, z5 = double_sort(b, 'absD', 5, 5)
    quint5 = summarize_sort(z5)
    diffs = sort_diffs(z5, [('Q4_minus_Q0', 4, 0), ('Q4_minus_Q2', 4, 2), ('Q4_minus_Q3', 4, 3)])
    topn_out = {}
    for n in (3, 5, 10):
        _, zn = double_sort(b, 'absD', 5, n)
        topn_out['top%d' % n] = summarize_sort(zn)

    # 有符号分歧 D 五等分，检查两端是否同时收缩
    _, zD = double_sort(b, 'D', 5, 5, ascending=True)
    signed_D = summarize_sort(zD)

    # 各 B 组内的 A 条件斜率（日度横截面 OLS，取均值与 NW t）
    bx, _ = double_sort(b, 'absD', 5, 5)
    slopes = {}
    for q in range(5):
        vals = []
        for dt, g in bx[bx['grp'] == q].groupby('date'):
            if len(g) < 5:
                continue
            x, y = g['A'].values, g['r'].values
            if np.std(x) < 1e-9:
                continue
            vals.append(float(np.polyfit(x, y, 1)[0]))
        st_ = V.nw_mean(np.array(vals))
        slopes['Q%d' % q] = {'slope': round(st_['mean'], 4), 'nw_t': st_['nw_t'], 'n_days': st_['n_days']}

    # 年度：Q4-Q0 毛收益差与超额差；H30a 方向年数
    years = {}
    for y in sorted(set(b['date'].dt.year.unique())):
        zy = z5[z5.index.year == y]
        entry = {'n_days': int(b.loc[b['date'].dt.year == y, 'date'].nunique())}
        if 0 in zy['top'].columns and 4 in zy['top'].columns:
            ga = (zy['top'][4] - zy['top'][0]).dropna()
            ex = ((zy['top'][4] - zy['band'][4]) - (zy['top'][0] - zy['band'][0])).dropna()
            entry['gross_Q4_minus_Q0_pct'] = pct(ga.mean())
            entry['excess_Q4_minus_Q0_pct'] = pct(ex.mean())
            entry['gross_negative'] = bool(ga.mean() < 0)
        years[str(int(y))] = entry
    gy = [v['gross_Q4_minus_Q0_pct'] for v in years.values() if 'gross_Q4_minus_Q0_pct' in v]

    sample = {
        'cb_daily_rows': int(len(df)), 'cb_bonds': int(df.symbol.nunique()),
        'mapped_stocks': int(len(set(code_map.values()))),
        'band_rows_before_u_filter': int(len(band_all)),
        'band_rows': int(len(band)), 'band_days': int(band.date.nunique()),
        'fm_rows': int(len(b)), 'fm_days': int(b.date.nunique()),
        'start': str(band.date.min().date()), 'end': str(band.date.max().date()),
        'mean_ret_oc_band_pct': pct(band['ret_oc'].mean()),
        'mean_A_pct': round(float(band['A'].mean()), 4),
        'mean_u_pct': round(float(band['u'].mean()), 4),
        'mean_absD_pct': round(float(band['absD'].mean()), 4),
        'corr_A_u': round(float(band['A'].corr(band['u'])), 4),
        'corr_A_D': round(float(band['A'].corr(band['D'])), 4),
        'corr_u_D': round(float(band['u'].corr(band['D'])), 4),
    }
    h30 = {
        'mean_absD_q4_pct': quint5['Q4']['top_gross_pct'],
        'gross_Q4_minus_Q0': diffs['Q4_minus_Q0'],
        'excess_Q4_minus_Q0': diffs['Q4_minus_Q0'],
        'years_gross_negative': '%d/%d' % (sum(1 for v in gy if v < 0), len(gy)),
        'within_quintile_slope_A': slopes,
    }
    out = {
        'version': 'v35.0', 'generated_for': 'theory v2.4.0', 'seed': SEED,
        'method_note': 'B-level exploratory daily close-anchor proxy; A=-cb gap, u=stock gap, '
                       'D=u+A, absD=|D|; cross-sectional Fama-MacBeth with Newey-West(5); '
                       'no causal identification; no intraday RRST/10:30 window; not a production signal.',
        'sample_profile': sample,
        'fm_models': fm,
        'absD_quintile_top5': quint5,
        'absD_quintile_topn': topn_out,
        'absD_quintile_differences': diffs,
        'within_absD_quintile_A_slope': slopes,
        'signed_D_quintile_top5': signed_D,
        'by_year': years,
        'h30_summary': h30,
    }
    with open(os.path.join(OUT, 'disagreement_anchor_v35.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({'sample': sample, 'diffs': diffs,
                      'within_slopes': slopes, 'years_negative': h30['years_gross_negative']},
                     ensure_ascii=False, indent=2))
    print('saved', os.path.join(OUT, 'disagreement_anchor_v35.json'))


if __name__ == '__main__':
    main()