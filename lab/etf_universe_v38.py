# coding=utf-8
"""v38: 宽基 ETF 样本、退市样本与多资产趋势鲁棒性检验（理论 v3.0 实证附录）。

数据：本地 ETF 日线缓存（eob/open/close/high/low/volume）。运行前设置：
  ETF_DATA_DIR  —— ETF 日线 CSV 目录（默认 data 子目录，或通过 --data-dir 指定）
本脚本只做 B 级探索性研究，不修改任何生产策略、参数、TAG 或账户。
"""
from __future__ import print_function

import argparse
import glob
import json
import math
import os

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DATA_DIR = os.environ.get('ETF_DATA_DIR', 'data')
START = pd.Timestamp('2019-08-01')
END = pd.Timestamp('2026-12-07')
SURV_END = pd.Timestamp('2026-11-01')
VALID_PREFIX = ('SHSE_51', 'SHSE_56', 'SHSE_58', 'SZSE_15', 'SZSE_16')
V37_CODES = ['SHSE_510300', 'SHSE_510500', 'SZSE_159915', 'SHSE_512880', 'SHSE_512480',
             'SHSE_515030', 'SHSE_513050', 'SZSE_159920', 'SHSE_512690', 'SHSE_512010',
             'SHSE_518880', 'SHSE_511260', 'SHSE_513100', 'SHSE_513500', 'SHSE_512890',
             'SHSE_588000']
BOND = 'SHSE_511260'
BENCH = 'SHSE_510300'
TRADING_DAYS = 242.0
COST = 0.0005


def norm_dates(raw):
    s = pd.to_datetime(raw, errors='coerce', utc=True)
    return s.dt.tz_convert('Asia/Shanghai').dt.tz_localize(None).dt.normalize()


def load_universe(data_dir, codes=None):
    px, op, vol, last_dates = {}, {}, {}, {}
    for path in sorted(glob.glob(os.path.join(data_dir, '*.csv'))):
        code = os.path.basename(path)[:-4]
        if codes is None:
            if not code.startswith(VALID_PREFIX):
                continue
        elif code not in codes:
            continue
        df = pd.read_csv(path)
        dc = 'eob' if 'eob' in df.columns else ('date' if 'date' in df.columns else df.columns[0])
        dt = norm_dates(df[dc])
        df = df.assign(_dt=dt)
        for c in ('open', 'close', 'high', 'low', 'volume'):
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors='coerce')
        df = df.dropna(subset=['_dt', 'close']).drop_duplicates('_dt').set_index('_dt').sort_index()
        df = df[df['close'] > 0]
        if len(df) < 20:
            continue
        px[code] = df['close']
        op[code] = df['open'] if 'open' in df.columns else df['close']
        vol[code] = df['volume'] if 'volume' in df.columns else np.nan
        last_dates[code] = df.index.max()
    close = pd.DataFrame(px).sort_index()
    open_ = pd.DataFrame(op).sort_index().reindex_like(close)
    volume = pd.DataFrame(vol).sort_index().reindex_like(close)
    return close, open_, volume, last_dates


def build_features(close, volume):
    ret = close.pct_change()
    hist = close.notna().cumsum()
    ma200 = close.rolling(200, min_periods=200).mean()
    vol60 = ret.rolling(60, min_periods=60).std() * math.sqrt(TRADING_DAYS)
    adv20 = (close * volume).rolling(20, min_periods=10).median()
    r252 = close / close.shift(252) - 1.0
    r21 = close / close.shift(21) - 1.0
    mom = (1.0 + r252) / (1.0 + r21) - 1.0
    return dict(ret=ret, hist=hist, ma200=ma200, vol60=vol60, adv20=adv20, mom=mom)


def class_of(code):
    """粗略资产类别；只用于研究组合结构，不是交易分类。"""
    if code.startswith('SHSE_511'):
        return 'bond'
    if code.startswith('SHSE_518') or code in ('SZSE_159934', 'SZSE_159937', 'SZSE_159985'):
        return 'gold_commodity'
    if code.startswith('SHSE_513') or code in ('SZSE_159920', 'SZSE_159941'):
        return 'overseas'
    return 'domestic_equity'


def base_eligible(close, feat, sigd, adv_min):
    row = close.loc[sigd]
    ok = row.notna() & (feat['hist'].loc[sigd] >= 200) & (feat['vol60'].loc[sigd] > 0)
    if adv_min is not None:
        ok &= (feat['adv20'].loc[sigd] >= adv_min)
    return ok


def cap_single_asset(w, sel, capw=0.10, iters=10):
    for _ in range(iters):
        over = (w[sel] - capw).clip(lower=0.0)
        if over.sum() <= 1e-12:
            break
        w[sel] = w[sel].clip(upper=capw)
        room = w[sel] < capw - 1e-12
        if not room.any():
            break
        add = pd.Series(0.0, index=sel)
        add.loc[room] = over.sum() * w[sel][room] / w[sel][room].sum()
        w[sel] = w[sel] + add
    return w


def cap_asset_class(w, sel, cap=0.50, iters=10):
    classes = pd.Series({s: class_of(s) for s in sel})
    for _ in range(iters):
        csum = w[sel].groupby(classes).sum()
        over_cls = csum[csum > cap + 1e-12]
        if over_cls.empty:
            break
        excess = float((over_cls - cap).sum())
        other = csum.drop(over_cls.index)
        if other.sum() <= 1e-12:
            break
        for c in over_cls.index:
            members = [s for s in sel if classes[s] == c]
            w.loc[members] *= cap / csum[c]
        for c in other.index:
            members = [s for s in sel if classes[s] == c]
            w.loc[members] += excess * csum[c] / other.sum() * (w.loc[members] / w.loc[members].sum())
    return w


def equal_class_risk(w, sel, feat, sigd):
    classes = pd.Series({s: class_of(s) for s in sel})
    present = sorted(set(classes.values))
    w[sel] = 0.0
    for c in present:
        members = [s for s in sel if classes[s] == c]
        invc = 1.0 / feat['vol60'].loc[sigd, members].astype(float)
        w.loc[members] = (1.0 / len(present)) * invc / invc.sum()
    return w


def signals_at(strategy, sigd, close, feat, adv_min):
    ok = base_eligible(close, feat, sigd, adv_min)
    cols = close.columns
    w = pd.Series(0.0, index=cols)
    if strategy == 'BH300':
        w[BENCH] = 1.0
        return w
    if strategy == '60_40':
        w[BENCH] = 0.6
        w[BOND] = 0.4
        return w
    if strategy == 'EW':
        sel = list(ok[ok].index)
        if sel:
            w[sel] = 1.0 / len(sel)
        return w
    if strategy in ('TREND', 'TREND_RP', 'TREND_VT', 'TREND_RP_CAP', 'TREND_RP_CLASS50', 'TREND_RP_CLASSEQ'):
        above = close.loc[sigd] > feat['ma200'].loc[sigd]
        sel = list((ok & above).fillna(False)[lambda s: s].index)
        if not sel:
            return w
        if strategy in ('TREND', 'TREND_VT'):
            w[sel] = 1.0 / len(sel)
        else:
            v = feat['vol60'].loc[sigd, sel].astype(float)
            inv = 1.0 / v
            w[sel] = inv / inv.sum()
        if strategy == 'TREND_RP_CLASSEQ':
            w = equal_class_risk(w, sel, feat, sigd)
        if strategy == 'TREND_RP_CAP':
            w = cap_single_asset(w, sel, 0.10)
        if strategy == 'TREND_RP_CLASS50':
            w = cap_asset_class(w, sel, 0.50)
        if strategy == 'TREND_VT':
            sel = list(w[w > 1e-12].index)
            hist = close.loc[:sigd, sel].pct_change().tail(60)
            port = (hist.fillna(0.0) * (1.0 / len(sel))).sum(axis=1)
            v = float(port.std() * math.sqrt(TRADING_DAYS)) if len(port) > 20 else np.nan
            if pd.notna(v) and v > 0:
                w = w * min(1.0, 0.15 / v)
        return w
    if strategy in ('MOM3', 'DUALMOM'):
        m = feat['mom'].loc[sigd]
        cand = ok & m.notna()
        if strategy == 'DUALMOM':
            cand &= (m > 0)
        sel = list(m[cand].sort_values(ascending=False).index[:3])
        if strategy == 'MOM3':
            if sel:
                w[sel] = 1.0 / len(sel)
            return w
        if sel:
            w[sel] = 1.0 / 3.0
            rest = 1.0 - float(w.sum())
            if rest > 1e-12 and BOND in cols:
                w[BOND] += rest
        elif BOND in cols:
            w[BOND] = 1.0
        return w
    if strategy == 'VOLRP':
        sel = list(ok[ok].index)
        if sel:
            inv = 1.0 / feat['vol60'].loc[sigd, sel].astype(float)
            w[sel] = inv / inv.sum()
        return w
    if strategy == 'VT_EW':
        sel = list(ok[ok].index)
        if sel:
            w[sel] = 1.0 / len(sel)
            hist = close.loc[:sigd, sel].pct_change().tail(60)
            port = (hist.fillna(0.0) * (1.0 / len(sel))).sum(axis=1)
            v = float(port.std() * math.sqrt(TRADING_DAYS)) if len(port) > 20 else np.nan
            if pd.notna(v) and v > 0:
                w = w * min(1.0, 0.15 / v)
        return w
    raise ValueError(strategy)


def run_strategy(strategy, close, open_, feat, adv_min, cost=COST, codes=None):
    cols = list(codes) if codes is not None else list(close.columns)
    px = close[cols]
    op = open_[cols]
    feat_sub = {k: v[cols] for k, v in feat.items()}
    ret = px.pct_change()
    intraday = px / op - 1.0
    overnight = op / px.shift(1) - 1.0
    dates = px.index[(px.index >= START) & (px.index <= END)]
    all_dates = px.index[px.index <= END]
    month_groups = pd.Series(dates, index=dates).groupby([dates.year, dates.month])
    month_all = {}
    for k, g in month_groups:
        month_all[k] = list(pd.DatetimeIndex(g).values)
    all_groups = pd.Series(all_dates, index=all_dates).groupby([all_dates.year, all_dates.month])
    month_ends = pd.DatetimeIndex([pd.DatetimeIndex(g).values[-1] for _, g in all_groups])

    daily, turns, weight_rows = [], [], []
    prev_w = pd.Series(0.0, index=cols)
    for ym in sorted(month_all):
        days = month_all[ym]
        first = days[0]
        prior = month_ends[month_ends < first]
        if len(prior) == 0:
            continue
        sigd = prior[-1]
        w = signals_at(strategy, sigd, px, feat_sub, adv_min)
        to = float((w - prev_w).abs().sum())
        for i, d in enumerate(days):
            if d < START or d > END:
                continue
            if i == 0:
                r = float((prev_w * overnight.loc[d].fillna(0.0)).sum()
                          + (w * intraday.loc[d].fillna(0.0)).sum())
                r -= cost * to
            else:
                r = float((w * ret.loc[d].fillna(0.0)).sum())
            daily.append((d, r))
        active = w[w > 1e-12]
        weight_rows.append(dict(date=sigd, w=w, to=to, cash=max(0.0, 1.0 - float(w.sum())),
                                n=int((active > 0).sum())))
        turns.append(to)
        prev_w = w.copy()
    s = pd.Series(dict(daily)).sort_index()
    return s, pd.Series(turns), weight_rows


def max_drawdown(s):
    nav = (1.0 + s).cumprod()
    return float((nav / nav.cummax() - 1.0).min())


def metrics(s, turns=None):
    if len(s) == 0:
        return {}
    nav = (1.0 + s).cumprod()
    years = len(s) / TRADING_DAYS
    cagr = float(nav.iloc[-1] ** (1.0 / years) - 1.0)
    vol = float(s.std() * math.sqrt(TRADING_DAYS))
    sharpe = float(s.mean() / s.std() * math.sqrt(TRADING_DAYS)) if s.std() > 0 else 0.0
    mdd = max_drawdown(s)
    out = dict(cagr=round(cagr, 6), vol=round(vol, 6), sharpe=round(sharpe, 4),
               max_drawdown=round(mdd, 6),
               calmar=round(cagr / abs(mdd), 4) if mdd < 0 else None,
               n_days=int(len(s)))
    if turns is not None and len(turns):
        out['annual_turnover'] = round(float(turns.mean() * 12.0), 3)
    monthly = s.resample('M').apply(lambda x: (1.0 + x).prod() - 1.0)
    out['win_rate_month'] = round(float((monthly > 0).mean()), 4)
    out['yearly_returns'] = {str(y): round(float((1.0 + g).prod() - 1.0), 6)
                             for y, g in s.groupby(s.index.year)}
    return out


def summarize_weights(weight_rows):
    if not weight_rows:
        return {}
    n = len(weight_rows)
    avg_cash = float(np.mean([x['cash'] for x in weight_rows]))
    avg_n = float(np.mean([x['n'] for x in weight_rows]))
    cls = {'bond': 0.0, 'gold_commodity': 0.0, 'overseas': 0.0, 'domestic_equity': 0.0}
    cnt = {'bond': 0.0, 'gold_commodity': 0.0, 'overseas': 0.0, 'domestic_equity': 0.0}
    sums = {}
    for row in weight_rows:
        for k, v in row['w'].items():
            if v > 1e-12:
                sums[k] = sums.get(k, 0.0) + float(v)
                cls[class_of(k)] += float(v)
                cnt[class_of(k)] += 1.0
    return dict(avg_cash=round(avg_cash, 4), avg_n=round(avg_n, 2),
                avg_weights={k: round(v / n, 4) for k, v in sorted(sums.items(), key=lambda kv: -kv[1])[:5]},
                avg_class={k: round(v / n, 4) for k, v in cls.items()},
                avg_active_class={k: round(v / n, 2) for k, v in cnt.items()})


def capacity_stats(weight_rows, feat, cols):
    """按 5% ADV 上限反推单账户资金上限；ADV 单位人民币元。"""
    caps5, caps1 = [], []
    prev = None
    for row in weight_rows:
        w = row['w']
        adv = feat['adv20'].loc[row['date'], cols]
        delta = w.abs() if prev is None else (w - prev).abs()
        valid = adv[(adv > 0) & adv.notna()]
        if len(valid) == 0:
            continue
        ratio = (delta.reindex(valid.index).fillna(0.0) / valid).max()
        if ratio > 0:
            caps5.append(0.05 / ratio)
            caps1.append(0.01 / ratio)
        prev = w
    if not caps5:
        return {}
    return dict(cap_5pct_median_yi=round(float(np.median(caps5)) / 1e8, 2),
                cap_5pct_p10_yi=round(float(np.percentile(caps5, 10)) / 1e8, 2),
                cap_1pct_median_yi=round(float(np.median(caps1)) / 1e8, 2))


def block_bootstrap_diff(monthly_a, monthly_b, block=6, nboot=2000, seed=20261224):
    rng = np.random.RandomState(seed)
    a = np.asarray(monthly_a, dtype=float)
    b = np.asarray(monthly_b, dtype=float)
    n = min(len(a), len(b))
    a, b = a[-n:], b[-n:]

    def shp(x):
        sd = x.std(ddof=1)
        return x.mean() / sd * math.sqrt(12.0) if sd > 0 else 0.0

    obs = shp(a) - shp(b)
    nb = int(math.ceil(n / float(block)))
    vals = []
    for _ in range(nboot):
        starts = rng.randint(0, max(1, n - block + 1), size=nb)
        idx = np.concatenate([np.arange(s, min(s + block, n)) for s in starts])[:n]
        vals.append(shp(a[idx]) - shp(b[idx]))
    vals = np.asarray(vals)
    return dict(diff=round(obs, 4), lo=round(float(np.percentile(vals, 2.5)), 4),
                hi=round(float(np.percentile(vals, 97.5)), 4))


def universe_stats(close, feat, adv_min, dates):
    counts, ever = [], set()
    for d in dates[::5]:
        ok = base_eligible(close, feat, d, adv_min)
        counts.append(int(ok.sum()))
        if ok.any():
            ever.update(ok[ok].index)
    return dict(median=int(np.median(counts)) if counts else 0,
                min=int(min(counts)) if counts else 0,
                max=int(max(counts)) if counts else 0,
                ever_eligible=int(len(ever)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-dir', default=DEFAULT_DATA_DIR)
    ap.add_argument('--out', default=os.path.join(ROOT, 'research', 'v38', 'etf_universe_v38.json'))
    args = ap.parse_args()

    close_all, open_all, vol_all, last_dates = load_universe(args.data_dir)
    surf = {c for c, d in last_dates.items() if d >= SURV_END}
    delisted = sorted(set(last_dates) - surf)
    delisted_after_2019 = [c for c in delisted if last_dates[c] >= pd.Timestamp('2019-01-01')]
    variants = {
        'broad_all_20m': (close_all, open_all, vol_all, 2e7, None),
        'broad_surv_20m': (close_all[[c for c in close_all.columns if c in surf]],
                           open_all[[c for c in close_all.columns if c in surf]],
                           vol_all[[c for c in close_all.columns if c in surf]], 2e7, None),
        'broad_all_10m': (close_all, open_all, vol_all, 1e7, None),
        'broad_all_50m': (close_all, open_all, vol_all, 5e7, None),
    }
    v37cols = [c for c in V37_CODES if c in close_all.columns]
    variants['v37_16'] = (close_all[v37cols], open_all[v37cols], vol_all[v37cols], None, v37cols)
    strategies = ['BH300', '60_40', 'EW', 'TREND', 'MOM3', 'DUALMOM', 'VOLRP', 'VT_EW',
                  'TREND_VT', 'TREND_RP', 'TREND_RP_CAP', 'TREND_RP_CLASS50', 'TREND_RP_CLASSEQ']

    sample_dates = close_all.index[(close_all.index >= START) & (close_all.index <= END)]
    out = {
        'version': 'v38.0',
        'generated_for': 'theory v3.0.0 evidence-constrained allocation and ETF breadth appendix',
        'evidence_grade': 'B（探索性；非预注册、非独立样本外）',
        'data_note': ('本地 ETF 日线缓存，接口口径为 ADJUST_PREV（前复权，见 market_data.py）；'
                      '本版未独立审计分红/拆分处理，不把价格收益等同于经审计的总回报。'),
        'sample': {
            'files': int(len(close_all.columns)),
            'study_start': str(START.date()), 'study_end': str(END.date()),
            'n_days': int(len(sample_dates)),
            'survivors': int(len(surf)), 'delisted_total': int(len(delisted)),
            'delisted_after_2019': len(delisted_after_2019),
            'delisted_codes_after_2019': delisted_after_2019,
            'execution': 'month-end close signal; next trading day open execution; 5bp one-way cost',
            'liquidity_primary': '20-day median turnover >= 20 million RMB; history >= 200 trading days',
        },
        'variants': {},
    }

    for vname, (cl, op, vo, adv_min, codes) in variants.items():
        feat = build_features(cl, vo)
        cols = list(codes) if codes is not None else list(cl.columns)
        vres, curves = {}, {}
        uinfo = universe_stats(cl, feat, adv_min, sample_dates)
        for st in strategies:
            s, turns, wrows = run_strategy(st, cl, op, feat, adv_min, COST, codes=codes)
            m = metrics(s, turns)
            m['subperiods'] = {
                '2019-08_2022-12': metrics(s.loc[:'2022-12-31']),
                '2023-01_2026-12': metrics(s.loc['2023-01-01':]),
            }
            m['avg_weights'] = summarize_weights(wrows)
            m['capacity'] = capacity_stats(wrows, feat, cols)
            vres[st] = m
            curves[st] = s

        bm = {st: curves[st].resample('M').apply(lambda x: (1.0 + x).prod() - 1.0)
              for st in ['TREND_RP', 'TREND_RP_CLASSEQ', 'EW', 'BH300', 'TREND', 'VOLRP', 'MOM3']}
        boot = {}
        for a, b in [('TREND_RP', 'EW'), ('TREND_RP', 'BH300'), ('TREND_RP', 'TREND'),
                     ('TREND_RP', 'MOM3'), ('VOLRP', 'EW'),
                     ('TREND_RP_CLASSEQ', 'EW'), ('TREND_RP_CLASSEQ', 'TREND_RP')]:
            boot['%s-%s' % (a, b)] = block_bootstrap_diff(bm[a].values, bm[b].values)
        cost_sens = {}
        for st in ['TREND_RP', 'TREND_RP_CLASSEQ', 'TREND', 'EW', 'VOLRP', 'MOM3']:
            row = {}
            for c in (0.0, 0.0005, 0.0010, 0.0020):
                s2, t2, _ = run_strategy(st, cl, op, feat, adv_min, c, codes=codes)
                m2 = metrics(s2, t2)
                row[str(c)] = {k: m2[k] for k in ('cagr', 'sharpe', 'max_drawdown')}
            cost_sens[st] = row
        out['variants'][vname] = dict(n_assets=int(len(cl.columns)), universe=uinfo,
                                      strategies=vres, bootstrap=boot, cost_sensitivity=cost_sens)
        print('\n===', vname, 'assets', len(cl.columns), 'universe_med', uinfo.get('median'), '===')
        for st in strategies:
            m = vres[st]
            print('%-15s CAGR %6.2f%% Vol %5.1f%% Sharpe %5.2f MDD %6.1f%% Turn %4.2f' % (
                st, m['cagr'] * 100, m['vol'] * 100, m['sharpe'], m['max_drawdown'] * 100,
                m.get('annual_turnover', 0)))

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('WROTE', args.out)


if __name__ == '__main__':
    main()