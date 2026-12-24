# -*- coding: utf-8 -*-
"""v43: A 股常见战法的同台横评（日线，T+1 开盘可执行口径）。

样本为 2022-01-01 至 2026-12-16 的 A 股日线面板，剔除 ST、停牌与上市未满 60 个交易日的行。
信号在 t 日收盘可见，t+1 日开盘买入，t+2 日开盘卖出一日口径，或 t+6 日开盘卖出五日口径。
所有信号均为价格、成交量、换手率与涨跌停规则的机械规则，不含基本面数据、止损与仓位管理。
"""
from __future__ import print_function

import argparse
import io
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA = os.path.join(ROOT, 'data', 'panel.parquet')
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v43', 'strategy_league_v43.json')

BOARD20 = ('300', '301', '302', '688', '689')
START = '2022-01-01'
END = '2026-12-16'
DATA_START = '2021-09-01'
WARMUP = 60
SEED = 20261224


def _safe(x):
    if x is None:
        return None
    if isinstance(x, (np.floating, float)):
        if math.isnan(x) or math.isinf(x):
            return None
        return float(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def _day_t(daily):
    d = pd.Series(daily).dropna()
    if len(d) < 3:
        return None, None
    sd = d.std(ddof=1)
    t = d.mean() / (sd / math.sqrt(len(d))) if sd > 0 else None
    return _safe(d.mean()), _safe(t)


def _boot_ci(series, block=10, n_boot=2000, seed=SEED):
    x = np.asarray(pd.Series(series).dropna().values, dtype=float)
    n = len(x)
    if n < block * 2:
        return None
    rng = np.random.RandomState(seed)
    nb = int(math.ceil(n / float(block)))
    means = []
    for _ in range(n_boot):
        starts = rng.randint(0, n - block + 1, size=nb)
        samp = np.concatenate([x[s:s + block] for s in starts])[:n]
        means.append(samp.mean())
    return [float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))]


def load_panel(path):
    cols = ['code', 'date', 'open', 'close', 'high', 'low',
            'volume', 'amount', 'pct', 'turnover', 'isST']
    d = pd.read_parquet(path, columns=cols)
    d = d[(d['date'] >= DATA_START) & (d['date'] <= END)].copy()
    d = d[(d['open'] > 0) & (d['close'] > 0) & (d['high'] > 0) & (d['low'] > 0) &
          (d['volume'] > 0) & (d['amount'] > 0)]
    d = d.sort_values(['code', 'date']).reset_index(drop=True)
    cal = sorted(d['date'].unique())
    cmap = {x: i for i, x in enumerate(cal)}
    d['ci'] = d['date'].map(cmap).astype(np.int32)
    return d, cal


def build_features(d):
    g = d.groupby('code', sort=False)
    d['row'] = g.cumcount() + 1
    d['board20'] = d['code'].str[:3].isin(BOARD20)
    d['lim_pct'] = np.where(d['isST'] == 1, 5.0,
                            np.where(d['board20'], 20.0, 10.0))
    d['lu'] = ((d['pct'] >= d['lim_pct'] - 0.6) &
               (d['pct'] <= d['lim_pct'] + 3.0) &
               (d['close'] >= d['high'] * 0.999)).astype(int)

    codes = d['code'].values
    lu = d['lu'].values
    streak = np.zeros(len(d), dtype=np.int16)
    prev = None
    s = 0
    for i in range(len(d)):
        if codes[i] != prev:
            prev = codes[i]
            s = 0
        s = s + 1 if lu[i] else 0
        streak[i] = s
    d['streak'] = streak
    d['pre_lu'] = g['lu'].shift(1).fillna(0)
    d['pre_streak'] = g['streak'].shift(1).fillna(0)

    d['pre_close'] = g['close'].shift(1)
    d['open_gap'] = d['open'] / d['pre_close'] - 1.0
    d['ma20'] = g['close'].transform(lambda x: x.rolling(20, min_periods=20).mean())
    d['ma60'] = g['close'].transform(lambda x: x.rolling(60, min_periods=60).mean())
    d['std20'] = g['close'].transform(lambda x: x.rolling(20, min_periods=20).std())
    d['amt20'] = g['amount'].transform(lambda x: x.rolling(20, min_periods=20).mean())
    d['turn20'] = g['turnover'].transform(lambda x: x.rolling(20, min_periods=20).mean())
    d['ret5'] = d['close'] / g['close'].shift(5) - 1.0
    d['ret20'] = d['close'] / g['close'].shift(20) - 1.0
    d['high20_prev'] = g['high'].transform(lambda x: x.shift(1).rolling(20, min_periods=20).max())

    for k in (1, 2, 6):
        d['open%d' % k] = g['open'].shift(-k)
        d['ci%d' % k] = g['ci'].shift(-k)

    # MACD (12, 26, 9)
    dif = g['close'].transform(lambda x: x.ewm(span=12, adjust=False).mean() - x.ewm(span=26, adjust=False).mean())
    dea = dif.groupby(d['code'], sort=False).transform(lambda x: x.ewm(span=9, adjust=False).mean())
    d['dif'] = dif
    d['dea'] = dea
    d['macd_gold'] = (dif > dea) & (dif.groupby(d['code'], sort=False).shift(1) <= dea.groupby(d['code'], sort=False).shift(1))

    # RSI (14)
    delta = g['close'].diff()
    up = delta.clip(lower=0)
    dn = (-delta).clip(lower=0)
    au = up.groupby(d['code'], sort=False).transform(lambda x: x.ewm(alpha=1.0 / 14.0, adjust=False).mean())
    ad = dn.groupby(d['code'], sort=False).transform(lambda x: x.ewm(alpha=1.0 / 14.0, adjust=False).mean())
    d['rsi14'] = 100.0 * au / (au + ad)

    d['limit_price1'] = np.round(d['close'] * (1.0 + d['lim_pct'] / 100.0), 2)
    d['valid1'] = (d['ci1'] == d['ci'] + 1)
    d['fill'] = d['valid1'] & (d['open1'] < d['limit_price1'] - 0.001) & (d['open1'] > 0)
    d['exec1'] = np.where(d['fill'] & (d['ci2'] == d['ci'] + 2), d['open2'] / d['open1'] - 1.0, np.nan)
    d['exec5'] = np.where(d['fill'] & (d['ci6'] == d['ci'] + 6), d['open6'] / d['open1'] - 1.0, np.nan)
    d['sample'] = (d['date'] >= START) & (d['row'] > WARMUP)

    # Cross-sectional percentiles within the non-ST, post-warmup universe.
    base = d['sample'] & (d['isST'] == 0)
    for col, name in (('ret20', 'r20pct'), ('ret5', 'r5pct'),
                      ('std20', 'vol20pct'), ('turnover', 'turnpct')):
        d[name] = np.nan
        d.loc[base, name] = d.loc[base].groupby('date')[col].rank(pct=True)
    return d


def define_strategies(d):
    base = d['sample'] & (d['isST'] == 0)
    return [
        dict(key='mom20_top5', name='20日动量前5%', family='趋势与动量', horizon=5,
             mask=base & (d['r20pct'] >= 0.95),
             note='收盘价相对20日前涨幅居全市场前5%，次日开盘买入'),
        dict(key='breakout20', name='放量突破20日新高', family='趋势与动量', horizon=5,
             mask=base & (d['close'] > d['high20_prev']) & (d['amount'] > 1.5 * d['amt20']),
             note='收盘突破前20日最高价且成交额超过20日均额1.5倍'),
        dict(key='reversal5_bottom5', name='5日超跌前5%', family='反转与超跌', horizon=1,
             mask=base & (d['r5pct'] <= 0.05),
             note='过去5日跌幅居全市场前5%，次日开盘买入'),
        dict(key='boll_reversal', name='布林下轨回归', family='反转与超跌', horizon=1,
             mask=base & (d['close'] < d['ma20'] - 2.0 * d['std20']),
             note='收盘跌破20日均线减2倍标准差'),
        dict(key='rsi_oversold', name='RSI14超卖', family='反转与超跌', horizon=1,
             mask=base & (d['rsi14'] < 25),
             note='14日相对强弱指标低于25'),
        dict(key='macd_gold', name='MACD金叉', family='技术形态', horizon=5,
             mask=base & d['macd_gold'],
             note='DIF上穿DEA，次日开盘买入'),
        dict(key='shrink_pullback', name='缩量回踩60日线', family='技术形态', horizon=5,
             mask=base & (d['close'] > d['ma60']) & (d['ret20'] > 0) &
                  (d['turnover'] < 0.7 * d['turn20']) & (d['close'] < d['open']),
             note='60日线上方、20日正收益、换手低于20日均值七成且当日收阴'),
        dict(key='first_limit_up', name='首板打板', family='涨停与游资', horizon=1,
             mask=base & (d['lu'] == 1) & (d['pre_lu'] == 0),
             note='当日收盘首次封住涨停，次日开盘买入'),
        dict(key='first_board_pullback', name='首板次日回调低吸', family='涨停与游资', horizon=1,
             mask=base & (d['pre_lu'] == 1) & (d['pre_streak'] == 1) & (d['pct'] <= -2.0),
             note='前一日为首板，当日收跌至少2%'),
        dict(key='weak_to_strong', name='涨停后弱转强', family='涨停与游资', horizon=1,
             mask=base & (d['pre_lu'] == 1) & (d['open_gap'] < 0) &
                  (d['close'] > d['open']) & (d['close'] > d['pre_close']),
             note='前一日涨停，次日低开高走并翻红'),
        dict(key='volume_surge', name='爆量追涨', family='涨停与游资', horizon=1,
             mask=base & (d['amount'] > 2.5 * d['amt20']) & (d['pct'] > 5.0),
             note='成交额超过20日均额2.5倍且当日涨幅超过5%'),
        dict(key='low_vol20', name='低波动前20%', family='防守与低风险', horizon=5,
             mask=base & (d['vol20pct'] <= 0.2),
             note='20日收盘价标准差居全市场最低20%'),
        dict(key='low_turn20', name='低换手前20%', family='防守与低风险', horizon=5,
             mask=base & (d['turnpct'] <= 0.2),
             note='当日换手率居全市场最低20%'),
    ]


def evaluate(d, strategy, mkt, n_days):
    raw = d[strategy['mask'] & d['valid1']].copy()
    n_raw = int(len(raw))
    if n_raw == 0:
        return None
    fill = raw['fill'].fillna(False)
    fill_rate = float(fill.mean())
    out = dict(key=strategy['key'], name=strategy['name'], family=strategy['family'],
               horizon=strategy['horizon'], note=strategy['note'],
               n_signals=n_raw, n_fillable=int(fill.sum()),
               fill_rate=_safe(fill_rate),
               avg_signals_per_day=_safe(n_raw / float(n_days)))
    for h in (1, 5):
        col = 'exec%d' % h
        x = raw[fill & raw[col].notna()].copy()
        if len(x) < 100:
            out['h%d' % h] = None
            continue
        daily = x.groupby('date')[col].mean()
        mu, t = _day_t(daily)
        m = mkt[h].reindex(daily.index)
        ex = (daily - m).dropna()
        ex_mu, ex_t = _day_t(ex)
        ci = _boot_ci(daily) if h == strategy['horizon'] else None
        yearly = {}
        for yr, y in x.groupby(x['date'].str[:4]):
            yearly[str(yr)] = dict(n=int(len(y)), mean=_safe(y[col].mean()),
                                   mkt=_safe(mkt[h].reindex(y.groupby('date')[col].mean().index).mean()))
        out['h%d' % h] = dict(
            n=int(len(x)), days=int(len(daily)),
            mean=mu, t=t, excess_mean=ex_mu, excess_t=ex_t,
            win=_safe((x[col] > 0).mean()),
            daily_win=_safe((daily > 0).mean()),
            boot_ci=ci, yearly=yearly)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    d, cal = load_panel(args.data)
    d = build_features(d)
    base = d['sample'] & (d['isST'] == 0)
    mkt = {}
    for h in (1, 5):
        col = 'exec%d' % h
        s = d.loc[base & d[col].notna()].groupby('date')[col].mean()
        mkt[h] = s
    strategies = define_strategies(d)
    n_days = int(d.loc[d['sample'], 'date'].nunique())
    rows = []
    for s in strategies:
        r = evaluate(d, s, mkt, n_days)
        if r is not None:
            rows.append(r)

    out = {
        'version': 'v43.0',
        'generated_for': 'theory v3.5 schools, theories, and tactics: a testable map',
        'evidence_grade': 'B',
        'data_note': ('A-share daily panel, 2022-01-01 to 2026-12-16, local research cache; '
                      'ST stocks excluded; 60-day warmup; daily rebalanced signal-level equal-weight; '
                      'entry at t+1 open, exit at t+2 open (1-day) or t+6 open (5-day); '
                      'unfillable one-word limit-up opens excluded from return; no costs, no stops, '
                      'no capacity, no market timing; prices not independently audited for dividends/splits/delisting.'),
        'sample': dict(start=START, end=END, n_days=int(d.loc[d['sample'], 'date'].nunique()),
                       n_stocks=int(d.loc[d['sample'], 'code'].nunique()),
                       n_rows=int(d['sample'].sum())),
        'market': {('h%d' % h): dict(mean=_safe(mkt[h].mean()), t=_day_t(mkt[h])[1],
                                      days=int(len(mkt[h]))) for h in (1, 5)},
        'strategies': rows,
        'summary': dict(
            n_strategies=len(rows),
            n_negative_h1=int(sum(1 for r in rows if r['h1'] and r['h1']['mean'] < 0)),
            n_positive_excess_h_main=int(sum(1 for r in rows if r['h%d' % r['horizon']] and r['h%d' % r['horizon']]['excess_mean'] > 0)),
            best_main=max([(r['key'], r['h%d' % r['horizon']]['mean'] if r['h%d' % r['horizon']] else None) for r in rows],
                          key=lambda z: (z[1] is not None, z[1] if z[1] is not None else -99)),
            worst_main=min([(r['key'], r['h%d' % r['horizon']]['mean'] if r['h%d' % r['horizon']] else None) for r in rows],
                           key=lambda z: (z[1] is not None, z[1] if z[1] is not None else 99)),
        ),
    }
    odir = os.path.dirname(args.out)
    if not os.path.isdir(odir):
        os.makedirs(odir)
    with io.open(args.out, 'w', encoding='utf-8') as f:
        f.write(json.dumps(out, ensure_ascii=False, indent=2))
    print('wrote', args.out)
    print('market H1 %.4f%% t=%.2f | H5 %.4f%% t=%.2f' % (
        mkt[1].mean() * 100, _day_t(mkt[1])[1] or 0,
        mkt[5].mean() * 100, _day_t(mkt[5])[1] or 0))
    for r in rows:
        h = r['horizon']
        z = r['h%d' % h]
        print('%-24s H%d n=%7d fill=%.1f%% mean=%7.3f%% t=%5.2f ex=%7.3f%% tex=%5.2f ci=[%.3f%%, %.3f%%]' % (
            r['name'], h, r['n_signals'], (r['fill_rate'] or 0) * 100,
            (z['mean'] or 0) * 100, z['t'] or 0,
            (z['excess_mean'] or 0) * 100, z['excess_t'] or 0,
            (z['boot_ci'][0] if z['boot_ci'] else 0) * 100,
            (z['boot_ci'][1] if z['boot_ci'] else 0) * 100))


if __name__ == '__main__':
    sys.exit(main())