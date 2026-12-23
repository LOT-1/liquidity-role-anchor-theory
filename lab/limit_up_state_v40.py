# coding=utf-8
"""v40: 涨停接力的状态条件——低位、突破、换手与市场情绪。

在 v39 的 T+1 可执行收益口径上，增加信号日收盘即可观察的事前状态：
  - 首板/连板高度（沿用 v39 的 streak）；
  - 前 20 日涨幅（用 t-1 及更早收盘计算，不含信号日）；
  - 距前 60 日最高价的距离（用信号日收盘，不含更晚信息）；
  - 信号日换手率、成交额相对前 20 日均值；
  - 全市场涨停家数（日度情绪，信号日收盘已知）。

所有分组都在“次日开盘可买”子样本内描述；阈值使用全样本五分位或固定
区间，仅用于探索性统计，不是可实施规则。输出只写研究 JSON，不修改生产参数。

用法：
  python lab/limit_up_state_v40.py --data data/panel.parquet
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

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import limit_up_execution_v39 as v39

ROOT = os.path.dirname(HERE)
DEFAULT_DATA = os.path.join(ROOT, 'data', 'panel.parquet')
DEFAULT_OUT = os.path.join(ROOT, 'research', 'v40', 'limit_up_state_v40.json')

COLS = ['code', 'date', 'open', 'close', 'high', 'low', 'volume', 'amount',
        'amplitude', 'pct', 'turnover', 'isST']
START = v39.START
END = v39.END
SEED = 20261224


def _safe(x):
    return v39._safe(x)


def _day_stats(x):
    """Event mean and day-equal-weight mean/t for x['exec_oo']."""
    daily = x.groupby('ci')['exec_oo'].agg(['size', 'mean'])
    day_mean = _safe(daily['mean'].mean())
    t_day = None
    if len(daily) >= 3:
        sd = daily['mean'].std(ddof=1)
        if sd > 0:
            t_day = _safe(daily['mean'].mean() / (sd / math.sqrt(len(daily))))
    return day_mean, t_day, int(daily.shape[0]), daily


def _row(x, group_name=None):
    day_mean, t_day, n_days, daily = _day_stats(x)
    event_mean = _safe(x['exec_oo'].mean())
    corr = None
    if len(daily) >= 3 and daily['size'].std(ddof=1) > 0 and daily['mean'].std(ddof=1) > 0:
        corr = _safe(np.corrcoef(daily['size'], daily['mean'])[0, 1])
    d = dict(
        n=int(len(x)), n_days=n_days,
        paper=_safe(x['paper'].mean()), gap=_safe(x['gap'].mean()),
        gap_next=_safe(x['gap_next'].mean()),
        intraday=_safe(x['intra'].mean()),
        exec_oo=event_mean, exec_oc=_safe(x['exec_oc'].mean()),
        excess_exec=_safe(x['ex_exec'].mean()),
        win_exec=_safe((x['exec_oo'] > 0).mean()),
        day_mean=day_mean, t_day=t_day,
        event_minus_day=_safe(event_mean - day_mean) if day_mean is not None else None,
        count_return_corr=corr)
    if group_name is not None:
        d['group'] = str(group_name)
    return d


def load_state_panel(path):
    d = pd.read_parquet(path, columns=COLS)
    d = d[(d['date'] >= START) & (d['date'] <= END)].copy()
    d = d[(d['open'] > 0) & (d['close'] > 0) & (d['high'] > 0) & (d['low'] > 0) &
          (d['volume'] > 0) & (d['amount'] > 0)]
    d = d.sort_values(['code', 'date']).reset_index(drop=True)
    cal = sorted(d['date'].unique())
    cmap = {x: i for i, x in enumerate(cal)}
    d['ci'] = d['date'].map(cmap).astype(np.int32)

    g = d.groupby('code', sort=False)
    d['ret'] = g['close'].pct_change()
    d['pre20'] = g['close'].shift(1) / g['close'].shift(21) - 1.0
    d['pre5'] = g['close'].shift(1) / g['close'].shift(6) - 1.0
    d['high60_prior'] = g['high'].transform(
        lambda s: s.shift(1).rolling(60, min_periods=20).max())
    d['dist_high60'] = d['close'] / d['high60_prior'] - 1.0
    d['vol20'] = g['ret'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).std())
    d['turn20'] = g['turnover'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    d['amt20'] = g['amount'].transform(
        lambda s: s.shift(1).rolling(20, min_periods=15).mean())
    d['turn_ratio'] = d['turnover'] / d['turn20']
    d['amt_ratio'] = d['amount'] / d['amt20']
    return d, cal


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', default=DEFAULT_DATA)
    ap.add_argument('--out', default=DEFAULT_OUT)
    args = ap.parse_args()

    d, cal = load_state_panel(args.data)
    sig, mkt = v39.build_signals(d, cal)
    sig = sig.copy()
    sig['n_lu'] = sig['ci'].map(d.groupby('ci')['lu'].sum())
    sig['ew_ret'] = sig['ci'].map(d.groupby('ci')['ret'].mean())
    sig['gap_next'] = np.where(
        sig['v2'], sig['open2'] / sig['close1'] - 1.0, np.nan)

    fill = sig[sig['fill']].copy()
    # 固定分位边界：仅用于描述性分组，不是交易规则。
    pre_edges = pd.qcut(fill['pre20'], 5, retbins=True)[1]
    nlu_edges = pd.qcut(fill['n_lu'], 5, retbins=True)[1]
    fill['pre20_q'] = pd.qcut(
        fill['pre20'], 5, labels=['Q1', 'Q2', 'Q3', 'Q4', 'Q5'])
    fill['n_lu_q'] = pd.qcut(
        fill['n_lu'], 5, labels=['Q1', 'Q2', 'Q3', 'Q4', 'Q5'])

    fill['streak_g'] = np.where(
        fill['streak'] >= 5, '5+', fill['streak'].astype(str))
    fill['dist_g'] = pd.cut(
        fill['dist_high60'], bins=[-1.0, -0.20, -0.10, -0.05, 0.0, 1.0],
        labels=['<-20%', '-20~-10%', '-10~-5%', '-5~0', '新高'])
    fill['turn_g'] = pd.cut(
        fill['turnover'], bins=[0.0, 3.0, 7.0, 15.0, 1000.0],
        labels=['<3%', '3-7%', '7-15%', '>15%'])
    fill['amt_ratio_g'] = pd.cut(
        fill['amt_ratio'], bins=[0.0, 1.0, 2.0, 3.0, 1000.0],
        labels=['<1', '1-2', '2-3', '>3'])
    fill['year'] = fill['date'].str[:4]
    fill['board'] = np.where(fill['board20'], '20cm', '10cm')

    out = {}
    out['version'] = 'v40.0'
    out['generated_for'] = 'theory v3.2 state dependence of limit-up execution'
    out['evidence_grade'] = 'B'
    out['data_note'] = (
        'Same A-share daily panel and signal definition as v39 (2022-01-01 to '
        '2026-12-16). State variables use information observable at the signal '
        'day close (pre20 uses data through t-1; distance to 60-day high uses '
        'same-day close). Groups are descriptive, full-sample quantiles, not '
        'trading rules; no production parameter is changed.')
    out['sample'] = dict(
        start=START, end=END, n_days=int(len(cal)),
        n_stocks=int(d['code'].nunique()), n_rows=int(len(d)),
        n_signals=int(len(sig)), n_fill=int(len(fill)),
        fill_rate=_safe(len(fill) / float(len(sig))),
        n_first_board_fill=int((fill['streak'] == 1).sum()))
    out['quantile_edges'] = dict(
        pre20=[float(x) for x in pre_edges],
        n_lu=[float(x) for x in nlu_edges],
        dist_high60=['<-20%', '-20~-10%', '-10~-5%', '-5~0', '新高'],
        turnover=['<3%', '3-7%', '7-15%', '>15%'],
        amt_ratio=['<1', '1-2', '2-3', '>3'])

    tables = {}
    for name, col in (
            ('by_streak', 'streak_g'),
            ('by_pre20', 'pre20_q'),
            ('by_dist_high60', 'dist_g'),
            ('by_turnover', 'turn_g'),
            ('by_amount_ratio', 'amt_ratio_g'),
            ('by_market_breadth', 'n_lu_q')):
        rows = []
        for key, x in fill.groupby(col, observed=True):
            r = _row(x, key)
            if name == 'by_market_breadth':
                r['mean_n_lu'] = _safe(x['n_lu'].mean())
            elif name == 'by_pre20':
                r['mean_pre20'] = _safe(x['pre20'].mean())
            elif name == 'by_dist_high60':
                r['mean_dist_high60'] = _safe(x['dist_high60'].mean())
            elif name == 'by_turnover':
                r['mean_turnover'] = _safe(x['turnover'].mean())
            elif name == 'by_amount_ratio':
                r['mean_amt_ratio'] = _safe(x['amt_ratio'].mean())
            rows.append(r)
        tables[name] = rows
    out['state_tables'] = tables
    out['overall_fill'] = _row(fill)
    ident_err = np.abs((1.0 + fill['exec_oo']) -
                       (1.0 + fill['paper']) * (1.0 + fill['gap_next']) /
                       (1.0 + fill['gap']))
    out['identity_check'] = dict(
        formula='1+exec_oo=(1+paper)*(1+gap_next)/(1+gap)',
        max_abs_error=float(ident_err.max()),
        mean_abs_error=float(ident_err.mean()),
        note='Exact accounting identity; no behavioral assumption.')

    fb = fill[fill['streak'] == 1].copy()
    out['first_board'] = dict(
        overall=_row(fb),
        by_pre20=[_row(x, k) for k, x in fb.groupby('pre20_q', observed=True)],
        by_market_breadth=[_row(x, k) for k, x in fb.groupby('n_lu_q', observed=True)],
        by_dist_high60=[_row(x, k) for k, x in fb.groupby('dist_g', observed=True)],
    )

    grid = []
    for q in ('Q1', 'Q2', 'Q3', 'Q4', 'Q5'):
        for r in ('Q1', 'Q2', 'Q3', 'Q4', 'Q5'):
            x = fb[(fb['pre20_q'] == q) & (fb['n_lu_q'] == r)]
            row = _row(x, q + '_' + r)
            row['pre20_q'] = q
            row['n_lu_q'] = r
            grid.append(row)
    out['first_board_pre20_x_breadth'] = grid

    # 事后看起来最强的格子：首板 + 前 20 日弱 + 高情绪。
    # 仅作为“统计幻觉/待预注册候选”记录，不能直接升级为策略。
    ex = fb[(fb['pre20_q'] == 'Q1') & (fb['n_lu_q'] == 'Q5')].copy()
    day = ex.groupby('ci')['exec_oo'].mean()
    ex_row = _row(ex)
    cost_rows = []
    for bp in (0, 10, 20, 30):
        cost_rows.append(dict(
            cost_bp=bp,
            event_mean=_safe(ex['exec_oo'].mean() - bp / 10000.0),
            day_mean=_safe(day.mean() - bp / 10000.0),
            win_exec=_safe((ex['exec_oo'] - bp / 10000.0 > 0).mean())))
    yearly = []
    for y, x in ex.groupby('year'):
        r = _row(x, y)
        r['year'] = str(y)
        yearly.append(r)
    boards = [_row(x, k) for k, x in ex.groupby('board')]
    out['candidate_exception'] = dict(
        name='first_board_low_pre20_high_breadth',
        definition='streak==1 & pre20<=Q1 edge & n_lu>=Q5 edge',
        n=int(len(ex)), n_days=int(ex['ci'].nunique()),
        day_mean=_safe(day.mean()),
        t_day=_day_stats(ex)[1],
        event_mean=_safe(ex['exec_oo'].mean()),
        paper=_safe(ex['paper'].mean()),
        gap=_safe(ex['gap'].mean()),
        gap_next=_safe(ex['gap_next'].mean()),
        excess_exec=_safe(ex['ex_exec'].mean()),
        win_exec=_safe((ex['exec_oo'] > 0).mean()),
        event_minus_day=ex_row['event_minus_day'],
        count_return_corr=ex_row['count_return_corr'],
        mean_signals_per_day=_safe(len(ex) / float(ex['ci'].nunique())),
        bootstrap_day_ci=v39._boot_ci(day.values, seed=SEED),
        bootstrap_event_ci=v39._boot_ci(ex['exec_oo'].values, seed=SEED),
        by_year=yearly, by_board=boards, cost_sensitivity=cost_rows,
        multiple_testing_note=(
            '25 cells were compared in the first-board pre20 x breadth grid; '
            'the best cell t_day is not significant, has only {} trading days, '
            'and is negative in 2022. Treat as a candidate for preregistration, '
            'not as evidence of an executable edge.').format(ex['ci'].nunique()))

    # 滚动阈值诊断：阈值只取过去 120 个交易日，避免全样本分位的前视。
    # pre20 的阈值来自过去 120 个交易日可买信号的 pooled 20% 分位；
    # n_lu 的阈值来自过去 120 个交易日全市场涨停家数的 80% 分位。
    nlu_series = d.groupby('ci')['lu'].sum().reindex(range(len(cal))).fillna(0.0).values
    by_day = fill.groupby('ci')['pre20'].apply(list).to_dict()
    roll_th = {}
    for t in range(120, len(cal)):
        vals = []
        for s in range(t - 120, t):
            v = by_day.get(s)
            if v:
                vals.extend(v)
        if len(vals) >= 500:
            roll_th[t] = (float(np.quantile(np.array(vals), 0.2)),
                          float(np.quantile(nlu_series[t - 120:t], 0.8)))
    fb_roll = fb.copy()
    fb_roll['q1_roll'] = fb_roll['ci'].map(
        lambda t: roll_th.get(t, (np.nan, np.nan))[0])
    fb_roll['q5_roll'] = fb_roll['ci'].map(
        lambda t: roll_th.get(t, (np.nan, np.nan))[1])
    roll = fb_roll[fb_roll['pre20'] <= fb_roll['q1_roll']]
    roll = roll[roll['n_lu'] >= roll['q5_roll']]
    roll_day = roll.groupby('ci')['exec_oo'].mean()
    roll_row = _row(roll)
    roll_year = []
    for y, x in roll.groupby('year'):
        r = _row(x, y)
        r['year'] = str(y)
        roll_year.append(r)
    roll_cost = []
    for bp in (0, 10, 20, 30):
        roll_cost.append(dict(
            cost_bp=bp,
            event_mean=_safe(roll['exec_oo'].mean() - bp / 10000.0),
            day_mean=_safe(roll_day.mean() - bp / 10000.0)))
    out['rolling_candidate'] = dict(
        definition=('same first-board candidate; pre20 Q1 threshold from prior '
                    '120 trading days of fill signals (min 500 obs); n_lu Q5 '
                    'threshold from prior 120 trading days'),
        n=int(len(roll)), n_days=int(roll['ci'].nunique()),
        paper=_safe(roll['paper'].mean()), gap=_safe(roll['gap'].mean()),
        gap_next=_safe(roll['gap_next'].mean()),
        event_mean=_safe(roll['exec_oo'].mean()),
        day_mean=roll_row['day_mean'], t_day=roll_row['t_day'],
        excess_exec=_safe(roll['ex_exec'].mean()),
        win_exec=_safe((roll['exec_oo'] > 0).mean()),
        event_minus_day=roll_row['event_minus_day'],
        count_return_corr=roll_row['count_return_corr'],
        mean_signals_per_day=_safe(len(roll) / float(roll['ci'].nunique())),
        bootstrap_day_ci=v39._boot_ci(roll_day.values, seed=SEED),
        by_year=roll_year, cost_sensitivity=roll_cost)

    # 对照：低位首板、全市场高情绪首板、创新高首板。
    contrasts = [
        ('first_board_all', fb),
        ('first_board_low_pre20', fb[fb['pre20_q'] == 'Q1']),
        ('first_board_high_breadth', fb[fb['n_lu_q'] == 'Q5']),
        ('first_board_new_high', fb[fb['dist_high60'] >= 0]),
        ('first_board_low_dist', fb[fb['dist_high60'] < -0.20]),
        ('first_board_low_pre20_high_breadth', ex),
    ]
    out['contrasts'] = []
    for name, x in contrasts:
        r = _row(x, name)
        r['subset'] = name
        out['contrasts'].append(r)

    out['limits'] = [
        '分组阈值来自全样本五分位；若用于未来样本，应改用滚动或当日可得的分位阈值，当前结果仅作描述性证据。',
        '25 个首板状态格子的比较没有做多重检验校正；最强格子的 t_day 不显著，不能据此构造策略。',
        '日线面板不能识别封板时间、封单金额、开板次数与龙虎榜席位；H39 与 H40 仍未被检验。',
        '开盘价成交是乐观上界；未模拟封板排队、滑点、冲击成本与不可成交的盘中开板。',
        '研究只做统计测量，不修改 01、02 的生产逻辑、参数、TAG、账户或状态文件。']

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    io.open(args.out, 'w', encoding='utf-8').write(
        json.dumps(out, ensure_ascii=False, indent=1))

    print('version=%s fill=%d first_board=%d' % (
        out['version'], len(fill), len(fb)))
    for name, x in contrasts:
        r = _row(x, name)
        print('%-36s n=%5d days=%4d paper=%+.2f%% exec=%+.2f%% day=%+.2f%% t=%s' % (
            name, r['n'], r['n_days'], r['paper'] * 100, r['exec_oo'] * 100,
            (r['day_mean'] or 0) * 100,
            ('%.2f' % r['t_day']) if r['t_day'] is not None else 'NA'))
    print('out=' + args.out)


if __name__ == '__main__':
    main()