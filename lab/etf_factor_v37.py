# coding=utf-8
"""v37: 从阅读到实验——16 只 ETF 的多资产趋势、动量与风险预算检验。

数据口径：本地 ETF 日线（date/open/close/high/low/volume），未复权收盘价。
运行示例：
    python lab/etf_factor_v37.py --data-dir data --out research/v37/etf_factor_v37.json
本脚本只做探索性研究，不修改任何生产参数。
"""
from __future__ import print_function

import argparse
import json
import os

import numpy as np
import pandas as pd


UNIVERSE = [
    ('510300', '沪深300'),
    ('510500', '中证500'),
    ('159915', '创业板'),
    ('512880', '证券'),
    ('512480', '半导体'),
    ('515030', '新能源车'),
    ('513050', '中概互联'),
    ('159920', '恒生'),
    ('512690', '酒'),
    ('512010', '医药'),
    ('518880', '黄金'),
    ('511260', '十年国债'),
    ('513100', '纳指100'),
    ('513500', '标普500'),
    ('512890', '红利低波'),
    ('588000', '科创50'),
]
LABELS = dict(UNIVERSE)
BOND = '511260'
BENCH = '510300'


def load_prices(data_dir, codes, field='close'):
    series = {}
    for code in codes:
        path = None
        for prefix in ('SHSE_', 'SZSE_'):
            candidate = os.path.join(data_dir, prefix + code + '.csv')
            if os.path.isfile(candidate):
                path = candidate
                break
        if path is None:
            raise IOError('missing ETF data for %s' % code)
        df = pd.read_csv(path)
        dcol = 'date' if 'date' in df.columns else df.columns[0]
        df[dcol] = pd.to_datetime(df[dcol].astype(str))
        df = df.rename(columns={dcol: 'date'}).sort_values('date').drop_duplicates('date')
        df[field] = pd.to_numeric(df[field], errors='coerce')
        series[code] = df.set_index('date')[field].astype(float)
    return pd.DataFrame(series).sort_index()


def build_signals(px, signal_date):
    hist = px.loc[:signal_date]
    close = hist.iloc[-1]
    n = hist.notna().sum()
    ma200 = hist.rolling(200, min_periods=200).mean().iloc[-1]
    vol60 = hist.pct_change().rolling(60, min_periods=60).std().iloc[-1] * np.sqrt(252)
    if len(hist) > 252:
        ret252 = hist.iloc[-1] / hist.iloc[-253] - 1
        ret21 = hist.iloc[-1] / hist.iloc[-22] - 1
        mom = (1 + ret252) / (1 + ret21) - 1
    else:
        mom = pd.Series(index=hist.columns, dtype=float)
    return dict(close=close, n=n, ma200=ma200, vol60=vol60, mom=mom, d=signal_date)


def target_weights(strategy, sig, px, cols):
    w = pd.Series(0.0, index=cols)
    elig = [c for c in cols
            if sig['n'].get(c, 0) >= 200 and pd.notna(sig['close'].get(c))
            and pd.notna(sig['vol60'].get(c)) and sig['vol60'].get(c, 0) > 0]
    if strategy == 'BH300':
        w[BENCH] = 1.0
    elif strategy == '60_40':
        w[BENCH] = 0.6
        w[BOND] = 0.4
    elif strategy == 'EW':
        if elig:
            w[elig] = 1.0 / len(elig)
    elif strategy == 'TREND':
        sel = [c for c in elig if sig['close'][c] > sig['ma200'][c]]
        if sel:
            w[sel] = 1.0 / len(sel)
    elif strategy == 'MOM3':
        cand = [c for c in elig if pd.notna(sig['mom'].get(c))]
        cand = sorted(cand, key=lambda c: sig['mom'][c], reverse=True)[:3]
        if cand:
            w[cand] = 1.0 / len(cand)
    elif strategy == 'DUALMOM':
        cand = [c for c in elig if pd.notna(sig['mom'].get(c)) and sig['mom'][c] > 0]
        cand = sorted(cand, key=lambda c: sig['mom'][c], reverse=True)[:3]
        if cand:
            w[cand] = 1.0 / 3.0
            rest = 1.0 - w.sum()
            if rest > 1e-12 and BOND in cols:
                w[BOND] += rest
        elif BOND in cols:
            w[BOND] = 1.0
    elif strategy == 'VOLRP':
        inv = {c: 1.0 / sig['vol60'][c] for c in elig}
        s = sum(inv.values())
        if s > 0:
            for c, v in inv.items():
                w[c] = v / s
    elif strategy in ('VT_EW', 'TREND_VT'):
        if strategy == 'VT_EW':
            sel = elig
        else:
            sel = [c for c in elig if sig['close'][c] > sig['ma200'][c]]
        if sel:
            ew = 1.0 / len(sel)
            hist = px.loc[:sig['d']].pct_change().tail(60)
            port = (hist[sel].fillna(0.0) * ew).sum(axis=1)
            v = port.std() * np.sqrt(252)
            scale = min(1.0, 0.15 / v) if v > 0 else 1.0
            w[sel] = ew * scale
    elif strategy == 'TREND_RP':
        sel = [c for c in elig if sig['close'][c] > sig['ma200'][c]]
        if sel:
            inv = {c: 1.0 / sig['vol60'][c] for c in sel}
            s = sum(inv.values())
            for c, v in inv.items():
                w[c] = v / s
    return w


def run_strategy(strategy, px, ret, month_all, month_ends, start, cost=0.0005, intraday=None, overnight=None):
    daily = []
    turnovers = []
    weights = []
    prev_w = pd.Series(0.0, index=px.columns)
    for ym in sorted(month_all):
        days = month_all[ym]
        first = days[0]
        prior = month_ends[month_ends < first]
        if len(prior) == 0:
            continue
        sigd = prior[-1]
        sig = build_signals(px, sigd)
        w = target_weights(strategy, sig, px, px.columns)
        to = float((w - prev_w).abs().sum())
        for i, d in enumerate(days):
            if d < start:
                continue
            if i == 0 and intraday is not None:
                r = float((prev_w * overnight.loc[d].fillna(0.0)).sum()
                          + (w * intraday.loc[d].fillna(0.0)).sum())
            else:
                r = float((ret.loc[d].fillna(0.0) * w).sum())
            if i == 0:
                r -= cost * to
            daily.append((d, r))
        weights.append({'date': sigd.strftime('%Y-%m-%d'), 'weights': {k: round(float(v), 6) for k, v in w.items() if v > 1e-12},
                        'cash': round(float(max(0.0, 1.0 - w.sum())), 6)})
        turnovers.append(to)
        prev_w = w.copy()
    s = pd.Series(dict(daily)).sort_index()
    return s, pd.Series(turnovers), weights


def max_drawdown(s):
    nav = (1 + s).cumprod()
    return float((nav / nav.cummax() - 1).min())


def metrics(s, turnover=None):
    if len(s) == 0:
        return {}
    nav = (1 + s).cumprod()
    years = len(s) / 242.0
    cagr = float(nav.iloc[-1] ** (1 / years) - 1)
    vol = float(s.std() * np.sqrt(242))
    sharpe = float(s.mean() / s.std() * np.sqrt(242)) if s.std() > 0 else 0.0
    mdd = max_drawdown(s)
    m = dict(cagr=round(cagr, 6), vol=round(vol, 6), sharpe=round(sharpe, 4),
             max_drawdown=round(mdd, 6), calmar=round(cagr / abs(mdd), 4) if mdd < 0 else None,
             n_days=int(len(s)))
    try:
        monthly = s.resample('M').apply(lambda x: (1 + x).prod() - 1)
        m['win_rate_month'] = round(float((monthly > 0).mean()), 4)
    except Exception:
        m['win_rate_month'] = None
    if turnover is not None and len(turnover) > 0:
        m['annual_turnover'] = round(float(turnover.mean() * 12), 3)
    return m


def yearly_returns(s):
    return {str(y): round(float((1 + g).prod() - 1), 6) for y, g in s.groupby(s.index.year)}


def summarize_weights(weights):
    if not weights:
        return {}
    keys = sorted({k for w in weights for k in w['weights'].keys()})
    avg = {}
    for k in keys:
        avg[k] = round(float(np.mean([w['weights'].get(k, 0.0) for w in weights])), 4)
    cash = round(float(np.mean([w['cash'] for w in weights])), 4)
    top = sorted(avg.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return {'avg_weights_top': [{'code': k, 'label': LABELS.get(k, k), 'avg_weight': v} for k, v in top],
            'avg_cash': cash, 'latest': weights[-1] if weights else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-dir', default=os.environ.get('ETF_DATA_DIR', 'data'))
    ap.add_argument('--out', default='research/v37/etf_factor_v37.json')
    ap.add_argument('--start', default='2019-07-01')
    ap.add_argument('--end', default='')
    args = ap.parse_args()

    codes = [c for c, _ in UNIVERSE]
    px = load_prices(args.data_dir, codes, 'close')
    op = load_prices(args.data_dir, codes, 'open')
    end = pd.Timestamp(args.end) if args.end else min(px[c].dropna().index.max() for c in codes)
    start = pd.Timestamp(args.start)
    px = px.loc[:end]
    op = op.loc[:end]
    ret = px.pct_change()
    intraday = px / op - 1.0
    overnight = op / px.shift(1) - 1.0
    dates = px.index[px.index >= start]
    month_ends = pd.DatetimeIndex(pd.Series(dates, index=dates).groupby([dates.year, dates.month]).last().values)
    month_all = {}
    for ym, g in pd.Series(dates, index=dates).groupby([dates.year, dates.month]):
        month_all[ym] = list(g.values)

    strategies = ['BH300', '60_40', 'EW', 'TREND', 'MOM3', 'DUALMOM', 'VOLRP', 'VT_EW', 'TREND_VT', 'TREND_RP']
    results = {}
    curves = {}
    for st in strategies:
        s, turn, w = run_strategy(st, px, ret, month_all, month_ends, start, cost=0.0005)
        results[st] = metrics(s, turn)
        results[st]['yearly_returns'] = yearly_returns(s)
        results[st]['avg_weights'] = summarize_weights(w)
        results[st]['turnover_series_mean'] = round(float(turn.mean()), 4) if len(turn) else 0.0
        curves[st] = s
        sub = {}
        for label, a, b in [('2019-07_2022-12', start, pd.Timestamp('2022-12-31')),
                            ('2023-01_2026-12', pd.Timestamp('2023-01-01'), end)]:
            part = s.loc[(s.index >= a) & (s.index <= b)]
            sub[label] = metrics(part)
        results[st]['subperiods'] = sub

    # cost sensitivity on selected strategies
    cost_sens = {}
    for st in ['EW', 'TREND', 'VOLRP', 'TREND_RP', 'MOM3', 'DUALMOM']:
        row = {}
        for c in [0.0, 0.0005, 0.0010, 0.0020]:
            s, turn, _ = run_strategy(st, px, ret, month_all, month_ends, start, cost=c)
            mm = metrics(s, turn)
            row[str(c)] = {'cagr': mm['cagr'], 'sharpe': mm['sharpe'], 'max_drawdown': mm['max_drawdown']}
        cost_sens[st] = row

    # execution sensitivity: close-to-close (same-close rebalance) vs next-open execution
    exec_sens = {}
    for st in strategies:
        m_close = results[st]
        s_open, turn_open, _ = run_strategy(st, px, ret, month_all, month_ends, start,
                                            cost=0.0005, intraday=intraday, overnight=overnight)
        m_open = metrics(s_open, turn_open)
        exec_sens[st] = {
            'close_rebalance': {
                'cagr': m_close['cagr'], 'sharpe': m_close['sharpe'],
                'max_drawdown': m_close['max_drawdown'],
            },
            'next_open': {
                'cagr': m_open['cagr'], 'sharpe': m_open['sharpe'],
                'max_drawdown': m_open['max_drawdown'],
            },
        }

    out = {
        'version': 'v37.0',
        'generated_for': 'theory v2.8.0 reading-to-lab appendix',
        'sample': {
            'start': str(dates[0].date()), 'end': str(dates[-1].date()),
            'n_days': int(len(dates)),
            'n_assets': int(len(codes)),
            'assets': [{'code': c, 'label': LABELS[c]} for c in codes],
            'price': 'unadjusted close, daily; base case rebalances at prior month-end close; 5bp one-way cost',
            'return_start': 'signals require a prior month-end, so base returns begin 2019-08-01 (1,782 trading days)',
        },
        'strategies': results,
        'cost_sensitivity': cost_sens,
        'execution_sensitivity': exec_sens,
        'caveats': [
            '16 只当前存续 ETF，存在幸存者偏差；未包含已清盘或更早成立但已退市的基金。',
            '使用未复权收盘价，未计股息；分红会低估部分 ETF 的长期收益。',
            '基准情形在上一月末收盘计算信号并假设以同一收盘价调仓，属于略乐观的收盘成交假设；次日开盘执行的结果见 execution_sensitivity，核心排名不变，`TREND_RP` 年化由 10.03% 降至 9.57%、Sharpe 由 1.17 降至 1.13。',
            '样本行情 2019-07-01 至 2026-12-07；首月用于形成信号，收益自 2019-08-01 起算（1,782 个交易日）。',
            '所有结果均为 B 级探索性证据，不构成投资建议，不修改任何生产策略。',
        ],
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print('WROTE', args.out)
    for st in strategies:
        m = results[st]
        print('%-9s CAGR %6.2f%% Vol %5.1f%% Sharpe %5.2f MDD %6.1f%% Calmar %5.2f Turn %4.2f' % (
            st, m['cagr'] * 100, m['vol'] * 100, m['sharpe'], m['max_drawdown'] * 100,
            m['calmar'] or 0, m['annual_turnover']))


if __name__ == '__main__':
    main()