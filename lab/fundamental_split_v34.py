# coding=utf-8
"""v34 全样本复核：985 只转债 × 900 只正股，H25 对生存者偏差的检验。

公开仓库不存原始行情。运行前设置：
  CB_DAILY_DIR  —— 可转债日线 CSV 目录（字段 symbol,open,high,low,close,amount,pre_close,bob）
  CB_STOCK_DIR  —— 正股日线 CSV 目录，文件名为六位股票代码；字段至少含 date,open,close，
                   以及 pre_close 或 chg（二者之一）
  CB_STOCK_MAP  —— 可转债代码到正股代码的映射 CSV（默认 research/v33/cb_stock_map.csv）

方法（全部为收盘代理人 B 级探索性证据）：
- 生产口径候选带：昨收 90--250、前 20 日均额 >= 2e7、昨日振幅 <= 20%、
  前日收益 >= -5%、前 5 日动量存在，且当日跳空在 [-6%, -0.2%]。
- A = -gap > 0 为低开深度；u = 正股开盘跳空（正股开盘/正股昨收 - 1）为隔夜基本面修正代理。
- 仅保留 |u| <= 11% 的样本，剔除除权异常与极端数据错误。
- Fama--MacBeth 日度横截面回归（每日候选数 >= 10，Newey--West(5)）：
    M1: R ~ 1 + A
    M2: R ~ 1 + A + u
    M3: R ~ 1 + A + u + prev_mom5 + log(prev_amt20) + prev_range + pre_close
    M4: R ~ 1 + A + u + A*u
    M5: R ~ 1 + A + u + A*u + controls
  检验 H25：先核对原 H25 强版本（控制 u 后 A 系数下降、A*u > 0）是否成立，
  再用命题 24 的遗漏变量偏误恒等式解释系数变化，并以按 u 分组双排序区分
  水平效应（H25a）与条件斜率/相对选择（H25b）。
- 双排序：每日按 u 分五组，各组内按 A 取前 5 只，计算毛收益、同组候选带等权收益与相对超额。
"""
from __future__ import print_function

import glob
import json
import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v34')
os.makedirs(OUT, exist_ok=True)
sys.path.insert(0, HERE)
import large_sample_v30 as L

SEED = 20261220
U_LIMIT = 0.11
MIN_DAY_N = 10
STUDY_START = '2019-01-01'
STUDY_END = '2026-12-18'


def pct(x):
    return round(float(x) * 100.0, 4)


def nw_mean(x, lag=5):
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n == 0:
        return {'mean': 0.0, 'nw_t': 0.0, 'n_days': 0}
    mu = float(x.mean())
    e = x - mu
    g = float((e * e).sum() / n)
    for k in range(1, lag + 1):
        w = 1.0 - k / (lag + 1.0)
        g += 2.0 * w * float((e[k:] * e[:-k]).sum() / n)
    se = math.sqrt(g / n) if g > 0 else 0.0
    return {'mean': mu, 'nw_t': round(mu / se, 2) if se > 0 else 0.0, 'n_days': n}


def load_mapping(path):
    if not os.path.isfile(path):
        raise SystemExit('CB_STOCK_MAP not found: ' + path)
    m = pd.read_csv(path, dtype={'cb_code': str, 'stock_code': str})
    m['cb_code'] = m['cb_code'].str.zfill(6)
    m['stock_code'] = m['stock_code'].str.zfill(6)
    return dict(zip(m['cb_code'], m['stock_code']))


def load_stocks(stock_dir):
    if not stock_dir or not os.path.isdir(stock_dir):
        raise SystemExit('CB_STOCK_DIR not set or not found')
    frames = []
    for p in sorted(glob.glob(os.path.join(stock_dir, '*.csv'))):
        x = pd.read_csv(p)
        cols = {c.lower(): c for c in x.columns}
        if not all(k in cols for k in ('date', 'open', 'close')):
            continue
        x = x.rename(columns={cols['date']: 'date', cols['open']: 'open', cols['close']: 'close'})
        if 'pre_close' in cols:
            x['pre_close'] = pd.to_numeric(x[cols['pre_close']], errors='coerce')
        elif 'chg' in cols:
            x['chg'] = pd.to_numeric(x[cols['chg']], errors='coerce')
            x['pre_close'] = pd.to_numeric(x['close'], errors='coerce') - x['chg']
        else:
            x = x.sort_values('date')
            x['pre_close'] = pd.to_numeric(x['close'], errors='coerce').shift(1)
        x['stock'] = os.path.splitext(os.path.basename(p))[0].zfill(6)
        x['date'] = pd.to_datetime(x['date'])
        for c in ('open', 'close', 'pre_close'):
            x[c] = pd.to_numeric(x[c], errors='coerce')
        x = x[(x.open > 0) & (x.close > 0) & (x.pre_close > 0)].copy()
        if len(x):
            x['sgap'] = x.open / x.pre_close - 1.0
            frames.append(x[['stock', 'date', 'open', 'close', 'pre_close', 'sgap']])
    if not frames:
        raise SystemExit('no valid stock CSV found in CB_STOCK_DIR')
    st = pd.concat(frames, ignore_index=True)
    return st.drop_duplicates(['stock', 'date'], keep='last')


def fm_series(band, cols):
    rows = []
    r2s = []
    for dt, g in band.groupby('date'):
        if len(g) < MIN_DAY_N:
            continue
        y = g['ret_oc'].values.astype(float)
        mats = []
        for c in cols:
            if c == 'const':
                mats.append(np.ones(len(g)))
            elif c == 'Axu':
                mats.append(g['A'].values * g['u'].values)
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
        out[c] = nw_mean(ser[c].values)
    out['r2_mean'] = round(float(r2), 4) if r2 is not None else None
    out['n_days'] = int(len(ser))
    return out


def main():
    daily_dir = os.environ.get('CB_DAILY_DIR', '')
    stock_dir = os.environ.get('CB_STOCK_DIR', '')
    map_path = os.environ.get('CB_STOCK_MAP', os.path.join(OUT, 'cb_stock_map.csv'))
    df = L.load_daily()
    if 'mkt_oc' not in df.columns:
        df['mkt_oc'] = df.groupby('date')['ret_oc'].transform('mean')
    code_map = load_mapping(map_path)
    df['cb_code'] = df['symbol'].str.split('.').str[-1].str.zfill(6)
    df['stock'] = df['cb_code'].map(code_map)
    st = load_stocks(stock_dir)
    merged = df.merge(st[['stock', 'date', 'sgap']], on=['stock', 'date'], how='inner')

    u = merged[(merged.prev_ret >= -0.05) & (merged.prev_amt20 >= 2e7) &
               (merged.prev_range <= 0.20) & (merged.pre_close >= 90) &
               (merged.pre_close <= 250) & merged.prev_mom5.notna()].copy()
    band_all = u[(u.gap >= -0.06) & (u.gap <= -0.002)].copy()
    band = band_all[band_all.sgap.abs() <= U_LIMIT].copy()
    band = band[(band.date >= STUDY_START) & (band.date <= STUDY_END)].copy()
    band['A'] = -band['gap']
    band['u'] = band['sgap']
    band['log_amt'] = np.log(band['prev_amt20'])
    band['mom5'] = band['prev_mom5']
    band['rng'] = band['prev_range']
    band['pc'] = band['pre_close']
    band['cnt'] = band.groupby('date')['A'].transform('size')
    b10 = band[band['cnt'] >= MIN_DAY_N].copy()

    specs = {
        'M1_raw': ['const', 'A'],
        'M2_control_u': ['const', 'A', 'u'],
        'M3_control_u_characteristics': ['const', 'A', 'u', 'mom5', 'log_amt', 'rng', 'pc'],
        'M4_interaction': ['const', 'A', 'u', 'Axu'],
        'M5_interaction_controls': ['const', 'A', 'u', 'Axu', 'mom5', 'log_amt', 'rng', 'pc'],
    }
    fm = {}
    fmser = {}
    for name, cols in specs.items():
        ser, r2 = fm_series(b10, cols)
        fmser[name] = ser
        fm[name] = summarize_fm(ser, r2)

    s1, s2 = fmser['M1_raw'], fmser['M2_control_u']
    common = s1.index.intersection(s2.index)
    drop = (s2.loc[common, 'A'] - s1.loc[common, 'A'])
    drop_stat = nw_mean(drop.values)
    raw_mean = float(s1.loc[common, 'A'].mean())
    ctrl_mean = float(s2.loc[common, 'A'].mean())
    h25_beta = {
        'raw_A_coef': round(raw_mean, 6),
        'controlled_A_coef': round(ctrl_mean, 6),
        'change_controlled_minus_raw': round(drop_stat['mean'], 6),
        'nw_t': drop_stat['nw_t'],
        'n_days': drop_stat['n_days'],
        'pct_change': round((ctrl_mean / raw_mean - 1.0) * 100.0, 2) if raw_mean else None,
        'coefficient_rose_after_control': bool(ctrl_mean > raw_mean),
        'years_controlled_gt_raw': None,
    }

    # 双排序：每日按 u 五等分，组内按 A 取前 5，分别计算毛收益、候选带等权与超额
    b10['u_q'] = b10.groupby('date')['u'].transform(
        lambda s: pd.qcut(s.rank(method='first'), 5, labels=False) if len(s) >= 5 else np.nan)
    recs = []
    for dt, g in b10.dropna(subset=['u_q']).groupby('date'):
        for q in range(5):
            gg = g[g['u_q'] == q]
            if len(gg) == 0:
                continue
            top = gg.sort_values('A', ascending=False).head(5)
            recs.append((dt, int(q), float(top['ret_oc'].mean()),
                         float(gg['ret_oc'].mean()), int(len(top))))
    z = pd.DataFrame(recs, columns=['date', 'uq', 'top5', 'band', 'n']).pivot(
        index='date', columns='uq', values=['top5', 'band'])
    quint = {}
    for q in range(5):
        quint['Q%d' % q] = {
            'top5_gross_pct': pct(z['top5'][q].mean()),
            'band_gross_pct': pct(z['band'][q].mean()),
            'excess_pct': pct((z['top5'][q] - z['band'][q]).mean()),
            'n_days': int(z['top5'][q].notna().sum()),
        }
    diffs = {}
    for label, x, y in [('Q0_minus_Q4', 0, 4), ('Q0_minus_Q2', 0, 2), ('Q2_minus_Q4', 2, 4)]:
        a = (z['top5'][x] - z['top5'][y]).dropna()
        b = ((z['top5'][x] - z['band'][x]) - (z['top5'][y] - z['band'][y])).dropna()
        diffs[label] = {
            'top5_gross_diff_pct': pct(a.mean()), 'top5_nw_t': nw_mean(a.values)['nw_t'],
            'excess_diff_pct': pct(b.mean()), 'excess_nw_t': nw_mean(b.values)['nw_t'],
            'n_days': int(len(a)),
        }

    # 分年度稳健性：A 系数（原始 vs 控制 u）与 Q0-Q4 的毛收益/超额差
    years = {}
    all_years = sorted(set(b10['date'].dt.year.unique()))
    for y in all_years:
        yr_days = int(b10.loc[b10['date'].dt.year == y, 'date'].nunique())
        entry = {'n_days': yr_days}
        if yr_days >= 30 and y in set(s1.index.year) and y in set(s2.index.year):
            a1 = float(s1.loc[s1.index.year == y, 'A'].mean())
            a2 = float(s2.loc[s2.index.year == y, 'A'].mean())
            entry['raw_A_coef'] = round(a1, 6)
            entry['controlled_A_coef'] = round(a2, 6)
            entry['controlled_gt_raw'] = bool(a2 > a1)
            zy = z.loc[z.index.year == y]
            if 0 in zy['top5'].columns and 4 in zy['top5'].columns:
                entry['top5_Q0_minus_Q4_pct'] = pct((zy['top5'][0] - zy['top5'][4]).mean())
                entry['excess_Q0_minus_Q4_pct'] = pct(
                    ((zy['top5'][0] - zy['band'][0]) - (zy['top5'][4] - zy['band'][4])).mean())
            years[str(int(y))] = entry
        else:
            entry['note'] = 'insufficient days for annual estimate'
            years[str(int(y))] = entry
    robust_years = [v for v in years.values() if 'controlled_gt_raw' in v]
    h25_beta['years_controlled_gt_raw'] = '%d/%d' % (
        sum(1 for v in robust_years if v['controlled_gt_raw']), len(robust_years))

    sample = {
        'cb_daily_rows': int(len(df)), 'cb_bonds': int(df.symbol.nunique()),
        'cb_trading_days': int(df.date.nunique()),
        'mapped_bonds': int(len(code_map)), 'mapped_stocks': int(len(set(code_map.values()))),
        'stock_rows': int(len(st)),
        'merged_rows': int(len(merged)),
        'band_rows_before_u_filter': int(len(band_all)),
        'band_rows': int(len(band)), 'band_days': int(band.date.nunique()),
        'fm_rows': int(len(b10)), 'fm_days': int(b10.date.nunique()),
        'start': str(band.date.min().date()), 'end': str(band.date.max().date()),
        'u_filter': '|stock overnight gap| <= %.2f' % U_LIMIT,
        'min_candidates_per_day': MIN_DAY_N,
        'mean_ret_oc_band_pct': pct(band['ret_oc'].mean()),
        'mean_A_pct': pct(band['A'].mean()),
        'mean_u_pct': pct(band['u'].mean()),
        'corr_A_u': round(float(band['A'].corr(band['u'])), 4),
    }
    out = {
        'version': 'v34.0', 'generated_for': 'theory v2.3.0', 'seed': SEED,
        'method_note': 'B-level exploratory daily close-anchor proxy; u = underlying stock opening gap; '
                       'cross-sectional Fama-MacBeth with Newey-West(5); no causal identification; '
                       'no intraday RRST/10:30 window; not a production signal.',
        'sample_profile': sample,
        'fm_models': fm,
        'h25_beta_shift': h25_beta,
        'quintile_double_sort': quint,
        'quintile_differences': diffs,
        'by_year': years,
    }
    with open(os.path.join(OUT, 'fundamental_split_v34.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({'sample': sample, 'h25_beta_shift': h25_beta,
                      'quintile_differences': diffs}, ensure_ascii=False, indent=2))
    print('saved', os.path.join(OUT, 'fundamental_split_v34.json'))


if __name__ == '__main__':
    main()