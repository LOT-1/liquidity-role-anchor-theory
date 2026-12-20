# coding=utf-8
"""v30 公共库：99 日分钟面板、严格滞后特征与 RRST 打分的公开可复现镜像。

仅用于复现论文 / research/v30 的派生结果，不连接交易接口，不含任何原始行情。
运行前设置 CB_MIN_PATH 指向 cb_min_all.parquet（列：sym,date,hhmm,o,h,l,c,amt）。
"""
from __future__ import print_function
import math, os
import numpy as np
import pandas as pd

FEE_BP = 2.0
SLIP_BP = 8.0
AMT20_MIN = 2e7
RANGE_MAX = 0.20
P_MIN, P_MAX = 90.0, 250.0
DEFAULT_LH, DEFAULT_K, DEFAULT_LAMBDA = 40, 3, 0.01


def build_clean(path=None):
    """09:25 开盘价买入，10:30 卖出；全部特征截至昨日（严格 shift）。"""
    path = path or os.environ.get('CB_MIN_PATH', '')
    if not path or not os.path.isfile(path):
        raise SystemExit('CB_MIN_PATH not set or not found')
    df = pd.read_parquet(path, columns=['sym','date','hhmm','o','h','l','c','amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym','date','hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym','date'], sort=False):
        hh = g['hhmm'].values
        if len(hh) < 40:
            continue
        i931 = max(0, np.searchsorted(hh, 931) - 1)
        i1000 = max(0, np.searchsorted(hh, 1000) - 1)
        i1030 = max(0, np.searchsorted(hh, 1030) - 1)
        recs.append({'sym': sym, 'date': day, 'op': float(g['o'].values[0]),
                     'c931': float(g['c'].values[i931]),
                     'c1000': float(g['c'].values[i1000]),
                     'c1030': float(g['c'].values[i1030]),
                     'close': float(g['c'].values[-1]),
                     'hi': float(g['h'].max()), 'lo': float(g['l'].min()),
                     'amt': float(g['amt'].sum())})
    t = pd.DataFrame(recs).sort_values(['sym','date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['prev_hi'] = g['hi'].shift(1)
    t['prev_lo'] = g['lo'].shift(1)
    t['ret1'] = g['close'].pct_change().shift(1) * 100.0
    t['mom5'] = g['close'].pct_change(5).shift(1) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    t['range_prev'] = t['prev_hi'] / t['prev_lo'] - 1.0
    t = t.dropna(subset=['prev','prev_lo','ret1','mom5','amt20']).reset_index(drop=True)
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    for k, col in (('n931','c931'), ('n1000','c1000'), ('n1030','c1030'), ('nclose','close')):
        t[k] = (t[col] / t['op'] - 1.0) * 1e4 - FEE_BP - SLIP_BP
    return t


def prepare_panel(path=None):
    t = build_clean(path).sort_values(['sym','date']).reset_index(drop=True)
    t['own_ret'] = t['close'] / t['prev'] - 1.0
    v = t.groupby('sym')['ret1'].transform(lambda s: s.rolling(20, min_periods=10).std())
    t['vol20'] = (v.fillna(t['ret1'].abs().clip(lower=0.2)) / 100.0).astype(float)
    R = t.pivot_table(index='date', columns='sym', values='own_ret')
    return t, R


def pool(gg, hi=-0.2, lo=-6.0, ret1_floor=-5.0, range_max=RANGE_MAX, amt_min=AMT20_MIN):
    c = gg[(gg['amt20'] >= amt_min) & (gg['prev'] >= P_MIN) & (gg['prev'] <= P_MAX) &
           (gg['ret1'] >= ret1_floor)]
    if range_max is not None:
        c = c[c['range_prev'] <= range_max]
    return c[(c['gap'] >= lo) & (c['gap'] <= hi)]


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
    n = len(Xc); p = len(Xc[0]) if n else 0
    A = [[0.0] * p for _ in range(p)]
    bb = [0.0] * p
    for r in range(n):
        xr, yr = Xc[r], y[r]
        for a in range(p):
            xa = xr[a]; bb[a] += xa * yr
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


def pca_loadings_np(W, k=DEFAULT_K):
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


def loadings_for(R, i, Lh=DEFAULT_LH, k=DEFAULT_K):
    W = R.iloc[max(0, i - Lh):i]
    return pca_loadings_np(W, k)


def mirror_neutral(f, rows, uni, gamma=0.30, k=DEFAULT_K, lam=DEFAULT_LAMBDA):
    """把原始分 f 对波动、波动平方、动量秩、因子载荷做岭回归取残差，再混合。"""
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


def zs_prod(a):
    m = sum(a) / len(a)
    sd = (sum((x - m) ** 2 for x in a) / len(a)) ** 0.5
    return [(x - m) / sd if sd > 1e-12 else 0.0 for x in a]


def rank_candidates(rows, uni, weights=(0.4, 0.4, 0.2), gamma=0.30, k=DEFAULT_K):
    """生产打分镜像：weights=(gap, mom5, amt20)，gap 项取负号。"""
    if len(rows) <= 1:
        return list(rows)
    wg, wm, wa = weights
    gaps = [-float(g) for _, g in rows]
    moms = [float((uni.get(s) or {}).get('mom5') or 0.0) for s, _ in rows]
    amts = [float((uni.get(s) or {}).get('amt20') or 0.0) for s, _ in rows]
    zg, zm, za = zs_prod(gaps), zs_prod(moms), zs_prod(amts)
    f = [wg * zg[i] + wm * zm[i] + wa * za[i] for i in range(len(rows))]
    sc = mirror_neutral(f, rows, uni, gamma=gamma, k=k) if gamma > 0 else f
    out = [(rows[i][0], sc[i]) for i in range(len(rows))]
    out.sort(key=lambda x: -x[1])
    return out