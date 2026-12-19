# coding=utf-8
"""执行楔子与可成交性边界实证（理论 v0.2，2026-12-19）

样本：v21.5 干净口径 99 个交易日（2026-07-15 ~ 2026-12-08），top5，10bp 成本，
      10:30 收盘出场；另用 5 日 3 秒 tick（与分钟重叠 3 日、56 只、168 券日）验证执行楔子。
输出：research/v23/execution_boundary_tests.json。只读数据，不改生产。
"""
from __future__ import print_function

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
import bt_clean as bc  # noqa: E402
import bt_rrst_style as bs  # noqa: E402
import anchor_theory_tests as at  # noqa: E402

TICK = os.environ.get(
    'CB_TICK_PATH',
    r'<DATA_ROOT>\tick\cb_tick_5d.parquet')
OUT_DIR = os.path.join(os.path.dirname(HERE), 'research', 'v23')
OUT = os.path.join(OUT_DIR, 'execution_boundary_tests.json')
COST = 0.0010


def _stats(v):
    v = np.asarray(v, float)
    n = len(v)
    if n < 2:
        return {'days': int(n)}
    mean = float(v.mean())
    t = float(mean / (v.std(ddof=1) / math.sqrt(n)))
    cum = np.cumprod(1.0 + v / 100.0)
    dd = float(((cum / np.maximum.accumulate(cum)) - 1.0).min() * 100.0)
    return {'days': int(n), 'mean_pct': round(mean, 4), 't': round(t, 2),
            'win_rate_pct': round(float((v > 0).mean() * 100.0), 1),
            'max_dd_pct': round(dd, 2), 'cum_pct': round(float((cum[-1] - 1.0) * 100.0), 2)}


def _daily(picks, entry_fn, cost=COST, exit_col='c1030'):
    daily, trades = [], []
    for day, names in picks:
        if not names:
            daily.append(0.0)
            continue
        c = t_global[(t_global['date'] == day) & (t_global['sym'].isin(names))]
        if not len(c):
            daily.append(0.0)
            continue
        w = min(0.90 / len(c), 0.45)
        ent = entry_fn(c)
        r = c[exit_col] / ent - 1.0 - cost
        daily.append(float((r.fillna(0.0) * w).sum()))
        trades.extend(r.dropna().tolist())
    return np.asarray(daily) * 100.0, trades


def _bisect(fn, lo, hi, tol=1e-7, n=80):
    flo, fhi = fn(lo), fn(hi)
    if flo * fhi > 0:
        return None
    for _ in range(n):
        mid = 0.5 * (lo + hi)
        fm = fn(mid)
        if abs(fm) < tol:
            return mid
        if flo * fm <= 0:
            hi, fhi = mid, fm
        else:
            lo, flo = mid, fm
    return 0.5 * (lo + hi)


def tick_stats():
    d = pd.read_parquet(TICK)
    d['date'] = pd.to_datetime(d['ts'].dt.date)
    d['sec'] = (d['ts'].dt.hour * 3600 + d['ts'].dt.minute * 60 +
                d['ts'].dt.second + d['ts'].dt.microsecond / 1e6)
    d = d.sort_values(['sym', 'date', 'sec']).reset_index(drop=True)
    clean = bc.build_clean()
    clean['date'] = pd.to_datetime(clean['date'])
    lk = clean.set_index(['sym', 'date'])
    T0 = 9 * 3600
    recs = []
    paths = {}
    for (sym, day), g in d.groupby(['sym', 'date'], sort=False):
        key = (sym.replace('.', '_'), day)
        if key not in lk.index:
            continue
        row = lk.loc[key]
        prev = float(row['prev'])
        a = g[(g['sec'] >= T0 + 25 * 60) & (g['px'] > 0)]
        if not len(a):
            continue
        op = float(a.iloc[0]['px'])
        c = g[(g['sec'] >= T0 + 30 * 60) & (g['sec'] <= T0 + 10 * 3600 + 30 * 60)]
        if not len(c):
            continue
        # first tick in 09:30:00-09:30:30 with ask0 <= prev
        c30 = c[c['sec'] <= T0 + 30 * 60 + 30]
        ap = c30['ap0'].values
        hit = np.where((ap > 0) & (ap <= prev + 1e-9))[0]
        fill = float(ap[hit[0]]) if len(hit) else np.nan
        paths[(sym, day)] = c30[['ap0', 'sec']].values
        recs.append({'sym': sym, 'date': day, 'prev': prev, 'open': op,
                     'gap_pct': (op / prev - 1.0) * 100.0,
                     'fill': fill,
                     'delta_pct': (fill / op - 1.0) * 100.0 if fill == fill else np.nan,
                     'f': (fill - op) / (prev - op) if (fill == fill and prev > op) else np.nan,
                     'c1030': float(row['c1030'])})
    R = pd.DataFrame(recs)
    sub = R[(R['gap_pct'] >= -6.0) & (R['gap_pct'] <= -0.2)].copy()

    def eval_lim(lim_fn):
        fills, deltas, rets = [], [], []
        for r in sub.itertuples(index=False):
            L = lim_fn(r)
            ap = paths[(r.sym, r.date)]
            hit = np.where((ap[:, 0] > 0) & (ap[:, 0] <= L + 1e-9))[0]
            if len(hit):
                px = float(ap[hit[0], 0])
                fills.append(1.0)
                deltas.append((px / r.open - 1.0) * 100.0)
                rets.append((r.c1030 / px - 1.0) * 100.0 - 0.10)
            else:
                fills.append(0.0)
                rets.append(0.0)
        return {'n': int(len(sub)), 'fill_rate_pct': round(float(np.mean(fills) * 100.0), 1),
                'wedge_vs_open_pct': round(float(np.nanmean(deltas)), 3),
                'ret_candidate_pct': round(float(np.mean(rets)), 3)}

    frontier = {
        'prev_limit_current': eval_lim(lambda r: r.prev),
        'cap_open_0.2pct': eval_lim(lambda r: min(r.prev, r.open * 1.002)),
        'cap_open_0.3pct': eval_lim(lambda r: min(r.prev, r.open * 1.003)),
        'cap_open_0.5pct': eval_lim(lambda r: min(r.prev, r.open * 1.005)),
        'prev_minus_0.2pct': eval_lim(lambda r: r.prev * 0.998),
        'f_cap_0.5': eval_lim(lambda r: r.open + 0.5 * (r.prev - r.open)),
        'f_cap_0.7': eval_lim(lambda r: r.open + 0.7 * (r.prev - r.open)),
    }
    fills = sub['fill'].dropna()
    fvals = sub['f'].dropna()
    return {
        'overlap_days': sorted([str(pd.Timestamp(x).date()) for x in sorted(R['date'].unique())]),
        'n_bonddays': int(len(R)), 'n_symbols': int(R['sym'].nunique()),
        'gap_range_note': 'tick与分钟数据重叠仅3个交易日、56只；gap<=-0.2 子样本 n=%d' % len(sub),
        'gap_subset': {
            'n': int(len(sub)), 'fill_rate_pct': round(float(sub['fill'].notna().mean() * 100.0), 1),
            'wedge_vs_open_pct': {'mean': round(float(sub['delta_pct'].mean()), 3),
                                  'median': round(float(sub['delta_pct'].median()), 3)},
            'f': {'mean': round(float(fvals.mean()), 3), 'median': round(float(fvals.median()), 3),
                  'p25': round(float(fvals.quantile(0.25)), 3), 'p75': round(float(fvals.quantile(0.75)), 3)},
        },
        'limit_frontier_3d': frontier,
        'note': 'tick子样本小，只用于刻画执行机制与边界，不用于参数寻优；不据此改生产限价。'
    }, R


def preopen_coverage():
    days = list(R_global.index)
    cov = {k: [] for k in [10, 20, 30, 50]}
    sizes, fills = [], []
    for day in days:
        gg = t_global[t_global['date'] == day]
        c = bc.pool(gg)
        pp = gg[(gg['amt20'] >= bc.AMT20_MIN) & (gg['prev'] >= bc.P_MIN) & (gg['prev'] <= bc.P_MAX) &
                (gg['ret1'] >= -5.0) & (gg['range_prev'] <= bc.RANGE_MAX)]
        sizes.append(len(pp))
        fills.append(int((pp['gap'] <= 0).sum()) if len(pp) else 0)
        if len(pp):
            zm = (pp['mom5'] - pp['mom5'].mean()) / (pp['mom5'].std() if pp['mom5'].std() > 1e-12 else 1.0)
            za = (np.log(pp['amt20']) - np.log(pp['amt20']).mean()) / (np.log(pp['amt20']).std() if np.log(pp['amt20']).std() > 1e-12 else 1.0)
            pp = pp.assign(pre=0.6 * zm + 0.4 * za)
        order = list(pp.sort_values('pre', ascending=False)['sym']) if len(pp) else []
        base = set()
        if len(c):
            i = days.index(day)
            fac = bs.loadings_for(R_global, i, 40, 3)
            rows = [(str(r.sym), float(r.gap)) for r in c.itertuples(index=False)]
            uni = {}
            for r in c.itertuples(index=False):
                s = str(r.sym)
                uni[s] = {'mom5': float(r.mom5), 'amt20': float(r.amt20), 'vol20': float(r.vol20),
                          'fac': fac.loc[s].values.tolist() if (fac is not None and s in fac.index) else []}
            rk = bs.mirror_rank_cands(rows, uni, gamma=0.30, k=3)
            base = set(s for s, _ in rk[:5])
        for N in cov:
            cov[N].append(len(base & set(order[:N])) / 5.0 if base else 0.0)
    return {'prepool_avg_names': round(float(np.mean(sizes)), 1),
            'prepool_avg_gap_le0': round(float(np.mean(fills)), 1),
            'note': 'pre-score = 0.6*z(mom5)+0.4*z(log amt20)，不含当日gap；coverage=top5中被pre-score前N覆盖的比例',
            'coverage': {str(N): round(float(np.mean(v)), 3) for N, v in cov.items()}}


def main():
    global t_global, R_global
    t_global, R_global = at.load_data()
    picks = at.select_top5(t_global, R_global, 5)
    base_daily, base_trades = _daily(picks, lambda c: c['op'])
    res = {'sample': {'start': str(R_global.index.min()), 'end': str(R_global.index.max()),
                      'days': int(len(R_global)), 'trades': int(len(base_trades)),
                      'cost_bp': COST * 1e4,
                      'selection': 'v21.5 RRST gamma=0.30,k=3,top5,w=min(90%/n,45%)',
                      'exit': '10:30 close', 'entry_base': 'first bar open == call auction open'},
           'base_stats': _stats(base_daily)}

    # 1) 固定执行楔子 delta 网格与各成本下的盈亏平衡 delta
    dgrid = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.55, 0.6, 0.7, 0.75, 1.0]
    res['wedge_grid_at_10bp'] = {
        '%.2f' % d: _stats(_daily(picks, lambda c, d=d: c['op'] * (1.0 + d / 100.0))[0])
        for d in dgrid}
    costs = [0.0, 0.0001, 0.0002, 0.0005, 0.0010, 0.0015, 0.0020]
    res['breakeven_wedge_pct_by_cost'] = {}
    for c in costs:
        def fn(d, c=c):
            return float(np.mean(_daily(picks, lambda x, d=d: x['op'] * (1.0 + d / 100.0), cost=c)[0]))
        be = _bisect(fn, 0.0, 5.0)
        res['breakeven_wedge_pct_by_cost']['%.0fbp' % (c * 1e4)] = round(float(be), 3) if be is not None else None

    # 2) 锚回收比例 f 与成本矩阵，及每个成本下的盈亏平衡 f
    fgrid = [0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.75, 0.8, 0.9, 1.0]
    res['anchor_fraction_by_cost'] = {}
    res['breakeven_f_by_cost'] = {}
    for c in costs:
        key = '%.0fbp' % (c * 1e4)
        row = {}
        for f in fgrid:
            v, _ = _daily(picks, lambda x, f=f: x['op'] + f * (x['prev'] - x['op']), cost=c)
            row['%.2f' % f] = round(float(v.mean()), 4)
        res['anchor_fraction_by_cost'][key] = row

        def fn(f, c=c):
            v, _ = _daily(picks, lambda x, f=f: x['op'] + f * (x['prev'] - x['op']), cost=c)
            return float(v.mean())
        be = _bisect(fn, 0.0, 2.0)
        res['breakeven_f_by_cost'][key] = round(float(be), 3) if be is not None else None

    # 3) 成本敏感性（按开盘价成交，f=0）
    cgrid = [0.0, 0.0001, 0.0002, 0.0003, 0.0005, 0.0008, 0.0010, 0.0015, 0.0020, 0.0030]
    res['cost_sensitivity'] = {}
    for c in cgrid:
        v, _ = _daily(picks, lambda x: x['op'], cost=c)
        res['cost_sensitivity']['%.1fbp' % (c * 1e4)] = _stats(v)

    # 4) gap 深度四分位分解
    q = pd.cut(t_global[t_global['sym'].isin([s for _, names in picks for s in names])]['gap'], 4)
    # flatten selected names
    sel = []
    for day, names in picks:
        if names:
            g = t_global[(t_global['date'] == day) & (t_global['sym'].isin(names))]
            if len(g):
                sel.append(g)
    sel = pd.concat(sel, ignore_index=True)
    sel['gap_q'] = pd.qcut(sel['gap'], 4, duplicates='drop')
    rows = []
    for qv, g in sel.groupby('gap_q', observed=True):
        d = {}
        d['quartile'] = str(qv)
        d['n'] = int(len(g))
        d['gap_mean_pct'] = round(float(g['gap'].mean()), 3)
        base = (g['c1030'] / g['op'] - 1.0 - COST) * 100.0
        d['gross_open_1030_pct'] = round(float((g['c1030'] / g['op'] - 1.0).mean() * 100.0), 3)
        d['net_open_pct'] = round(float(base.mean()), 3)
        for f in (0.3, 0.5, 0.74):
            ent = g['op'] + f * (g['prev'] - g['op'])
            d['net_f%.2f_pct' % f] = round(float(((g['c1030'] / ent - 1.0 - COST) * 100.0).mean()), 3)
        d['net_c931_pct'] = round(float(((g['c1030'] / g['m_c931'] - 1.0 - COST) * 100.0).mean()), 3)
        rows.append(d)
    res['gap_quartiles'] = rows

    # 5) 稳健性：月份、去极端日、bootstrap、集中度
    v = base_daily
    monthly = []
    for m, idx in pd.Series(v).groupby(pd.to_datetime([d for d, _ in picks]).strftime('%Y-%m')).groups.items():
        mv = v[np.array(list(idx))] if False else v[list(idx)]
        st = _stats(mv)
        st['month'] = m
        monthly.append(st)
    res['monthly'] = monthly
    order = np.argsort(v)[::-1]
    res['drop_top_days'] = {'drop5_mean_pct': round(float(v[order[5:]].mean()), 4),
                            'drop10_mean_pct': round(float(v[order[10:]].mean()), 4)}
    rng = np.random.RandomState(20261219)
    boots = [float(rng.choice(v, len(v), replace=True).mean()) for _ in range(5000)]
    res['bootstrap'] = {'mean_pct': round(float(v.mean()), 4),
                        'ci95_low': round(float(np.percentile(boots, 2.5)), 4),
                        'ci95_high': round(float(np.percentile(boots, 97.5)), 4)}
    tot = float(v.sum())
    res['concentration'] = {'top5_days_share_pct': round(float(v[order[:5]].sum() / tot * 100.0), 1),
                            'top10_days_share_pct': round(float(v[order[:10]].sum() / tot * 100.0), 1)}

    # 6) 实盘/模拟盘执行审计
    live = at.live_fills()
    res['live_fill_audit_20261217'] = live
    # 合并 12-14 与 12-17 全部成交（用于观察限价锚在两侧的对称性）
    allfills = []
    try:
        with io.open(r'<DATA_ROOT>\logs\cb_auction_audit.jsonl', encoding='utf-8') as fh:
            for ln in fh:
                try:
                    z = json.loads(ln)
                except Exception:
                    continue
                if z.get('kind') == 'fill' and z.get('fill_px') and z.get('open') and z.get('pre_close'):
                    fp, op, pc = float(z['fill_px']), float(z['open']), float(z['pre_close'])
                    allfills.append({'t': z.get('t'), 'symbol': z.get('symbol'), 'open': op, 'pre_close': pc,
                                     'fill_px': fp, 'wedge_vs_open_pct': round((fp / op - 1.0) * 100.0, 3),
                                     'f': round((fp - op) / (pc - op), 3) if pc > op else None})
    except Exception:
        pass
    res['all_live_fills'] = allfills
    if allfills:
        w = [x['wedge_vs_open_pct'] for x in allfills]
        res['all_live_fills_summary'] = {'n': len(allfills), 'wedge_mean_pct': round(float(np.mean(w)), 3),
                                          'wedge_median_pct': round(float(np.median(w)), 3)}
    # 7) tick 执行统计
    tick_res, _ = tick_stats()
    res['tick_execution'] = tick_res
    # 8) 盘前排名覆盖
    res['preopen_rank_coverage'] = preopen_coverage()

    if not os.path.isdir(OUT_DIR):
        os.makedirs(OUT_DIR)
    with io.open(OUT, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(res, ensure_ascii=False, indent=2))
    print(json.dumps({k: res[k] for k in ['base_stats', 'breakeven_wedge_pct_by_cost',
                                          'breakeven_f_by_cost', 'drop_top_days', 'bootstrap']},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()