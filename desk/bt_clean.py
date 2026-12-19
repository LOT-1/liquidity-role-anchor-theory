# coding=utf-8
"""bt_clean —— 02 转债 A 段回测的「无未来函数」构建器（v21.0，2026-12-18）

为什么单独写一份
----------------
12-18 复核发现：bt_exit_band.build()（以及 bt_gap_rank 等沿用它的脚本）里
    ret1  = g['close'].pct_change()        → 是「当日」涨跌
    mom5  = g['close'].pct_change(5)       → 含「当日」收盘
    amt20 = g['amt'].rolling(20).mean()     → 含「当日」全天成交额
而实盘 09:22 的 _daily_cache() 用到的日线最后一根是「昨天」（data_date = 上一交易日），
拿 c[-1]/c[-2]−1、c[-1]/c[-6]−1、a[-20:].mean() —— 都是「截至昨日」。
即旧构建器的选券打分/门槛带着当日收盘才有的信息（corr(ret1, 当日开盘→收盘涨幅)=0.94），
所有用它算出来的收益、权重、门槛结论都偏高，不能引用。本文件把特征一律 shift(1)，
并补上实盘 _universe 的 range_prev（昨日振幅）过滤，口径与生产一致。

口径：09:25 定盘 open 买入，EXIT 时点卖出（默认 10:30），净收益 = 卖价/开盘价−1
      − FEE_BP(2) − SLIP_BP(8)，单位 bp；仓位 w=min(90%/N, 45%)，等权。
数据：cb_min_all.parquet（100 日，2026-07-14 ~ 12-08）；shift 后有效样本 90 日（07-28 起）。
"""
from __future__ import print_function

import os

import numpy as np
import pandas as pd

P = os.environ.get(
    'CB_MIN_PATH',
    r'<DATA_ROOT>\hf\cb_min_all.parquet')
FEE_BP = 2.0
SLIP_BP = 8.0
AMT20_MIN = 2e7
RANGE_MAX = 0.20
P_MIN, P_MAX = 90.0, 250.0


def build_clean():
    df = pd.read_parquet(P, columns=['sym', 'date', 'hhmm', 'o', 'h', 'l', 'c', 'amt'])
    df = df[(df['c'] > 0) & (df['o'] > 0)]
    df['date'] = pd.to_datetime(df['date']).dt.date
    df = df.sort_values(['sym', 'date', 'hhmm']).reset_index(drop=True)
    recs = []
    for (sym, day), g in df.groupby(['sym', 'date'], sort=False):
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
    t = pd.DataFrame(recs).sort_values(['sym', 'date']).reset_index(drop=True)
    g = t.groupby('sym')
    t['prev'] = g['close'].shift(1)
    t['prev_hi'] = g['hi'].shift(1)
    t['prev_lo'] = g['lo'].shift(1)
    # 「截至昨日」—— 与实盘 _daily_cache() 的 c[-1]/c[-2]、c[-1]/c[-6]、a[-20:].mean() 对齐
    t['ret1'] = g['close'].pct_change().shift(1) * 100.0
    t['mom5'] = g['close'].pct_change(5).shift(1) * 100.0
    t['amt20'] = g['amt'].transform(lambda s: s.rolling(20, min_periods=10).mean().shift(1))
    t['range_prev'] = t['prev_hi'] / t['prev_lo'] - 1.0
    t = t.dropna(subset=['prev', 'prev_lo', 'ret1', 'mom5', 'amt20']).reset_index(drop=True)
    t['gap'] = (t['op'] / t['prev'] - 1.0) * 100.0
    for k, col in (('n931', 'c931'), ('n1000', 'c1000'), ('n1030', 'c1030'), ('nclose', 'close')):
        t[k] = (t[col] / t['op'] - 1.0) * 1e4 - FEE_BP - SLIP_BP
    return t


def zs(s):
    sd = s.std()
    return (s - s.mean()) / sd if sd and sd > 1e-12 else s * 0.0


def stats(v):
    v = np.asarray(v, float)
    mu, sd = v.mean(), v.std(ddof=1)
    cum = np.cumprod(1 + v / 100.0)
    dd = ((cum / np.maximum.accumulate(cum)) - 1).min() * 100
    return mu, mu / (sd / np.sqrt(len(v))), (v > 0).mean() * 100, dd


def pool(gg, hi=-0.2, lo=-6.0, ret1_floor=-5.0, range_max=RANGE_MAX, amt_min=AMT20_MIN):
    c = gg[(gg['amt20'] >= amt_min) & (gg['prev'] >= P_MIN) & (gg['prev'] <= P_MAX) &
           (gg['ret1'] >= ret1_floor)]
    if range_max is not None:
        c = c[c['range_prev'] <= range_max]
    return c[(c['gap'] >= lo) & (c['gap'] <= hi)]


def run(t, hi=-0.2, lo=-6.0, ret1_floor=-5.0, n=5, wg=0.4, wm=0.4, wa=0.2,
        col='n1030', range_max=RANGE_MAX):
    out, nc, nt = [], [], []
    for day, gg in t.groupby('date'):
        c = pool(gg, hi, lo, ret1_floor, range_max)
        nc.append(len(c))
        if not len(c):
            out.append(0.0); nt.append(0); continue
        sc = wg * zs(-c['gap']) + wm * zs(c['mom5']) + wa * zs(c['amt20'])
        sub = c.assign(score=sc).sort_values('score', ascending=False).head(n)
        w = min(0.90 / len(sub), 0.45)
        out.append(float((sub[col].values * w).sum()) / 100.0)
        nt.append(len(sub))
    return np.array(out), np.array(nc), np.array(nt)


def _row(tag, v, nc=None, nt=None):
    mu, tv, wr, dd = stats(v)
    s = '%-26s 日均 %+7.4f%%  年化 %+7.1f%%  t %+5.2f  胜率 %4.1f%%  回撤 %6.2f%%' % (
        tag, mu, mu * 244, tv, wr, dd)
    if nc is not None:
        s += '  候选 %5.1f/日' % nc.mean()
    if nt is not None:
        s += '  下单 %.2f/日' % nt.mean()
    return s


def main():
    t = build_clean()
    v0, _, _ = run(t, range_max=None)
    v1, _, _ = run(t)
    print('样本：%d 券日 / %d 只 / %d 日 (%s ~ %s)' % (
        len(t), t['sym'].nunique(), t['date'].nunique(), t['date'].min(), t['date'].max()))
    print('无未来校验：corr(ret1(截至昨日), 当日开盘→收盘) = %.3f（旧构建器是 0.94，就是未来函数）'
          % t['ret1'].corr(t['nclose']))
    print('range_prev 过滤影响：无过滤 %+.4f%%/日（t %.2f） → 加过滤 %+.4f%%/日（t %.2f）\n' % (
        v0.mean(), stats(v0)[1], v1.mean(), stats(v1)[1]))

    print('=== A. 上沿 hi（ret1>=-5、w(.4,.4,.2)、n=5、10:30 出、含 range_prev 过滤）===')
    for hi in (-0.6, -0.4, -0.3, -0.2, -0.1, 0.0):
        v, nc, nt = run(t, hi=hi)
        print('  ' + _row('hi=%+.2f%%' % hi, v, nc, nt))

    print('\n=== B. 昨日跌幅 floor ret1（hi=-0.2）===')
    for f in (0.0, -1.0, -2.0, -3.0, -4.0, -5.0, -6.0, -8.0, -99.0):
        v, nc, nt = run(t, ret1_floor=f)
        print('  ' + _row('floor=%6.1f%%' % f, v, nc, nt))

    print('\n=== C. 复合分权重（hi=-0.2）===')
    for wg, wm, wa in [(0.4, 0.4, 0.2), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
                       (0.34, 0.33, 0.33), (0.5, 0.3, 0.2), (0.3, 0.5, 0.2), (0.2, 0.6, 0.2)]:
        v, nc, nt = run(t, wg=wg, wm=wm, wa=wa)
        print('  ' + _row('w=(%.2f,%.2f,%.2f)' % (wg, wm, wa), v))

    print('\n=== D. 出场时点（hi=-0.2）===')
    for col, lab in (('n931', '09:31'), ('n1000', '10:00'), ('n1030', '10:30'), ('nclose', '收盘')):
        v, nc, nt = run(t, col=col)
        print('  ' + _row('exit ' + lab, v))

    print('\n=== E. 只数（hi=-0.2）===')
    for nn in (3, 4, 5, 6):
        v, nc, nt = run(t, n=nn)
        print('  ' + _row('n=%d' % nn, v, nc, nt))

    print('\n=== F. v20.9 保留与否：hi=-0.4 vs hi=-0.2（逐日差）===')
    v4, c4, t4 = run(t, hi=-0.4)
    v2, c2, t2 = run(t, hi=-0.2)
    d = v2 - v4
    print('  hi=-0.4: 候选 %.1f/日 下单 %.2f/日 满 5 只天数 %d/%d' % (c4.mean(), t4.mean(), (t4 == 5).sum(), len(t4)))
    print('  hi=-0.2: 候选 %.1f/日 下单 %.2f/日 满 5 只天数 %d/%d' % (c2.mean(), t2.mean(), (t2 == 5).sum(), len(t2)))
    print('  逐日差 %+.4f%%/日  t=%.2f  → 期望持平，放宽换取成交频率' % (
        d.mean(), d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))))


if __name__ == '__main__':
    main()