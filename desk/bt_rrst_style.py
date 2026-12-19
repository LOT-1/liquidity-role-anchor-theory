# coding=utf-8
"""bt_rrst_style —— v21.5 的 RRST 启发打分风险中性化：无未来回测（2026-12-19）

论文：RRST: Recurrent Relational Stock Transformer for Cross-Sectional Stock Ranking
      (arXiv 2612.17441)。我们只借它的「打分层」做法，不搬神经网络：
  A. 打分暴露残差化：把原始复合分 f 对当日截面风险暴露 X 做岭回归取残差，
     再 e = (1-γ)·z(f) + γ·z(resid)。  ← 采纳（γ=0.30, Lh=40, k=3）
  B. 双头分档选券：s1=波动率缩放的收益头、s2=胜率头，前 3 按 s1、后 2 按 s2。
     ← 本池 87 个可评分日实测显著跑输基线，否决。
  C. 双口径评估：每天的候选池 RankIC / ICIR + 10 日块循环自助 2000 次配对差。

口径与 bt_clean.py 完全一致：09:25 定盘 open 买，10:30 卖（主列 n1030），
10bp 成本；池子过滤同生产（amt20≥2e7、90≤昨收≤250、ret1≥-5%、range_prev≤20%、
gap∈[-6%,-0.2%]）；n=5、w=min(90%/n,45%)。全部特征只到昨日（ret1/mom5/amt20
已在 bt_clean 里 shift(1)；vol20 用截至昨日的 20 日收益；fac 只用 i 之前的 Lh 日收益）。

用法：python desk/bt_rrst_style.py
"""
from __future__ import print_function

import math
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import bt_clean as b  # noqa: E402

B_BOOT = 2000
BLOCK = 10
SEED = 20261219


# ======================================================================
# 0. 数据：在 bt_clean 的基础上补 vol20 / 过去收益矩阵 / 因子载荷
# ======================================================================
def prepare():
    t = b.build_clean().sort_values(['sym', 'date']).reset_index(drop=True)
    t['own_ret'] = t['close'] / t['prev'] - 1.0
    # vol20：ret1（已是截至昨日的 20 日滚动样本标准差，单位 %）→ 转小数
    v = t.groupby('sym')['ret1'].transform(lambda s: s.rolling(20, min_periods=10).std())
    t['vol20'] = (v.fillna(t['ret1'].abs().clip(lower=0.2)) / 100.0).astype(float)
    R = t.pivot_table(index='date', columns='sym', values='own_ret')
    return t, R


def _pca_loadings_np(W, k=3):
    """W: Lh×N 收益矩阵（含 NaN）。与生产 main._pca_loadings 同一套步骤。"""
    if len(W) < 10 or W.shape[1] < 20:
        return None
    W = W.loc[:, W.notna().mean() >= 0.8]
    if W.shape[1] < 20:
        return None
    mu = W.mean(axis=0)
    sd = W.std(axis=0, ddof=1).replace(0, np.nan)
    Wm = W.sub(mu, axis=1).div(sd, axis=1).fillna(0.0).values
    G = Wm @ Wm.T / float(Wm.shape[1])
    _w, v = np.linalg.eigh(G)
    psi = v[:, -k:][:, ::-1]
    B = Wm.T @ psi
    return pd.DataFrame(B, index=W.columns, columns=['B%d' % j for j in range(k)])


def loadings_for(R, i, Lh=40, k=3):
    """第 i 个交易日之前（不含当日）最近 Lh 个交易日的因子载荷；日期不足返回 None。"""
    W = R.iloc[max(0, i - Lh):i]
    return _pca_loadings_np(W, k)


def ret_of_before(R, i, Lh=40):
    """第 i 日之前（含窗口冗余 20 日）的 {sym: {date_str: ret}}，只给生产 _pca_loadings 用。"""
    W = R.iloc[max(0, i - Lh - 20):i]
    out = {}
    for sym in W.columns:
        m = {}
        for d, val in W[sym].items():
            if val == val:          # 非 NaN
                m[str(d)] = float(val)
        if m:
            out[sym] = m
    return out


# ======================================================================
# 1. 生产打分的纯 Python 镜像（无 gm 环境时兜底；有生产模块时会在 main() 做逐日对账）
# ======================================================================
def _zrow(a):
    n = len(a)
    if n < 2:
        return [0.0] * n
    m = sum(a) / float(n)
    var = sum((x - m) ** 2 for x in a) / float(n - 1)
    if var <= 1e-24:
        return [0.0] * n
    sd = var ** 0.5
    return [(x - m) / sd for x in a]


def _avg_ranks(vals):
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    out = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        r = (i + j) / 2.0 + 1.0
        for q in range(i, j + 1):
            out[order[q]] = r
        i = j + 1
    return out


def _ridge(Xc, y, lam):
    n = len(Xc)
    p = len(Xc[0]) if n else 0
    A = [[0.0] * p for _ in range(p)]
    bb = [0.0] * p
    for r in range(n):
        xr, yr = Xc[r], y[r]
        for a in range(p):
            xa = xr[a]
            bb[a] += xa * yr
            for c in range(a, p):
                A[a][c] += xa * xr[c]
    M = []
    for a in range(p):
        for c in range(a):
            A[a][c] = A[c][a]
        A[a][a] += lam
        M.append(A[a][:] + [bb[a]])
    for col in range(p):
        piv = max(range(col, p), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-15:
            return None
        M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for r in range(col + 1, p):
            fac = M[r][col] / pv
            if fac:
                for c in range(col, p + 1):
                    M[r][c] -= fac * M[col][c]
    beta = [0.0] * p
    for r in range(p - 1, -1, -1):
        beta[r] = (M[r][p] - sum(M[r][c] * beta[c] for c in range(r + 1, p))) / M[r][r]
    return beta


def mirror_neutral(f, rows, uni, gamma=0.30, k=3, lam=0.01):
    n = len(f)
    if n < 2:
        return list(f)
    vols = [float((uni.get(s) or {}).get('vol20') or 0.0) for s, _ in rows]
    valid = sorted(v for v in vols if v > 0)
    if not valid:
        return list(f)
    med = valid[len(valid) // 2]
    vols = [v if v > 0 else med for v in vols]
    zlv = _zrow([math.log(max(v * 100.0, 0.05)) for v in vols])
    cols = [zlv, [x * x for x in zlv]]
    cols.append(_zrow(_avg_ranks([float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows])))
    facs, has_any = [], False
    for s, _ in rows:
        bb = (uni.get(s) or {}).get('fac')
        if isinstance(bb, (list, tuple)) and len(bb) >= 1:
            has_any = True
            facs.append([float(bb[j]) if j < len(bb) and bb[j] is not None else 0.0 for j in range(k)])
        else:
            facs.append([0.0] * k)
    if has_any:
        for j in range(k):
            cols.append(_zrow([facs[r][j] for r in range(n)]))
    p = len(cols)
    means = [sum(cols[a]) / float(n) for a in range(p)]
    Xc = [[cols[a][r] - means[a] for a in range(p)] for r in range(n)]
    fv = [float(x) for x in f]
    beta = _ridge(Xc, fv, lam)
    if beta is None:
        return list(f)
    res = [fv[r] - sum(Xc[r][a] * beta[a] for a in range(p)) for r in range(n)]
    zf, zr = _zrow(fv), _zrow(res)
    return [(1.0 - gamma) * zf[r] + gamma * zr[r] for r in range(n)]


def mirror_rank_cands(rows, uni, gamma=0.30, k=3):
    if len(rows) <= 1:
        return list(rows)
    gaps = [-float(g) for _, g in rows]
    moms = [float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows]
    amts = [float((uni.get(s) or {}).get('amt20') or 0.0) for s, _ in rows]

    def zs(a):
        m = sum(a) / len(a)
        sd = (sum((x - m) ** 2 for x in a) / len(a)) ** 0.5
        return [(x - m) / sd if sd > 1e-12 else 0.0 for x in a]

    zg, zm, za = zs(gaps), zs(moms), zs(amts)
    f = [0.4 * zg[i] + 0.4 * zm[i] + 0.2 * za[i] for i in range(len(rows))]
    if gamma <= 0.0:
        sc = f
    else:
        sc = mirror_neutral(f, rows, uni, gamma=gamma, k=k)
    out = [(rows[i][0], sc[i]) for i in range(len(rows))]
    out.sort(key=lambda x: -x[1])
    return out


def load_prod():
    """加载生产 02 main.py（借用测试桩），用于逐日对账「回测 = 上线代码」。"""
    try:
        import test_v181_grid as base
        return base.load()
    except Exception:
        return None


# ======================================================================
# 2. 回测执行
# ======================================================================
def run_variant(t, R, col='n1030', gamma=0.30, Lh=40, k=3, mod=None, n=5):
    """返回 dict: v(日收益%)、ic(候选池 RankIC)、nc(候选数)、nt(下单数)、agree(与生产一致天数)。"""
    dates = list(R.index)
    out, ics, ncs, nts = [], [], [], []
    agree, checked = 0, 0
    for i, day in enumerate(dates):
        c = b.pool(t[t['date'] == day])
        ncs.append(len(c))
        if not len(c):
            out.append(0.0)
            ics.append(np.nan)
            nts.append(0)
            continue
        fac = loadings_for(R, i, Lh, k) if (gamma > 0 and k > 0) else None
        rows = [(str(r.sym), float(r.gap)) for r in c.itertuples(index=False)]
        uni = {}
        for r in c.itertuples(index=False):
            s = str(r.sym)
            uni[s] = {
                'mom5': float(r.mom5), 'amt20': float(r.amt20),
                'vol20': float(r.vol20) if gamma > 0 else 0.0,
                'fac': fac.loc[s].values.tolist() if (fac is not None and s in fac.index) else [],
            }
        if mod is not None:
            old = (mod.RRST_ON, mod.RRST_GAMMA, mod.RRST_K)
            try:
                mod.RRST_ON = bool(gamma > 0)
                mod.RRST_GAMMA = float(gamma)
                mod.RRST_K = int(k)
                rk = mod._rank_cands(rows, uni)
            finally:
                mod.RRST_ON, mod.RRST_GAMMA, mod.RRST_K = old
            rk_m = mirror_rank_cands(rows, uni, gamma=gamma, k=k)
            checked += 1
            if [s for s, _ in rk[:n]] == [s for s, _ in rk_m[:n]]:
                agree += 1
        else:
            rk = mirror_rank_cands(rows, uni, gamma=gamma, k=k)
        sc_map = dict(rk)
        sc = np.array([sc_map[s] for s, _ in rows], float)
        top_syms = [s for s, _ in rk[:n]]
        sub = c[c['sym'].astype(str).isin(top_syms)]
        w = min(0.90 / len(sub), 0.45)
        out.append(float((sub[col].values * w).sum()) / 100.0)
        y = c[col].values
        rs = pd.Series(sc).rank().values
        ry = pd.Series(y).rank().values
        if np.std(rs) < 1e-12 or np.std(ry) < 1e-12:
            ics.append(np.nan)
        else:
            ics.append(float(np.corrcoef(rs, ry)[0, 1]))
        nts.append(len(sub))
    return {'v': np.array(out), 'ic': np.array(ics), 'nc': np.array(ncs),
            'nt': np.array(nts), 'agree': agree, 'checked': checked}


def stats(v, ic):
    v = np.asarray(v, float)
    mu = float(v.mean())
    sd = float(v.std(ddof=1))
    tv = mu / (sd / np.sqrt(len(v))) if sd > 0 else 0.0
    cum = np.cumprod(1 + v / 100.0)
    dd = float(((cum / np.maximum.accumulate(cum)) - 1).min() * 100)
    wr = float((v > 0).mean() * 100)
    ic = np.asarray(ic, float)
    ok = ~np.isnan(ic)
    icm = float(np.nanmean(ic))
    icir = float(icm / np.nanstd(ic[ok], ddof=1)) if ok.sum() > 1 else 0.0
    tic = float(icir * np.sqrt(ok.sum()))
    return {'mu': mu, 't': tv, 'dd': dd, 'win': wr, 'comp': float((cum[-1] - 1) * 100),
            'ic': icm, 'icir': icir, 'tic': tic, 'n_ic': int(ok.sum())}


def fmt(tag, s):
    return ('%-22s 日均 %+.4f%% 年化 %+6.1f%% t %+5.2f 回撤 %6.2f%% 胜率 %4.1f%% 复利 %+6.2f%% '
            '| RankIC %.4f ICIR %.2f tIC %+5.2f' % (
                tag, s['mu'], s['mu'] * 244, s['t'], s['dd'], s['win'], s['comp'],
                s['ic'], s['icir'], s['tic']))


def paired(dv, B=B_BOOT, block=BLOCK, seed=SEED):
    rng = np.random.default_rng(seed)
    n = len(dv)
    nb = n // block
    if nb < 1:
        return float(dv.mean()), float(dv.mean()), float(dv.mean()), 0.0
    bs = []
    for _ in range(B):
        st = rng.integers(0, nb, nb)
        idx = np.concatenate([np.arange(k * block, (k + 1) * block) for k in st])
        bs.append(dv[idx].mean())
    bs = np.array(bs)
    return float(dv.mean()), float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5)), float((bs > 0).mean() * 100)


# ======================================================================
# 3. 被否决方案：RRST 双头分档选券（走步岭回归 + 逻辑回归）
# ======================================================================
def two_head_rejected(t, mod=None):
    dates = sorted(t['date'].unique())

    def zrow(x):
        x = np.asarray(x, float)
        sd = x.std(ddof=1)
        return (x - x.mean()) / sd if sd > 1e-12 else np.zeros_like(x)

    F = []
    for i, day in enumerate(dates):
        c = b.pool(t[t['date'] == day]).copy()
        if not len(c):
            continue
        c['di'] = i
        c['zg'] = zrow(-c['gap'].values)
        c['zm'] = zrow(c['mom5'].values)
        c['za'] = zrow(c['amt20'].values)
        c['zr1'] = zrow(c['ret1'].values)
        c['zrp'] = zrow(c['range_prev'].values)
        c['zvol'] = zrow(np.log(np.clip(c['vol20'].values * 100.0, 0.05, None)))
        c['base'] = 0.4 * c['zg'] + 0.4 * c['zm'] + 0.2 * c['za']
        c['ybp'] = (c['c1030'].values / c['op'].values - 1.0) * 1e4
        c['t1'] = c['ybp'].values / (c['vol20'].values * 100.0 * 100.0)
        c['t2'] = (c['ybp'].values > 0).astype(float)
        F.append(c)
    P = pd.concat(F, ignore_index=True)
    FEATS = ['zg', 'zm', 'za', 'zr1', 'zrp', 'zvol']

    def fit_ridge(X, y, lam=1.0):
        Xc = X - X.mean(0)
        br = np.linalg.solve(Xc.T @ Xc + lam * np.eye(X.shape[1]), Xc.T @ (y - y.mean()))
        return br, y.mean(), X.mean(0)

    def fit_logit(X, y, lam=1.0, iters=25):
        xm = X.mean(0)
        X1 = np.column_stack([np.ones(len(X)), X - xm])
        w = np.zeros(X1.shape[1])
        for _ in range(iters):
            p = 1.0 / (1.0 + np.exp(-X1 @ w))
            W = np.clip(p * (1 - p), 1e-6, None)
            g = X1.T @ (p - y) + lam * np.r_[0, w[1:]]
            H = X1.T @ (W[:, None] * X1) + lam * np.diag(np.r_[0, np.ones(X.shape[1])])
            step = np.linalg.solve(H, g)
            w -= step
            if np.abs(step).max() < 1e-7:
                break
        return w, xm

    res = []
    for di, gg in P.groupby('di'):
        hist = P[P.di < di]
        gg = gg.copy()
        if len(hist) < 200 or hist.di.nunique() < 10:
            gg['s1'] = np.nan
            gg['s2'] = np.nan
        else:
            Xh = hist[FEATS].values
            br, b0, xm = fit_ridge(Xh, hist['t1'].values)
            wl, xm2 = fit_logit(Xh, hist['t2'].values)
            Xc = gg[FEATS].values
            gg['s1'] = (Xc - xm) @ br + b0
            gg['s2'] = 1.0 / (1.0 + np.exp(-(np.column_stack([np.ones(len(Xc)), Xc - xm2]) @ wl)))
        res.append(gg)
    Q = pd.concat(res, ignore_index=True)
    Qd = Q[Q['s1'].notna()].copy()

    def ev(tag, picker):
        out = []
        for _di, gg in Qd.groupby('di'):
            sub = picker(gg)
            w = min(0.90 / len(sub), 0.45)
            out.append(float((sub['n1030'].values * w).sum()) / 100.0)
        v = np.array(out)
        mu = v.mean()
        tv = mu / (v.std(ddof=1) / np.sqrt(len(v)))
        cum = np.cumprod(1 + v / 100)
        dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
        return tag, mu, tv, dd, v

    def tier(gg):
        a = gg.sort_values('s1', ascending=False).head(3)
        rest = gg.sort_values('s1', ascending=False).iloc[3:]
        return pd.concat([a, rest.sort_values('s2', ascending=False).head(2)])

    rows = [
        ev('base composite', lambda gg: gg.sort_values('base', ascending=False).head(5)),
        ev('s1 vol-scaled only', lambda gg: gg.sort_values('s1', ascending=False).head(5)),
        ev('s2 win-prob only', lambda gg: gg.sort_values('s2', ascending=False).head(5)),
        ev('tier s1x3 + s2x2', tier),
        ev('tier base x3 + s2x2', lambda gg: pd.concat([
            gg.sort_values('base', ascending=False).head(3),
            gg.sort_values('base', ascending=False).iloc[3:].sort_values('s2', ascending=False).head(2)])),
    ]
    print('  可评分日 %d 天（前 10 天无训练样本，走步扩展窗；特征 6 个，岭/逻辑 L2=1.0）' % Qd['di'].nunique())
    base_v = rows[0][4]
    for tag, mu, tv, dd, v in rows:
        d = v - base_v
        td = d.mean() / (d.std(ddof=1) / np.sqrt(len(d))) if d.std() > 0 else 0.0
        print('  %-22s 日均 %+.4f%% t %+5.2f 回撤 %6.2f%% | vs 基线 %+.4f%% t %+5.2f' % (
            tag, mu, tv, dd, d.mean(), td))


# ======================================================================
# 4. 主流程
# ======================================================================
def main():
    t, R = prepare()
    dates = list(R.index)
    print('样本：%d 券日 / %d 只 / %d 日（%s ~ %s）；n=5，w=min(90%%/n,45%%)，op→10:30，10bp 成本' % (
        len(t), t['sym'].nunique(), len(dates), dates[0], dates[-1]))
    # 泄漏自检：ret1（截至昨日）与今日开盘跳空/当日开→收的相关
    open_ret = (t['c1030'] / t['op'] - 1.0) * 100.0
    print('泄漏自检：corr(ret1 截至昨日, 当日 open→10:30) = %.3f（旧未来函数构建器是 0.94）' % (
        t['ret1'].corr(open_ret)))
    # fac 只用当日之前的数据：打印 i=50 的窗口首尾
    i0 = 50
    W = R.iloc[max(0, i0 - 40):i0]
    print('fac 窗口自检：第 %d 日(%s) 的 B 取 %d 日 %s ~ %s（不含当日）' % (
        i0, dates[i0], len(W), W.index[0], W.index[-1]))
    mod = load_prod()
    print('生产模块：%s' % ('已加载，逐日对账 _rank_cands 与镜像 top5' if mod is not None else '不可用，只用镜像'))

    print('\n=== A. 打分残差化：主对比（99 日，主出场 10:30 / n1030）===')
    raw = run_variant(t, R, gamma=0.0, mod=mod)
    s0 = stats(raw['v'], raw['ic'])
    print('  ' + fmt('v20.8 原始复合分', s0))
    if mod is not None:
        print('  对账：raw 一致 %d/%d 天' % (raw['agree'], raw['checked']))
    chosen = None
    for tag, kw in [
        ('γ=0.30 Lh=40 k=3 ★', dict(gamma=0.30, Lh=40, k=3)),
        ('γ=1.00 Lh=40 k=3', dict(gamma=1.00, Lh=40, k=3)),
        ('γ=0.25 Lh=30 k=3', dict(gamma=0.25, Lh=30, k=3)),
        ('γ=0.30 Lh=30 k=3', dict(gamma=0.30, Lh=30, k=3)),
        ('γ=0.30 Lh=60 k=3', dict(gamma=0.30, Lh=60, k=3)),
    ]:
        r = run_variant(t, R, mod=mod, **kw)
        s = stats(r['v'], r['ic'])
        d = r['v'] - raw['v']
        td = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        dic = r['ic'] - raw['ic']
        ok = ~np.isnan(dic)
        print('  ' + fmt(tag, s) + ' | Δ日均 %+.4f%% t %+5.2f ΔIC %+.4f' % (
            d.mean(), td, np.nanmean(dic)))
        if mod is not None:
            print('    对账：top5 一致 %d/%d 天' % (r['agree'], r['checked']))
        if '★' in tag:
            chosen = r

    print('\n=== A2. 敏感性网格（k=3；每格 = 该参数下的日均%% / RankIC / 回撤%%）===')
    gridL = (30, 40, 60)
    gridG = (0.20, 0.30, 0.40, 0.50, 1.00)
    print('  %-8s' % 'Lh\\γ' + ''.join('%16s' % ('%.2f' % g) for g in gridG))
    for Lh in gridL:
        cells = []
        for gm in gridG:
            r = run_variant(t, R, gamma=gm, Lh=Lh, k=3, mod=mod)
            s = stats(r['v'], r['ic'])
            cells.append('%+.4f/%+.4f/%5.2f' % (s['mu'], s['ic'], s['dd']))
        print('  Lh=%-5d' % Lh + ''.join('%23s' % c for c in cells))

    print('\n=== B. 分半 / 其它出场时点（γ=0.30 Lh=40 k=3 对 v20.8 原始分）===')
    v0, v1 = raw['v'], chosen['v']
    for lab, sl in [('前半 0-49', slice(0, 50)), ('后半 50-98', slice(50, 99))]:
        print('  %s：原始 %+.4f%% → 中性 %+.4f%%（差 %+.4f%%）；IC %.4f → %.4f' % (
            lab, v0[sl].mean(), v1[sl].mean(), v1[sl].mean() - v0[sl].mean(),
            np.nanmean(raw['ic'][sl]), np.nanmean(chosen['ic'][sl])))
    for col, name in (('n931', '09:31 出'), ('n1000', '10:00 出'), ('nclose', '收盘出')):
        r0 = run_variant(t, R, col=col, gamma=0.0, mod=mod)
        r1 = run_variant(t, R, col=col, gamma=0.30, Lh=40, k=3, mod=mod)
        a, c = stats(r0['v'], r0['ic']), stats(r1['v'], r1['ic'])
        d = r1['v'] - r0['v']
        print('  %-8s 原始 %+.4f%%(t%+.2f, 回撤%.2f%%) → 中性 %+.4f%%(t%+.2f, 回撤%.2f%%) 差 %+.4f%% t %+.2f' % (
            name, a['mu'], a['t'], a['dd'], c['mu'], c['t'], c['dd'],
            d.mean(), d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))))

    print('\n=== C. 10 日块循环自助 %d 次（配对差：中性 − 原始）===' % B_BOOT)
    d = v1 - v0
    dm, lo, hi, pos = paired(d)
    print('  Δ日均收益 %+.4f%%  95%%区间 [%+.4f%%, %+.4f%%]  正占比 %.1f%%' % (dm, lo, hi, pos))
    dic = chosen['ic'] - raw['ic']
    ok = ~np.isnan(dic)
    dm, lo, hi, pos = paired(dic[ok])
    print('  ΔRankIC   %+.4f    95%%区间 [%+.4f, %+.4f]    正占比 %.1f%%' % (dm, lo, hi, pos))
    print('  使用说明：γ=0.30 的日均增益是「期望持平略增、风险调整明显改善」；'
          'IC 提升在网格里成片为正，收益提升集中在 γ=0.25~0.30，属于温和倾斜而非暴利开关。')

    print('\n=== D. 被否决：RRST 双头分档选券（学习头；与基线同 87 个可评分日）===')
    two_head_rejected(t)

    print('\n=== E. 结论 ===')
    print('  1) 采纳：γ=0.30 / Lh=40 / k=3 的打分残差化；只改排序，不改门槛/只数/仓位/出场。')
    print('  2) 否决：双头学习分档（s1 波动缩放头 + s2 胜率头），在 6 特征小样本上显著跑输，不搬网络。')
    print('  3) 上线：_daily_cache 缓存 version 16 新增 vol20/fac；_rank_cands 缺字段自动退回 v20.8。')


if __name__ == '__main__':
    main()