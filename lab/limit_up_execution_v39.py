# coding=utf-8
"""v39: 涨停接力的可见收益与 T+1 可执行收益。

数据：A 股日线面板（code, date, open, close, high, low, volume, amount, pct, isST）。
口径：
  - 2022-01-01 至 2026-12-16；剔除价格、成交量为非正的行；
  - 上市/面板内不足 60 个交易日的样本不进入信号；
  - 涨停：pct 位于该板块涨停阈值附近且收盘等于最高价（封板到收盘）；
  - 信号日为 t，纸面收益为 close_t -> close_{t+1}；
  - 隔日为 open_{t+1}/close_t - 1，日内为 close_{t+1}/open_{t+1} - 1；
  - T+1 可执行收益为 open_{t+1} -> open_{t+2}（t+1 开盘买入，t+2 开盘卖出）；
  - 若 t+1 开盘已封涨停（gap >= 涨停阈值 - 0.6%），视为无法在开盘买入；
  - 成本按单边/往返口径另列，不改变信号与成交价。

用法：
  python lab/limit_up_execution_v39.py --data data/panel.parquet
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
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v39', 'limit_up_execution_v39.json')

BOARD20 = ('300', '301', '302', '688', '689')
START = '2022-01-01'
END = '2026-12-16'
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


def _stats(x):
    """Event-level mean/median/win rate and day-clustered t-stat."""
    x = pd.Series(x).dropna()
    if len(x) < 3:
        return dict(n=int(len(x)), mean=None, median=None, win=None, t_day=None)
    daily = x.groupby(level=0).mean() if isinstance(x.index, pd.MultiIndex) else None
    return dict(n=int(len(x)), mean=_safe(x.mean()), median=_safe(x.median()),
                win=_safe((x > 0).mean()))


def _day_t(series, daily_index):
    """series indexed by day; return mean, t of daily equal-weight series."""
    d = pd.Series(series, index=daily_index).dropna()
    if len(d) < 3:
        return None, None
    sd = d.std(ddof=1)
    t = d.mean() / (sd / math.sqrt(len(d))) if sd > 0 else None
    return _safe(d.mean()), _safe(t)


def _boot_ci(series, block=10, n_boot=2000, seed=SEED):
    """Moving-block bootstrap CI for the mean of a daily series."""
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
            'volume', 'amount', 'pct', 'isST']
    d = pd.read_parquet(path, columns=cols)
    d = d[(d['date'] >= START) & (d['date'] <= END)].copy()
    d = d[(d['open'] > 0) & (d['close'] > 0) & (d['high'] > 0) & (d['low'] > 0) &
          (d['volume'] > 0) & (d['amount'] > 0)]
    d = d.sort_values(['code', 'date']).reset_index(drop=True)
    cal = sorted(d['date'].unique())
    cmap = {x: i for i, x in enumerate(cal)}
    d['ci'] = d['date'].map(cmap).astype(np.int32)
    return d, cal


def build_signals(d, cal):
    g = d.groupby('code', sort=False)
    d['board20'] = d['code'].str[:3].isin(BOARD20)
    d['lim'] = np.where(d['isST'] == 1, 0.05,
                        np.where(d['board20'], 0.20, 0.10))
    d['lu'] = ((d['pct'] >= d['lim'] * 100.0 - 0.6) &
               (d['pct'] <= d['lim'] * 100.0 + 3.0) &
               (d['close'] >= d['high'] * 0.999))
    d['nrow'] = g.cumcount() + 1

    lu = d['lu'].values
    codes = d['code'].values
    st = np.zeros(len(d), dtype=np.int16)
    prev_code = None
    s = 0
    for i in range(len(d)):
        if codes[i] != prev_code:
            prev_code = codes[i]
            s = 0
        s = s + 1 if lu[i] else 0
        st[i] = s
    d['streak'] = st

    for k in (1, 2):
        d['ci%d' % k] = g['ci'].shift(-k)
        d['open%d' % k] = g['open'].shift(-k)
        d['close%d' % k] = g['close'].shift(-k)
        d['amt%d' % k] = g['amount'].shift(-k)

    d['v1'] = ((d['ci1'] == d['ci'] + 1) & (d['open1'] > 0) &
               (d['close1'] > 0) & (d['amt1'] > 0))
    d['v2'] = ((d['ci2'] == d['ci'] + 2) & (d['open2'] > 0) &
               (d['close2'] > 0) & (d['amt2'] > 0))
    d['paper'] = np.where(d['v1'], d['close1'] / d['close'] - 1.0, np.nan)
    d['gap'] = np.where(d['v1'], d['open1'] / d['close'] - 1.0, np.nan)
    d['intra'] = np.where(d['v1'], d['close1'] / d['open1'] - 1.0, np.nan)
    d['exec_oo'] = np.where(d['v1'] & d['v2'], d['open2'] / d['open1'] - 1.0, np.nan)
    d['exec_oc'] = np.where(d['v1'] & d['v2'], d['close2'] / d['open1'] - 1.0, np.nan)
    d['fill'] = d['gap'] < (d['lim'] - 0.006)

    sig = d[d['lu'] & (d['nrow'] > WARMUP) & d['v1'] & d['v2']].copy()
    sig['sg'] = np.where(sig['streak'] >= 5, '5+', sig['streak'].astype(str))

    # 同日等权市场基准
    mkt = d.groupby('ci')[['paper', 'gap', 'intra', 'exec_oo', 'exec_oc']].mean()
    sig['mkt_paper'] = sig['ci'].map(mkt['paper'])
    sig['mkt_exec'] = (sig['ci'] + 1).map(mkt['exec_oo'])
    sig['ex_paper'] = sig['paper'] - sig['mkt_paper']
    sig['ex_exec'] = sig['exec_oo'] - sig['mkt_exec']
    return sig, mkt


def group_table(sig, col):
    rows = []
    for key, x in sig.groupby(col, sort=True):
        daily = x.groupby('ci')['exec_oo'].mean()
        _, t_exec = _day_t(daily.values, daily.index)
        daily_p = x.groupby('ci')['paper'].mean()
        _, t_paper = _day_t(daily_p.values, daily_p.index)
        rows.append(dict(
            group=str(key), n=int(len(x)),
            paper=_safe(x['paper'].mean()), gap=_safe(x['gap'].mean()),
            intraday=_safe(x['intra'].mean()),
            exec_oo=_safe(x['exec_oo'].mean()), exec_oc=_safe(x['exec_oc'].mean()),
            excess_paper=_safe(x['ex_paper'].mean()),
            excess_exec=_safe(x['ex_exec'].mean()),
            win_exec=_safe((x['exec_oo'] > 0).mean()),
            fill=_safe(x['fill'].mean()), t_paper=_safe(t_paper), t_exec=_safe(t_exec)))
    return rows


def portfolio_stats(daily_returns):
    r = pd.Series(daily_returns).dropna()
    if len(r) < 3:
        return None
    mu = r.mean()
    sd = r.std(ddof=1)
    ann = mu * 242.0
    vol = sd * math.sqrt(242.0)
    eq = (1.0 + r).cumprod()
    mdd = (eq / eq.cummax() - 1.0).min()
    return dict(days=int(len(r)), mean_daily=_safe(mu),
                ann_arith=_safe(ann), vol_ann=_safe(vol),
                sharpe=_safe(ann / vol) if vol > 0 else None,
                max_drawdown=_safe(mdd), win_daily=_safe((r > 0).mean()),
                cumulative=_safe(eq.iloc[-1] - 1.0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    d, cal = load_panel(args.data)
    sig, mkt = build_signals(d, cal)
    sig = sig.reset_index(drop=True)

    out = {}
    out['version'] = 'v39.0'
    out['generated_for'] = 'theory v3.1 attention premium and T+1 execution boundary'
    out['evidence_grade'] = 'B'
    out['data_note'] = (
        'A-share daily panel, 2022-01-01 to 2026-12-16, local research cache; '
        'prices are as provided by the data vendor and were not independently audited '
        'for dividends, splits, or delisting coverage. Limit-up uses pct near the board '
        'limit and close at the high; sealed close is treated as non-executable.')
    out['sample'] = dict(
        start=START, end=END, n_days=int(len(cal)),
        n_stocks=int(d['code'].nunique()), n_rows=int(len(d)),
        n_limit_up=int(d['lu'].sum()), n_signals=int(len(sig)),
        fill_rate=_safe(sig['fill'].mean()),
        avg_daily_signals=_safe(len(sig) / float(len(cal))))

    # 总体与成交约束
    all_rows = []
    for name, x in (('all', sig), ('fill', sig[sig['fill']]),
                    ('nofill', sig[~sig['fill']])):
        daily = x.groupby('ci')['exec_oo'].mean()
        _, t_exec = _day_t(daily.values, daily.index)
        daily_p = x.groupby('ci')['paper'].mean()
        _, t_paper = _day_t(daily_p.values, daily_p.index)
        all_rows.append(dict(
            subset=name, n=int(len(x)),
            paper=_safe(x['paper'].mean()), gap=_safe(x['gap'].mean()),
            intraday=_safe(x['intra'].mean()),
            exec_oo=_safe(x['exec_oo'].mean()), exec_oc=_safe(x['exec_oc'].mean()),
            excess_paper=_safe(x['ex_paper'].mean()),
            excess_exec=_safe(x['ex_exec'].mean()),
            win_paper=_safe((x['paper'] > 0).mean()),
            win_exec=_safe((x['exec_oo'] > 0).mean()),
            fill=_safe(x['fill'].mean()),
            t_paper=_safe(t_paper), t_exec=_safe(t_exec)))
    out['overall'] = all_rows

    out['by_streak'] = group_table(sig, 'sg')
    sig['year'] = sig['date'].str[:4]
    out['by_year'] = group_table(sig, 'year')
    sig['board'] = np.where(sig['board20'], '20cm', '10cm')
    out['by_board'] = group_table(sig, 'board')

    # 次日开盘缺口分桶（仅可买子样本）
    fill = sig[sig['fill']].copy()
    bins = [-1.0, 0.0, 0.02, 0.04, 0.06, 0.08, 1.0]
    labels = ['<0', '0~2%', '2~4%', '4~6%', '6~8%', '>8%']
    fill['gap_bucket'] = pd.cut(fill['gap'], bins=bins, labels=labels, right=True)
    gap_rows = []
    for key, x in fill.groupby('gap_bucket', observed=True):
        daily = x.groupby('ci')['exec_oo'].mean()
        _, t_exec = _day_t(daily.values, daily.index)
        gap_rows.append(dict(bucket=str(key), n=int(len(x)),
                             gap=_safe(x['gap'].mean()),
                             exec_oo=_safe(x['exec_oo'].mean()),
                             exec_oc=_safe(x['exec_oc'].mean()),
                             win=_safe((x['exec_oo'] > 0).mean()),
                             t_exec=_safe(t_exec)))
    out['by_gap_bucket'] = gap_rows

    # 流动性分桶
    sig['amt_q'] = pd.qcut(sig['amount'], 4, labels=['Q1', 'Q2', 'Q3', 'Q4'],
                           duplicates='drop')
    amt_rows = []
    for key, x in sig.groupby('amt_q', observed=True):
        amt_rows.append(dict(bucket=str(key), n=int(len(x)),
                             mean_amount=_safe(x['amount'].mean()),
                             paper=_safe(x['paper'].mean()),
                             exec_oo=_safe(x['exec_oo'].mean()),
                             win=_safe((x['exec_oo'] > 0).mean())))
    out['by_liquidity'] = amt_rows

    # 子区间与稳健性
    sub = []
    for name, x in (('2022_2023', sig[sig['year'].isin(['2022', '2023'])]),
                    ('2024_2026', sig[sig['year'].isin(['2024', '2025', '2026'])]),
                    ('non_ST', sig[sig['isST'] == 0]),
                    ('amount_ge_1e8', sig[sig['amount'] >= 1e8])):
        daily = x.groupby('ci')['exec_oo'].mean()
        _, t_exec = _day_t(daily.values, daily.index)
        sub.append(dict(subset=name, n=int(len(x)),
                        paper=_safe(x['paper'].mean()),
                        gap=_safe(x['gap'].mean()),
                        exec_oo=_safe(x['exec_oo'].mean()),
                        fill=_safe(x['fill'].mean()), t_exec=_safe(t_exec)))
    out['subsets'] = sub

    # 成本敏感性（往返，从 T+1 可执行收益扣除）
    cost_rows = []
    for bp in (0, 10, 20, 30):
        x = fill['exec_oo'] - bp / 10000.0
        daily = x.groupby(fill['ci']).mean()
        _, t = _day_t(daily.values, daily.index)
        cost_rows.append(dict(cost_bp=bp, mean=_safe(x.mean()), t_exec=_safe(t),
                              win=_safe((x > 0).mean())))
    out['cost_sensitivity'] = cost_rows

    # 组合日收益：纸面（信号日收盘到次日收盘）与可执行（次日开盘到再下日开盘）
    paper_pf = sig.groupby('ci')['paper'].mean().reindex(range(0, len(cal))).fillna(0.0)
    fill_entry = fill['ci'] + 1
    exec_pf = fill.groupby(fill_entry)['exec_oo'].mean().reindex(
        range(1, len(cal))).fillna(0.0)
    out['portfolio'] = dict(
        paper_close_to_close=portfolio_stats(paper_pf),
        exec_fill_open_to_open=portfolio_stats(exec_pf),
        exec_fill_excess_vs_ew=portfolio_stats(
            exec_pf - mkt['exec_oo'].reindex(exec_pf.index).fillna(0.0)))

    # Bootstrap：纸面与可执行的日度差、可执行收益本身
    paired = sig.groupby('ci')[['paper', 'exec_oo']].mean()
    diff = (paired['paper'] - paired['exec_oo']).dropna()
    out['bootstrap'] = dict(
        block_days=10, n_boot=2000, seed=SEED,
        paper_minus_exec_mean=_safe(diff.mean()),
        paper_minus_exec_ci=_boot_ci(diff.values),
        exec_fill_mean=_safe(fill['exec_oo'].mean()),
        exec_fill_ci=_boot_ci(fill.groupby('ci')['exec_oo'].mean().values))

    out['limits'] = [
        '日线面板不能识别盘中封板、炸板与封单强度；收盘封板只是必要条件。',
        'T+1 可执行收益用开盘价买卖，未模拟集合竞价排队、涨跌停无法成交与冲击成本。',
        '开盘已封涨停的样本被标为不可买；其纸面收益更高，不能作为可实现收益。',
        '未独立审计分红、拆细与退市样本覆盖；结论限于本地面板与 2022–2026 年区间。',
        '这是对既有执行边界理论的 B 级样本外测量，不是 A 级预注册确认。']

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    io.open(args.out, 'w', encoding='utf-8').write(
        json.dumps(out, ensure_ascii=False, indent=1))

    print('signals=%d days=%d stocks=%d fill=%.3f' % (
        len(sig), len(cal), d['code'].nunique(), sig['fill'].mean()))
    for r in out['overall']:
        print('%-6s n=%6d paper=%+.2f%% gap=%+.2f%% intra=%+.2f%% '
              'exec_oo=%+.2f%% exec_oc=%+.2f%% t_exec=%.2f' % (
                  r['subset'], r['n'], r['paper'] * 100, r['gap'] * 100,
                  r['intraday'] * 100, r['exec_oo'] * 100, r['exec_oc'] * 100,
                  r['t_exec'] if r['t_exec'] is not None else float('nan')))
    print('out=' + args.out)


if __name__ == '__main__':
    main()