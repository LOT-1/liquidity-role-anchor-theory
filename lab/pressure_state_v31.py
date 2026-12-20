# coding=utf-8
"""v31：经济层 H26/H27 的首次代理检验——开盘卖压、后续修复与市场状态。

仅使用公开复现实验允许的派生数据；运行前设置 CB_MIN_PATH 指向 cb_min_all.parquet。
输出 research/v31/pressure_state_v31.json。原始行情不随仓库公开。
这是 B 级同源样本探索性检验，不是因果识别，也不授权修改生产参数。
"""
from __future__ import print_function
import os, sys, json, math
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, 'research', 'v31')
os.makedirs(OUT, exist_ok=True)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import cb_minute_lib as ml

MINP = os.environ.get('CB_MIN_PATH', '')
SEED = 20261220


def zrow(s):
    x = np.asarray(s, float)
    m = np.nanmean(x); sd = np.nanstd(x, ddof=0)
    if not np.isfinite(sd) or sd <= 1e-12:
        return np.zeros_like(x)
    return (x - m) / sd


def z_by_day(df, cols):
    out = df.copy()
    for col in cols:
        out[col + '_z'] = out.groupby('date')[col].transform(lambda s: (s - s.mean()) / (s.std(ddof=0) if s.std(ddof=0) > 1e-12 else 1.0))
    return out


def ols_cluster(y, X, cluster, names):
    X = np.asarray(X, float); y = np.asarray(y, float)
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1) & pd.Series(cluster).notna().values
    X, y, cluster = X[ok], y[ok], cluster[ok]
    n, p = X.shape
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    XtX_inv = np.linalg.pinv(X.T @ X)
    meat = np.zeros((p, p))
    groups = np.unique(cluster)
    for g in groups:
        idx = cluster == g
        s = X[idx].T @ resid[idx]
        meat += np.outer(s, s)
    G = len(groups)
    scale = (G / (G - 1.0)) * ((n - 1.0) / (n - p)) if G > 1 and n > p else 1.0
    V = XtX_inv @ meat @ XtX_inv * scale
    se = np.sqrt(np.maximum(np.diag(V), 0.0))
    t = np.divide(beta, se, out=np.zeros_like(beta), where=se > 0)
    return {
        'n': int(n), 'days': int(G), 'names': list(names),
        'beta': [round(float(x), 6) for x in beta],
        'se': [round(float(x), 6) for x in se],
        't': [round(float(x), 2) for x in t],
    }


def cluster_ci(diff, m=2000):
    x = np.asarray(diff, float); x = x[np.isfinite(x)]
    if len(x) < 5:
        return [None, None]
    rng = np.random.default_rng(SEED)
    b = x[rng.integers(0, len(x), (m, len(x)))].mean(axis=1)
    return [round(float(np.quantile(b, 0.025)), 4), round(float(np.quantile(b, 0.975)), 4)]


def daily_stats(v_pct):
    v = np.asarray(v_pct, float) / 100.0
    v = v[np.isfinite(v)]
    if len(v) < 2:
        return {}
    mu = float(v.mean()); sd = float(v.std(ddof=1))
    eq = np.cumprod(1 + v)
    dd = float((eq / np.maximum.accumulate(eq) - 1).min() * 100)
    return {
        'n_days': int(len(v)), 'mean_pct': round(mu * 100, 4),
        't': round(mu / (sd / math.sqrt(len(v))), 2) if sd > 0 else 0.0,
        'sharpe': round(mu / sd * math.sqrt(252), 2) if sd > 0 else 0.0,
        'dd_pct': round(dd, 2), 'win_rate': round(float((v > 0).mean() * 100), 1),
    }


def series_stats(vals):
    x = np.asarray(vals, float); x = x[np.isfinite(x)]
    if len(x) < 2:
        return {}
    mu = float(x.mean()); sd = float(x.std(ddof=1))
    return {'n_days': int(len(x)), 'mean': round(mu, 4),
            't': round(mu / (sd / math.sqrt(len(x))), 2) if sd > 0 else 0.0,
            'positive_frac': round(float((x > 0).mean()), 3)}


def daily_rank_ic(df, x, y):
    vals = []
    for _, g in df.groupby('date'):
        if len(g) >= 10 and g[x].nunique() > 2 and g[y].nunique() > 2:
            vals.append(g[x].corr(g[y], method='spearman'))
    return series_stats(vals)


def daily_quantile_spread(df, x, y, q=5):
    spreads = []
    for _, g in df.groupby('date'):
        if len(g) < 2 * q:
            continue
        try:
            buckets = pd.qcut(g[x], q, labels=False, duplicates='drop')
        except Exception:
            continue
        m = g.groupby(buckets)[y].mean()
        if len(m) >= 2:
            spreads.append(float(m.iloc[-1] - m.iloc[0]))
    return series_stats(spreads)


def build_picks(t, R, n=5):
    dates = list(R.index)
    facs = [ml.loadings_for(R, i, ml.DEFAULT_LH, ml.DEFAULT_K) for i in range(len(dates))]
    picks = []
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
        rk = ml.rank_candidates(rows, uni, weights=(0.4, 0.4, 0.2), gamma=0.30, k=ml.DEFAULT_K)
        picks.append([s for s, _ in rk[:n]])
    return picks, dates


def main():
    if not MINP or not os.path.isfile(MINP):
        raise SystemExit('CB_MIN_PATH not set or not found')
    print('building panel...', flush=True)
    t, R = ml.prepare_panel(MINP)
    dates = sorted(t['date'].unique())
    print('panel rows', len(t), 'days', len(dates), flush=True)
    # 载入 09:31-10:30 分钟，构造首分钟、首5分钟与后续修复
    m = pd.read_parquet(MINP, columns=['sym','date','hhmm','o','h','l','c','amt'])
    m = m[(m['hhmm'] >= 931) & (m['hhmm'] <= 1030) & (m['o'] > 0) & (m['c'] > 0)].copy()
    m['date'] = pd.to_datetime(m['date']).dt.date
    m['sym'] = m['sym'].astype(str)
    m = m.sort_values(['sym','date','hhmm']).reset_index(drop=True)
    print('minute rows <=1030', len(m), flush=True)

    # 首分钟与首5分钟（<=935）及 10:30 收盘
    def agg_window(df, end_hhmm, prefix):
        sub = df[df['hhmm'] <= end_hhmm]
        g = sub.groupby(['sym','date']).agg(**{
            prefix + '_hh': ('hhmm','first'), prefix + '_n': ('hhmm','size'),
            prefix + '_o': ('o','first'), prefix + '_h': ('h','first'), prefix + '_l': ('l','first'),
            prefix + '_c': ('c','last'), prefix + '_amt': ('amt','sum'),
        }).reset_index()
        return g

    g1 = m[m['hhmm'] == 931].groupby(['sym','date']).agg(hh=('hhmm','first'), o1=('o','first'), h1=('h','first'),
                                                          l1=('l','first'), c1=('c','first'), amt1=('amt','first')).reset_index()
    g5 = agg_window(m, 935, 'p5')
    # 与 v30 的严格早于 10:30 收盘口径对齐：最后价格取 10:29 收盘
    g1030 = m[m['hhmm'] < 1030].groupby(['sym','date']).agg(c1030=('c','last'), amt1030=('amt','sum'), nbars=('hhmm','size')).reset_index()
    # 要求首分钟数据存在且至少有 40 根分钟 bar
    g1030 = g1030[g1030['nbars'] >= 40]
    a = g1.merge(g5, on=['sym','date'], how='inner').merge(g1030, on=['sym','date'], how='inner')
    a['first_ret'] = (a['c1'] / a['o1'] - 1.0) * 100.0
    a['ret5'] = (a['p5_c'] / a['o1'] - 1.0) * 100.0
    a['cont1'] = (a['c1030'] / a['c1'] - 1.0) * 100.0
    a['cont5'] = (a['c1030'] / a['p5_c'] - 1.0) * 100.0
    a['open_1030'] = (a['c1030'] / a['o1'] - 1.0) * 100.0
    a['first_range'] = np.where(a['l1'] > 0, (a['h1'] / a['l1'] - 1.0) * 100.0, np.nan)
    a['low_pos'] = np.where(a['h1'] > a['l1'], (a['c1'] - a['l1']) / (a['h1'] - a['l1']), 0.5)
    print('minute day-syms', len(a), flush=True)

    # 市场状态（全市场分钟面板；严格使用当日可观测和前一日及之前的波动）
    mkt = a.groupby('date').agg(mkt_first_ret=('first_ret','mean'),
                                mkt_neg_frac=('first_ret', lambda s: float((s < 0).mean())),
                                mkt_disp=('first_ret','std'), mkt_ret5=('ret5','mean'),
                                n_syms=('sym','nunique')).reset_index()
    daily_mkt = t.groupby('date').agg(mkt_day_ret=('own_ret','mean')).reset_index().sort_values('date')
    daily_mkt['mkt_vol20'] = daily_mkt['mkt_day_ret'].rolling(20, min_periods=10).std().shift(1)
    mkt = mkt.merge(daily_mkt[['date','mkt_vol20']], on='date', how='left')
    mkt['vol20_fill'] = mkt['mkt_vol20'].fillna(mkt['mkt_vol20'].median())
    mkt['stress_first'] = 0.5 * zrow(mkt['mkt_neg_frac']) + 0.5 * zrow(mkt['mkt_disp'])
    mkt['stress_full'] = (zrow(mkt['mkt_neg_frac']) + zrow(mkt['mkt_disp']) + zrow(mkt['vol20_fill'])) / 3.0
    print(mkt[['mkt_first_ret','mkt_neg_frac','mkt_disp','mkt_vol20']].describe().to_string(), flush=True)

    # 候选池：与生产/论文同一口径
    c = ml.pool(t).copy()
    c['sym'] = c['sym'].astype(str)
    print('pool', len(c), 'days', c['date'].nunique(), flush=True)
    c = c.merge(a, on=['sym','date'], how='inner').merge(mkt, on='date', how='left')
    # 方便回归：10bp 净收益（百分比单位）
    c['ret_1030_net'] = c['open_1030'] - 0.10
    c['cont1_net'] = c['cont1'] - 0.10
    c['cont5_net'] = c['cont5'] - 0.10
    c['amt_ratio'] = c['amt1'] / (c['amt20'] / 240.0)
    c['amt_share'] = c['amt1'] / c['amt1030']
    for col in ['amt_ratio','amt_share','first_range']:
        lo, hi = c[col].quantile([0.01, 0.99])
        c[col] = c[col].clip(lo, hi)
    c['log_amt_ratio'] = np.log(c['amt_ratio'].clip(lower=0.05))
    c['log_amt_share'] = np.log(c['amt_share'].clip(lower=0.001))
    c['first_ret_neg'] = -c['first_ret']  # 越大表示首分钟卖压越强
    c['gap_deep'] = -c['gap']              # 越大表示低开越深
    zcols = ['first_ret','first_ret_neg','gap_deep','log_amt_ratio','log_amt_share','ret5']
    c = z_by_day(c, zcols)
    c['ret5_neg_z'] = -c['ret5_z']
    c['ret5_neg'] = -c['ret5']
    c['inter1'] = c['first_ret_neg_z'] * c['log_amt_ratio_z']
    c['inter5'] = c['ret5_neg_z'] * c['log_amt_ratio_z']

    # 基础相关：候选层（横截面）
    corr = {}
    for x in ['first_ret','first_ret_neg','gap_deep','log_amt_ratio','log_amt_share','ret5']:
        corr[x] = {
            'cont1_corr': round(float(c[[x,'cont1']].corr().iloc[0,1]), 4),
            'cont5_corr': round(float(c[[x,'cont5']].corr().iloc[0,1]), 4),
            'ret1030_corr': round(float(c[[x,'open_1030']].corr().iloc[0,1]), 4),
        }
        if x == 'gap_deep':
            corr[x]['first_ret_corr'] = round(float(c[[x,'first_ret']].corr().iloc[0,1]), 4)
            corr[x]['first5_corr'] = round(float(c[[x,'ret5']].corr().iloc[0,1]), 4)

    # 横截面回归（日聚类稳健标准误）
    regs = {}
    # M1: 首分钟卖压与后续修复（控制深度、量能）
    X1 = np.column_stack([np.ones(len(c)), c['first_ret_neg_z'], c['gap_deep_z'], c['log_amt_ratio_z']])
    regs['M1_cont1'] = ols_cluster(c['cont1'], X1, c['date'].values.astype(str),
                                   ['const','first_ret_neg_z','gap_deep_z','log_amt_ratio_z'])
    # 延迟买入的稳健性回归另见 exit_geometry_v30 的配对检验
    # 首分钟卖压 × 量能
    X3 = np.column_stack([np.ones(len(c)), c['first_ret_neg_z'], c['log_amt_ratio_z'],
                          c['inter1'], c['gap_deep_z']])
    regs['M2_cont1_interact_amt'] = ols_cluster(c['cont1'], X3, c['date'].values.astype(str),
                                                ['const','first_ret_neg_z','log_amt_ratio_z','neg_z_x_amt_z','gap_deep_z'])
    # 5 分钟版本：先用 09:31-09:35 的收益衡量卖压，再看 09:35-10:29 的修复
    X4 = np.column_stack([np.ones(len(c)), c['ret5_neg_z'], c['log_amt_ratio_z'],
                          c['inter5'], c['gap_deep_z']])
    regs['M3_cont5_interact_amt'] = ols_cluster(c['cont5'], X4, c['date'].values.astype(str),
                                                ['const','ret5_neg_z','log_amt_ratio_z','ret5neg_x_amt_z','gap_deep_z'])
    # 日固定效应版本（仅保留日内变异；剔除市场状态的共同冲击）
    dm = c[['cont5','ret5_neg_z','log_amt_ratio_z','inter5','gap_deep_z']].copy()
    dm['_day'] = c['date'].values
    for col in ['cont5','ret5_neg_z','log_amt_ratio_z','inter5','gap_deep_z']:
        dm[col] = dm[col] - dm.groupby('_day')[col].transform('mean')
    X4d = dm[['ret5_neg_z','log_amt_ratio_z','inter5','gap_deep_z']].values
    regs['M3b_cont5_dayfe'] = ols_cluster(dm['cont5'], X4d, c['date'].values.astype(str),
                                          ['ret5_neg_z','log_amt_ratio_z','ret5neg_x_amt_z','gap_deep_z'])
    # 市场状态交互（H27）
    for st in ['stress_first','stress_full']:
        s = c[st].fillna(c[st].median())
        X5 = np.column_stack([np.ones(len(c)), c['first_ret_neg_z'], s, c['first_ret_neg_z'] * s,
                              c['gap_deep_z'], c['log_amt_ratio_z']])
        regs['M4_cont1_' + st] = ols_cluster(c['cont1'], X5, c['date'].values.astype(str),
                                             ['const','first_ret_neg_z', st, 'neg_z_x_' + st, 'gap_deep_z', 'log_amt_ratio_z'])
        X6 = np.column_stack([np.ones(len(c)), c['gap_deep_z'], s, c['gap_deep_z'] * s,
                              c['first_ret_neg_z'], c['log_amt_ratio_z']])
        regs['M5_cont1_gap_' + st] = ols_cluster(c['cont1'], X6, c['date'].values.astype(str),
                                                 ['const','gap_deep_z', st, 'gap_z_x_' + st, 'first_ret_neg_z', 'log_amt_ratio_z'])

    # 分组均值：按首分钟收益/卖压五分位（候选层）
    c['neg_q5'] = pd.qcut(c['first_ret_neg'], 5, labels=False, duplicates='drop')
    dec = c.groupby('neg_q5').agg(n=('cont1','size'), first_ret=('first_ret','mean'),
                                  cont1=('cont1','mean'), cont5=('cont5','mean'),
                                  open1030=('open_1030','mean'), amt_ratio=('amt_ratio','mean')).reset_index().to_dict('records')
    c['gap_q5'] = pd.qcut(c['gap_deep'], 5, labels=False, duplicates='drop')
    gdec = c.groupby('gap_q5').agg(n=('cont1','size'), gap=('gap','mean'), first_ret=('first_ret','mean'),
                                   ret5=('ret5','mean'), cont1=('cont1','mean'), cont5=('cont5','mean'),
                                   open1030=('open_1030','mean')).reset_index().to_dict('records')

    # 生产 top5 篮子：按首分钟/前5分钟卖压分组的净收益（仅描述，不能直接作为入场条件）
    picks, pdate = build_picks(t, R)
    pick_keys = set()
    for day, pp in zip(pdate, picks):
        for s in pp:
            pick_keys.add((str(day), str(s)))
    c['key'] = list(zip(c['date'].astype(str), c['sym'].astype(str)))
    p = c[c['key'].isin(pick_keys)].copy()
    p['first_ret_neg_q'] = np.where(p['first_ret'] < -0.2, 'neg_gt_0.2', np.where(p['first_ret'] < 0, 'neg_0_0.2', 'pos'))
    pgroups = p.groupby('first_ret_neg_q').agg(n=('cont1','size'), cont1=('cont1','mean'),
                                               cont5=('cont5','mean'), open1030=('open_1030','mean'),
                                               ret1030_net=('ret_1030_net','mean')).reset_index().to_dict('records')
    # 已持有到 10:30 的日内路径：首分钟弱势是否随后继续弱
    p['cont_after_weak'] = p['cont1']
    # 候选层分层：按卖压强度 × 市场状态
    c['neg_sign'] = np.where(c['first_ret_neg'] > 0, 'sell_pressure', 'buy_pressure')
    c['stress_bin'] = np.where(c['stress_first'] > c['stress_first'].median(), 'high', 'low')
    state_tab = c.groupby(['stress_bin','neg_sign']).agg(n=('cont1','size'), cont1=('cont1','mean'),
                                                          cont5=('cont5','mean'), ret1030=('open_1030','mean')).reset_index().to_dict('records')

    # 简单可执行性探针：09:35 收盘买入，10:30 卖出；仍按生产复合分选前5（不使用未来）
    # 需要 09:35 之前的信息：用 gap/mom5/amt20 原生产分不变；这里只测“等 5 分钟再买”的时间成本
    base_daily = []
    delay_daily = []
    for day, pp in zip(pdate, picks):
        sub = c[(c['date'] == day) & (c['sym'].isin(pp))]
        if len(sub) == 0:
            base_daily.append(0.0); delay_daily.append(0.0); continue
        w = min(0.90 / len(sub), 0.45)
        base_daily.append(float((sub['ret_1030_net'].values * w).sum()))
        delay_daily.append(float((sub['cont5_net'].values * w).sum()))
    delay_stats = daily_stats(np.array(delay_daily))
    base_stats = daily_stats(np.array(base_daily))
    diff = np.array(delay_daily) - np.array(base_daily)
    delay_stats['diff_vs_base_mean_pct'] = round(float(diff.mean()), 4)
    delay_stats['diff_t'] = round(float(diff.mean() / (diff.std(ddof=1) / math.sqrt(len(diff)))), 2) if diff.std() > 0 else 0.0
    delay_stats['diff_ci95_pct'] = cluster_ci(diff)

    ic = {
        'first_ret_vs_cont1': daily_rank_ic(c, 'first_ret', 'cont1'),
        'first_ret_vs_cont5': daily_rank_ic(c, 'first_ret', 'cont5'),
        'ret5_vs_cont5': daily_rank_ic(c, 'ret5', 'cont5'),
        'gap_deep_vs_cont5': daily_rank_ic(c, 'gap_deep', 'cont5'),
        'amt_share_vs_cont5': daily_rank_ic(c, 'log_amt_share', 'cont5'),
    }
    qs = {
        'first_ret_neg_q5_cont1': daily_quantile_spread(c, 'first_ret_neg', 'cont1'),
        'first_ret_neg_q5_cont5': daily_quantile_spread(c, 'first_ret_neg', 'cont5'),
        'ret5_neg_q5_cont5': daily_quantile_spread(c, 'ret5_neg', 'cont5'),
        'gap_deep_q5_cont5': daily_quantile_spread(c, 'gap_deep', 'cont5'),
    }

    # 日度层面：市场压力与候选池/生产 top5 的收益状态
    daily_p = c.groupby('date').agg(
        gap_deep=('gap_deep','mean'), first_ret=('first_ret','mean'), ret5=('ret5','mean'),
        cont1=('cont1','mean'), cont5=('cont5','mean'), open1030=('open_1030','mean'),
        stress_first=('stress_first','first'), stress_full=('stress_full','first'),
        n=('cont1','size')).reset_index()
    daily_p['stress_first_bin'] = np.where(daily_p['stress_first'] > daily_p['stress_first'].median(), 'high', 'low')
    daily_p['stress_full_bin'] = np.where(daily_p['stress_full'] > daily_p['stress_full'].median(), 'high', 'low')
    base_map = {pd.Timestamp(d).date(): v for d, v in zip(pdate, base_daily)}
    delay_map = {pd.Timestamp(d).date(): v for d, v in zip(pdate, delay_daily)}
    daily_p['top5_ret'] = daily_p['date'].map(base_map).fillna(0.0)
    daily_p['top5_delay5'] = daily_p['date'].map(delay_map).fillna(0.0)
    # 日度相关性：是总体压力状态，还是日内横截面选择
    daily_corr = {}
    for col in ['first_ret','ret5','gap_deep']:
        for y in ['cont1','cont5','open1030']:
            daily_corr['%s_vs_%s' % (col, y)] = round(float(daily_p[[col,y]].corr().iloc[0,1]), 4)
    for st in ['stress_first','stress_full']:
        daily_corr['%s_vs_cont5' % st] = round(float(daily_p[[st,'cont5']].corr().iloc[0,1]), 4)
        daily_corr['%s_vs_top5' % st] = round(float(daily_p[[st,'top5_ret']].corr().iloc[0,1]), 4)
    daily_state = {}
    for st in ['stress_first','stress_full']:
        for y in ['cont1','cont5','open1030','top5_ret','top5_delay5']:
            rows = []
            for b in ['high','low']:
                x = daily_p.loc[daily_p[st+'_bin'] == b, y].values
                rows.append({'bin': b, 'n_days': int(len(x)), 'mean_pct': round(float(x.mean()), 4),
                             't': round(float(x.mean() / (x.std(ddof=1) / math.sqrt(len(x)))), 2) if len(x)>1 and x.std()>0 else 0.0})
            hi = daily_p.loc[daily_p[st+'_bin']=='high', y].values
            lo = daily_p.loc[daily_p[st+'_bin']=='low', y].values
            diff = hi.mean() - lo.mean()
            se = math.sqrt(hi.var(ddof=1)/len(hi) + lo.var(ddof=1)/len(lo))
            daily_state['%s_%s' % (st, y)] = {'high': rows[0], 'low': rows[1],
                                              'diff_high_minus_low_pct': round(float(diff), 4),
                                              'diff_t': round(float(diff / se), 2) if se > 0 else 0.0}
    # 日度 OLS：cont5 与 top5 对压力状态
    def ols_simple(y, x, name):
        x = np.asarray(x, float); y = np.asarray(y, float)
        ok = np.isfinite(x) & np.isfinite(y); x, y = x[ok], y[ok]
        X = np.column_stack([np.ones(len(x)), x])
        b, *_ = np.linalg.lstsq(X, y, rcond=None)
        e = y - X @ b
        s2 = (e @ e) / (len(x) - 2)
        cov = s2 * np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(cov))
        return {'n': int(len(x)), 'names': ['const', name], 'beta': [round(float(v), 6) for v in b],
                't': [round(float(v), 2) for v in b / se]}
    daily_regs = {
        'cont5_on_stress_first': ols_simple(daily_p['cont5'], daily_p['stress_first'], 'stress_first'),
        'top5_on_stress_first': ols_simple(daily_p['top5_ret'], daily_p['stress_first'], 'stress_first'),
        'top5_on_stress_full': ols_simple(daily_p['top5_ret'], daily_p['stress_full'], 'stress_full'),
        'cont5_on_stress_full': ols_simple(daily_p['cont5'], daily_p['stress_full'], 'stress_full'),
    }

    out = {
        'version': 'v31.0', 'as_of': '2026-12-20', 'seed': SEED,
        'sample': {'panel_rows': int(len(t)), 'panel_days': int(len(dates)), 'minute_rows_1030': int(len(m)),
                   'pool_rows': int(len(c)), 'pool_days': int(c['date'].nunique()),
                   'picks_rows': int(len(p)), 'market_days': int(len(mkt))},
        'market_state_summary': {k: round(float(v), 5) for k, v in mkt[['mkt_first_ret','mkt_neg_frac','mkt_disp','mkt_vol20','stress_first','stress_full']].mean().items()},
        'corr': corr, 'rank_ic': ic, 'quantile_spreads': qs,
        'regressions': regs, 'neg_quintiles': dec, 'gap_quintiles': gdec,
        'daily_corr': daily_corr, 'daily_state': daily_state, 'daily_regs': daily_regs,
        'pick_groups': pgroups, 'state_table': state_tab,
        'delay5_stats': delay_stats, 'base_stats': base_stats,
    }
    with open(os.path.join(OUT, 'pressure_state_v31.json'), 'w', encoding='utf-8') as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in ['sample','corr','delay5_stats','base_stats']}, ensure_ascii=False, indent=2))
    print('REGS')
    for k, v in regs.items():
        print(k, list(zip(v['names'], v['beta'], v['t'])))
    print('IC', json.dumps(ic, ensure_ascii=False, indent=2))
    print('QS', json.dumps(qs, ensure_ascii=False, indent=2))
    print('NEGQ', dec)
    print('GAPQ', gdec)
    print('DAILYCORR', daily_corr)
    print('DAILYSTATE', daily_state)
    print('DAILYREGS', daily_regs)
    print('PICK', pgroups)
    print('STATE', state_tab)
    print('WROTE', os.path.join(OUT, 'pressure_state_v31.json'))


if __name__ == '__main__':
    main()