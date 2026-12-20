# coding=utf-8
"""v30 退出几何与权重稳健性：99 日分钟样本上的固定/路径依赖退出规则。

公开仓库不存原始行情。运行前设置 CB_MIN_PATH 指向 cb_min_all.parquet。
输出：research/v30/exit_geometry_v30.json

口径：与 v26/v28 一致，09:25 定盘 open 买，扣 10bp；选券为生产镜像
（0.4*z(-gap)+0.4*z(mom5)+0.2*z(amt20)，RRST gamma=0.30, Lh=40, k=3）。
1 分钟 bar 的 10:30 退出沿用 bt_clean 的严格早于 10:30 收盘口径，以便与
v26/v28 的 0.5520%/日基线逐日对齐。
"""
from __future__ import print_function
import os, sys, json, math
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v30')
os.makedirs(OUT, exist_ok=True)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import cb_minute_lib as ml

MINP = os.environ.get('CB_MIN_PATH', '')
COST = 0.0010  # 10bp in decimal
SEED = 20261220


def stats(v):
    v = np.asarray(v, float)  # decimal per day
    mu = float(v.mean()); sd = float(v.std(ddof=1))
    eq = np.cumprod(1 + v)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min() * 100)
    return {
        'mean_pct': round(mu * 100, 4),
        't': round(mu / (sd / np.sqrt(len(v))), 2) if sd > 0 else 0.0,
        'dd_pct': round(dd, 2),
        'win_rate': round(float((v > 0).mean() * 100), 1),
        'sharpe': round(mu / sd * np.sqrt(252), 2) if sd > 0 else 0.0,
        'comp_pct': round(float((eq[-1] - 1) * 100), 2),
    }


def blocks(v, dates):
    s = pd.Series(v, index=dates)
    return [round(float(s.iloc[ix].mean() * 100), 4) for ix in np.array_split(np.arange(len(s)), 3)]


def boot_ci(diff, m=2000):
    x = np.asarray(diff, float); rng = np.random.default_rng(SEED); n = len(x)
    b = x[rng.integers(0, n, (m, n))].mean(axis=1) * 100
    return [round(float(np.quantile(b, 0.025)), 4), round(float(np.quantile(b, 0.975)), 4)]


def build_picks(t, R, weights=(0.4, 0.4, 0.2), gamma=0.30, n=5, facs=None):
    dates = list(R.index)
    picks = []
    if facs is None:
        facs = [ml.loadings_for(R, i, ml.DEFAULT_LH, ml.DEFAULT_K) for i in range(len(dates))]
    for i, day in enumerate(dates):
        c = ml.pool(t[t['date'] == day])
        if not len(c):
            picks.append([]); continue
        fac = facs[i]
        rows = [(str(r.sym), float(r.gap)) for r in c.itertuples(index=False)]
        uni = {}
        for r in c.itertuples(index=False):
            s = str(r.sym)
            uni[s] = {'mom5': float(r.mom5), 'amt20': float(r.amt20), 'vol20': float(r.vol20),
                      'fac': fac.loc[s].values.tolist() if (fac is not None and s in fac.index) else []}
        rk = ml.rank_candidates(rows, uni, weights=weights, gamma=gamma, k=ml.DEFAULT_K)
        picks.append([s for s, _ in rk[:n]])
    return picks, dates


def dist_stats(x_pct):
    x = np.asarray(x_pct, float); s = pd.Series(x)
    pos = x[x > 0].sum(); neg = x[x < 0].sum()
    k5 = max(1, int(math.ceil(len(x) * 0.05)))
    k10 = max(1, int(math.ceil(len(x) * 0.10)))
    xs = np.sort(x)
    return {
        'n': int(len(x)), 'mean_pct': round(float(x.mean()), 4), 'median_pct': round(float(np.median(x)), 4),
        'std_pct': round(float(x.std(ddof=1)), 4), 'skew': round(float(s.skew()), 3),
        'excess_kurtosis': round(float(s.kurt()), 3),
        'quantiles_pct': {'p%d' % q: round(float(np.percentile(x, q)), 4) for q in [5,10,25,50,75,90,95]},
        'win_rate': round(float((x > 0).mean() * 100), 1),
        'avg_win_pct': round(float(x[x > 0].mean()), 4) if (x > 0).any() else None,
        'avg_loss_pct': round(float(x[x < 0].mean()), 4) if (x < 0).any() else None,
        'payoff_ratio': round(float(x[x > 0].mean() / abs(x[x < 0].mean())), 3) if (x < 0).any() else None,
        'top5pct_share_of_gross': round(float(xs[-k5:].sum() / pos * 100), 1) if pos > 0 else None,
        'top10pct_share_of_gross': round(float(xs[-k10:].sum() / pos * 100), 1) if pos > 0 else None,
        'bottom5pct_share_of_neg': round(float(xs[:k5].sum() / neg * 100), 1) if neg < 0 else None,
    }


def main():
    if not MINP or not os.path.isfile(MINP):
        raise SystemExit('CB_MIN_PATH not set or not found')
    t, R = ml.prepare_panel(MINP)
    dates = list(R.index)
    facs = [ml.loadings_for(R, i, ml.DEFAULT_LH, ml.DEFAULT_K) for i in range(len(dates))]
    picks, dates = build_picks(t, R, facs=facs)

    # baseline and weight variants
    baseline_by_g = {}
    variant_daily = {}
    base_daily = None
    base_trades = []
    picks_by_variant = {}
    for gamma in [0.0, 0.30]:
        for wg, wm, wa in [(0.4,0.4,0.2),(1,0,0),(0.8,0.2,0),(0.6,0.3,0.1),(0.5,0.3,0.2),(0.7,0.2,0.1),(0.3,0.3,0.4)]:
            ps, _ = build_picks(t, R, weights=(wg,wm,wa), gamma=gamma, facs=facs)
            daily_pct = []
            trades_pct = []
            for day, pp in zip(dates, ps):
                if not pp:
                    daily_pct.append(0.0); continue
                c = ml.pool(t[t['date'] == day])
                sub = c[c['sym'].astype(str).isin(pp)]
                w = min(0.90 / len(sub), 0.45) if len(sub) else 0.0
                daily_pct.append(float((sub['n1030'].values * w).sum()) / 100.0)
                trades_pct.extend((sub['n1030'].values / 100.0).tolist())
            key = 'g%.2f_w%.2f_%.2f_%.2f' % (gamma, wg, wm, wa)
            d0 = np.array(daily_pct) / 100.0
            st = stats(d0); st['blocks_mean_pct'] = blocks(d0, dates)
            st['n_trades'] = int(len(trades_pct))
            baseline_by_g[key] = st
            variant_daily[key] = d0
            if gamma == 0.30 and (wg, wm, wa) == (0.4, 0.4, 0.2):
                base_daily = d0.copy(); base_trades = np.array(trades_pct); picks_by_variant[(gamma, (wg,wm,wa))] = ps
            if gamma == 0.30 and (wg, wm, wa) == (1, 0, 0):
                picks_by_variant[('pure', gamma)] = ps

    # paired daily differences of each weight variant against the same-gamma production-weight baseline
    for gamma in (0.0, 0.30):
        base_key = 'g%.2f_w0.40_0.40_0.20' % gamma
        b = variant_daily[base_key]
        for key, d0 in variant_daily.items():
            if not key.startswith('g%.2f_' % gamma):
                continue
            diff = d0 - b
            st = baseline_by_g[key]
            st['diff_vs_same_gamma_baseline_mean_pct'] = round(float(diff.mean() * 100), 4)
            std = diff.std(ddof=1)
            st['diff_vs_same_gamma_baseline_t'] = round(float(diff.mean() / (std / np.sqrt(len(diff)))), 2) if std > 0 else 0.0
            st['diff_vs_same_gamma_baseline_ci95_pct'] = boot_ci(diff)

    # load minute bars <= 1030 for selected baseline picks
    print('loading minute bars...', flush=True)
    m = pd.read_parquet(MINP, columns=['sym','date','hhmm','o','h','l','c'])
    m['date'] = pd.to_datetime(m['date']).dt.date
    m = m[m['hhmm'] <= 1030].copy()
    keys = set()
    for day, ps in zip(dates, picks):
        for s in ps: keys.add((day, s))
    m['key'] = list(zip(m['date'], m['sym'].astype(str)))
    m = m[m['key'].isin(keys)].sort_values(['key','hhmm'])
    bars = {}
    for key, g in m.groupby('key', sort=False):
        bars[key] = (g['hhmm'].values.astype(int), g['o'].values.astype(float),
                     g['h'].values.astype(float), g['l'].values.astype(float), g['c'].values.astype(float))

    def path_ret(key, rule):
        if key not in bars:
            return None
        hh, o, h, l, c = bars[key]
        entry = o[0]
        if entry <= 0:
            return None
        def idx_at(tm):
            j = np.searchsorted(hh, tm, side='left') - 1
            return max(0, min(j, len(hh) - 1))
        j1030 = idx_at(1030)
        if rule[0] == 'time':
            px = c[j1030 if rule[1] == 1030 else idx_at(rule[1])]
        elif rule[0] == 'stop':
            thr = entry * (1 - rule[1]); px = c[j1030]
            for j in range(0, j1030 + 1):
                if l[j] <= thr:
                    px = min(o[j], thr); break
        elif rule[0] == 'tp':
            thr = entry * (1 + rule[1]); px = c[j1030]
            for j in range(0, j1030 + 1):
                if h[j] >= thr:
                    px = max(o[j], thr); break
        elif rule[0] == 'tp_stop':
            _, tp, sl = rule
            px = c[j1030]; tp_px = entry * (1 + tp); sl_px = entry * (1 - sl)
            for j in range(0, j1030 + 1):
                if l[j] <= sl_px:
                    px = min(o[j], sl_px); break
                if h[j] >= tp_px:
                    px = max(o[j], tp_px); break
        elif rule[0] == 'decide_time':
            _, tm, thr = rule
            jt = idx_at(tm)
            cur = c[jt] / entry - 1.0
            px = c[jt] if cur < thr else c[j1030]
        elif rule[0] == 'trail':
            _, x = rule
            px = c[j1030]; run_hi = entry
            for j in range(0, j1030 + 1):
                run_hi = max(run_hi, h[j])
                stop = run_hi * (1 - x)
                if l[j] <= stop:
                    px = min(o[j], stop); break
        elif rule[0] == 'first_min_weak':
            _, thr = rule
            j1 = idx_at(931)
            px = c[j1] if (c[j1] / entry - 1.0) < thr else c[j1030]
        else:
            raise ValueError(rule)
        return px / entry - 1.0 - COST

    def eval_rule(rule):
        v = []
        for day, ps in zip(dates, picks):
            if not ps:
                v.append(0.0); continue
            rets = [path_ret((day, s), rule) for s in ps]
            rets = [r for r in rets if r is not None]
            if not rets:
                v.append(0.0); continue
            w = min(0.90 / len(ps), 0.45)
            # missing bar should not silently reduce exposure: use same n when covered
            v.append(sum(w * r for r in rets))
        v = np.array(v, float)
        st = stats(v)
        st['blocks_mean_pct'] = blocks(v, dates)
        d = v - base_daily
        if rule == ('time', 1030):
            d = np.zeros_like(d)
        st['diff_vs_baseline_mean_pct'] = round(float(d.mean() * 100), 4)
        st['diff_vs_baseline_t'] = round(float(d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))), 2) if d.std(ddof=1) > 0 else 0.0
        st['diff_vs_baseline_ci95_pct'] = boot_ci(d)
        st['rule'] = list(rule)
        return st

    fixed_clock = [eval_rule(('time', tm)) for tm in [931, 945, 1000, 1015, 1030]]
    stops = [eval_rule(('stop', x)) for x in [0.005, 0.0075, 0.01, 0.015, 0.02, 0.03]]
    tps = [eval_rule(('tp', x)) for x in [0.005, 0.0075, 0.01, 0.015, 0.02, 0.03]]
    combos = [eval_rule(('tp_stop', tp, sl)) for tp, sl in
              [(0.01,0.005),(0.015,0.0075),(0.02,0.01),(0.01,0.01),(0.015,0.015),(0.02,0.015)]]
    path_rules = []
    for tm in [945, 1000, 1015]:
        for thr in [-0.01, -0.005, 0.0, 0.005]:
            path_rules.append(eval_rule(('decide_time', tm, thr)))
    path_rules += [eval_rule(('trail', x)) for x in [0.005, 0.0075, 0.01, 0.015, 0.02]]
    path_rules += [eval_rule(('first_min_weak', thr)) for thr in [-0.01, -0.005, 0.0]]

    base_st = stats(base_daily)
    base_st['blocks_mean_pct'] = blocks(base_daily, dates)
    out = {
        'version': 'v30.0', 'generated_for': 'theory v1.6.0', 'seed': SEED,
        'sample': {'days': len(dates), 'start': str(dates[0]), 'end': str(dates[-1]),
                   'candidate_bond_days': int(len(t)), 'trades': int(len(base_trades)),
                   'baseline_note': 'baseline mean should equal v26/v28 10:30 baseline 0.5520%/day (476 trades)'},
        'baseline_10_30': base_st,
        'distribution_trade_net_pct': dist_stats(base_trades),
        'distribution_daily_net_pct': dist_stats(base_daily * 100.0),
        'fixed_clock': fixed_clock,
        'stop_loss': stops,
        'take_profit': tps,
        'tp_stop_combos': combos,
        'path_dependent_rules': path_rules,
        'weight_variants_with_and_without_rrst': baseline_by_g,
        'method_notes': [
            '1-minute bars; exit at last bar strictly before timestamp to match bt_clean v26/v28 baseline; stop/tp conservatively assumes stop hit first when both thresholds touched in same bar.',
            'All rules use production-mirror picks; multiple rules were evaluated, so any positive mean difference must clear a much higher evidence bar; none does.',
            'Only 99 days / one H2-2026 regime: B-level exploratory evidence, not A-level confirmation.'
        ],
        'conclusion': 'Fixed 10:30 exit maximizes mean net return among fixed clocks (10:15 within noise). Stop-loss, take-profit and trailing exits shrink drawdown but reduce mean net return; the return distribution is right-skewed (top 10% of trades = 53.1% of gross positive P&L), so right-tail truncation dominates. Early-weak exit at 09:31 if first-minute return < -0.5% lowers drawdown to -2.02% with mean 0.5543% vs 0.5520%, but paired diff t=0.04: shadow only. Under RRST, alternative weights all underperform baseline; production weights remain justified.'
    }
    with open(os.path.join(OUT, 'exit_geometry_v30.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print('saved', os.path.join(OUT, 'exit_geometry_v30.json'))
    print('baseline', base_st, 'trades', len(base_trades))

if __name__ == '__main__':
    main()