# coding=utf-8
"""v30 大样本复核：生产口径（昨收 90-250）+ 权重稳定性 + 随机选券安慰剂。

公开仓库不存原始行情。运行前设置 CB_DAILY_DIR 指向可转债日线 CSV 目录：
  symbol,open,high,low,close,amount,pre_close,bob

与 v29 的口径差异：v29 用 open 90-250 过滤，生产 `_universe` 用昨收
（日线 pre_close）90-250；本脚本改为生产口径。其余过滤与严格滞后特征不变。
"""
from __future__ import print_function
import glob, json, os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v30')
os.makedirs(OUT, exist_ok=True)
DAILY_DIR = os.environ.get('CB_DAILY_DIR', '')
SEED = 20261220
COST = 0.001  # 10bp/day equivalent (fee + slippage)

def pct(x): return round(float(x) * 100.0, 4)

def load_daily():
    if not DAILY_DIR or not os.path.isdir(DAILY_DIR):
        raise SystemExit('CB_DAILY_DIR not set or not found')
    frames = []
    for p in sorted(glob.glob(os.path.join(DAILY_DIR, '*.csv'))):
        x = pd.read_csv(p, usecols=['symbol','open','high','low','close','amount','pre_close','bob'])
        if len(x):
            x['date'] = pd.to_datetime(x['bob'].str[:10])
            frames.append(x.drop(columns=['bob']))
    df = pd.concat(frames, ignore_index=True).sort_values(['symbol','date']).reset_index(drop=True)
    for c in ['open','high','low','close','pre_close','amount']:
        df[c] = pd.to_numeric(df[c], errors='coerce')
    df = df[(df.open>0)&(df.close>0)&(df.pre_close>0)&(df.high>=df.low)&(df.amount>0)].copy()
    df['gap'] = df.open/df.pre_close - 1.0
    df['ret_day'] = df.close/df.pre_close - 1.0
    df['ret_oc'] = df.close/df.open - 1.0
    df['mfe'] = df.high/df.open - 1.0
    df['mae'] = df.low/df.open - 1.0
    df['year'] = df.date.dt.year
    g = df.groupby('symbol', sort=False)
    df['prev_ret'] = g['ret_day'].shift(1)
    df['prev_mom5'] = (df.close/g['close'].shift(5) - 1.0).shift(1)
    df['prev_amt20'] = g['amount'].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    df['prev_range'] = ((df.high-df.low)/df.pre_close).shift(1)
    df['mkt_oc'] = df.groupby('date')['ret_oc'].transform('mean')
    return df

def zscore(s):
    sd = s.std(ddof=0)
    return (s - s.mean())/sd if sd > 1e-12 else s*0.0

def bootstrap_ci(vals, m=2000, seed=SEED):
    x = np.asarray(vals, float); rng = np.random.default_rng(seed); n = len(x)
    b = x[rng.integers(0, n, (m, n))].mean(axis=1)
    return [pct(np.quantile(b, 0.025)), pct(np.quantile(b, 0.975))]

def portfolio_stats(d, label, cost=COST):
    net = d - cost
    eq = (1.0 + net).cumprod()
    dd = float((eq/np.maximum.accumulate(eq) - 1.0).min()) if len(eq) else None
    sd = d.std(ddof=1)
    return {
        'label': label, 'days': int(len(d)),
        'gross_pct': pct(d.mean()), 'net_pct': pct(net.mean()),
        'median_net_pct': pct(np.median(net)),
        't_stat': round(float(d.mean()/(sd/np.sqrt(len(d)))), 2) if len(d)>1 and sd>0 else None,
        'win_rate': round(float((net>0).mean()), 3),
        'sharpe': round(float(net.mean()/net.std(ddof=1)*np.sqrt(252)), 3) if len(d)>1 and net.std(ddof=1)>0 else None,
        'max_drawdown_pct': round(dd*100.0, 2) if dd is not None else None,
        'annualized_simple_pct': round(float(net.mean()*252*100.0), 2),
    }

def main():
    df = load_daily()
    # production universe: pre_close (yesterday close) 90-250, amt20>=2e7, range_prev<=20%, ret1>=-5%
    u = df[(df.prev_ret>=-0.05)&(df.prev_amt20>=2e7)&(df.prev_range<=0.20)&
           (df.pre_close>=90)&(df.pre_close<=250)&df.prev_mom5.notna()].copy()
    band = u[(u.gap>=-0.06)&(u.gap<=-0.002)].copy()
    for c,z in [('gap','zg'),('prev_mom5','zm'),('prev_amt20','za')]:
        band[z] = band.groupby('date')[c].transform(zscore)

    def select(wg,wm,wa, sign_g=-1, n=5):
        b = band.copy()
        b['score'] = sign_g*wg*b['zg'] + wm*b['zm'] + wa*b['za']
        return b.sort_values(['date','score'], ascending=[True,False]).groupby('date').head(n)

    def eval_weights(wg,wm,wa,label):
        s = select(wg,wm,wa)
        d = s.groupby('date').agg(r=('ret_oc','mean'), mkt=('mkt_oc','mean')).reset_index()
        st = portfolio_stats(d.r.values, label)
        st['trades'] = int(len(s)); st['alpha_vs_mkt_pct'] = pct((d.r-d.mkt).mean())
        st['ci95_gross_pct'] = bootstrap_ci(d.r.values)
        by = s.groupby('year')['ret_oc'].agg(['mean','size'])
        st['by_year'] = {str(int(y)): {'gross_pct': pct(row['mean']), 'net_pct': pct(row['mean']-COST), 'trades': int(row['size'])} for y,row in by.iterrows()}
        return st, d

    base_st, base_d = eval_weights(0.4,0.4,0.2,'base composite top5 (production price filter)')
    pure_st, pure_d = eval_weights(1,0,0,'pure deep gap top5')
    weight_specs = [(0.8,0.2,0.0),(0.7,0.2,0.1),(0.6,0.3,0.1),(0.5,0.3,0.2),(0.5,0.25,0.25),(0.3,0.5,0.2)]
    weights = []
    for wg,wm,wa in weight_specs:
        st,_ = eval_weights(wg,wm,wa,'w=(%.2f,%.2f,%.2f)'%(wg,wm,wa))
        st['weights'] = [wg,wm,wa]; weights.append(st)

    # random selection placebo: same days, select up to 5 random candidates per day
    rng = np.random.default_rng(SEED)
    groups = [g[['ret_oc']].values.ravel() for _,g in band.groupby('date')]
    B = 2000
    sims = np.empty(B)
    for i in range(B):
        vals = []
        for arr in groups:
            k = min(5, len(arr))
            if k == len(arr): vals.append(arr.mean())
            else: vals.append(arr[rng.choice(len(arr), k, replace=False)].mean())
        sims[i] = np.mean(vals)
    actual = base_d.r.mean()
    placebo = {
        'unit': 'daily equal-weight return of 5 randomly chosen candidates inside the same eligible band',
        'draws': B, 'seed': SEED, 'actual_gross_pct': pct(actual),
        'random_mean_gross_pct': pct(sims.mean()), 'random_sd_gross_pct': pct(sims.std(ddof=1)),
        'random_q025_pct': pct(np.quantile(sims,0.025)), 'random_q975_pct': pct(np.quantile(sims,0.975)),
        'p_value': round(float((sims >= actual).mean()), 4),
    }

    sample = {
        'symbols': int(df.symbol.nunique()), 'rows': int(len(df)), 'dates': int(df.date.nunique()),
        'start': str(df.date.min().date()), 'end': str(df.date.max().date()),
        'eligible_band_bond_days': int(len(band)), 'eligible_band_days': int(band.date.nunique()),
        'duplicate_symbol_date': int(df.duplicated(['symbol','date']).sum()),
        'price_filter': 'pre_close (yesterday close) in [90, 250] — production-consistent, differs from v29 open filter',
    }
    out = {
        'version': 'v30.0', 'generated_for': 'theory v1.6.0', 'seed': SEED, 'cost_one_way_equiv': COST,
        'method_note': 'Daily open-to-close close-anchored proxy; strict lagged features; base composite score 0.4*z(-gap)+0.4*z(mom5)+0.2*z(amt20); RRST not available on 8y daily panel. v30 corrects the price filter to production pre_close 90-250.',
        'sample_profile': sample, 'baseline_top5': base_st, 'pure_gap_top5': pure_st,
        'weight_candidates': weights, 'random_selection_placebo': placebo,
    }
    with open(os.path.join(OUT,'large_sample_v30.json'),'w',encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({'sample':sample,'baseline':base_st,'pure':pure_st,'placebo':placebo},ensure_ascii=False,indent=2))
    print('saved', os.path.join(OUT,'large_sample_v30.json'))

if __name__ == '__main__':
    main()