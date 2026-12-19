# coding=utf-8
"""实盘竞价成交质量汇总：把审计日志里的成交换算成执行楔子 δ 与回收比例 f。

理论 v0.2 的口径：
  gap_open = open / pre_close - 1
  delta    = fill_px / open - 1
  f        = (fill_px - open) / (pre_close - open)   （仅 open < pre_close 时定义）
  wedge 盈亏平衡线（10bp 成本）：0.625%/笔，见 research/v23/execution_boundary_tests.json

用法：
  python execution_quality_report.py
  python execution_quality_report.py --out research/v23/live_execution_quality_latest.json
只读审计日志，不改任何生产文件。
"""
from __future__ import print_function

import argparse
import glob
import io
import json
import os
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
DEFAULT_AUDITS = [os.path.join(BASE, 'logs', 'cb_auction_audit.jsonl')]
DEFAULT_OUT = os.path.join(BASE, 'research', 'v23', 'live_execution_quality_latest.json')
DEFAULT_BOUND = os.path.join(BASE, 'research', 'v23', 'execution_boundary_tests.json')


def _mean(xs):
    return round(sum(xs) / len(xs), 4) if xs else None


def _median(xs):
    if not xs:
        return None
    s = sorted(xs)
    n = len(s)
    return round(s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2]), 4)


def load_fills(paths):
    rows = []
    for p in paths:
        if not os.path.isfile(p):
            continue
        with io.open(p, 'r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get('kind') != 'fill' or not r.get('filled'):
                    continue
                px, op, pc = r.get('fill_px'), r.get('open'), r.get('pre_close')
                try:
                    px, op, pc = float(px), float(op), float(pc)
                except (TypeError, ValueError):
                    continue
                if px <= 0 or op <= 0 or pc <= 0:
                    continue
                gap = op / pc - 1.0
                g = pc / op - 1.0
                wedge = px / op - 1.0
                f = (px - op) / (pc - op) if pc != op else None
                rows.append({
                    'file': os.path.basename(p), 'day': str(r.get('t') or '')[:10],
                    'symbol': r.get('symbol'), 'pre_close': pc, 'open': op, 'fill_px': px,
                    'gap_open_pct': round(gap * 100.0, 3),
                    'g_pct': round(g * 100.0, 3),
                    'wedge_pct': round(wedge * 100.0, 3),
                    'f': round(f, 3) if f is not None else None,
                })
    rows.sort(key=lambda x: (x['day'], x['symbol'] or ''))
    return rows


def summarize(rows):
    ws = [r['wedge_pct'] for r in rows]
    fs = [r['f'] for r in rows if r['f'] is not None]
    gap_down = [r for r in rows if r['open'] < r['pre_close']]
    gap_up = [r for r in rows if r['open'] >= r['pre_close']]
    return {
        'n': len(rows), 'wedge_mean_pct': _mean(ws), 'wedge_median_pct': _median(ws),
        'f_mean': _mean(fs), 'f_median': _median(fs),
        'gap_down_n': len(gap_down),
        'gap_down_wedge_mean_pct': _mean([r['wedge_pct'] for r in gap_down]),
        'gap_down_f_mean': _mean([r['f'] for r in gap_down if r['f'] is not None]),
        'gap_up_n': len(gap_up),
        'gap_up_wedge_mean_pct': _mean([r['wedge_pct'] for r in gap_up]),
        'gap_up_f_mean': _mean([r['f'] for r in gap_up if r['f'] is not None]),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audit', nargs='*', default=None)
    ap.add_argument('--out', default=DEFAULT_OUT)
    ap.add_argument('--bound', default=DEFAULT_BOUND)
    args = ap.parse_args()
    paths = args.audit or DEFAULT_AUDITS
    if args.audit is None:
        extra = sorted(glob.glob(os.path.join(BASE, 'logs', 'cb_auction_audit_*.jsonl')))
        paths = DEFAULT_AUDITS + [p for p in extra if p not in DEFAULT_AUDITS]
    rows = load_fills(paths)
    bound = None
    if os.path.isfile(args.bound):
        try:
            with io.open(args.bound, 'r', encoding='utf-8') as fh:
                d = json.load(fh)
            bound = (d.get('breakeven_wedge_pct_by_cost') or {}).get('10bp')
        except Exception:
            pass
    by_day = {}
    for r in rows:
        by_day.setdefault(r['day'], []).append(r)
    all_sum = summarize(rows)
    if bound is not None and all_sum.get('gap_down_wedge_mean_pct') is not None:
        gd = all_sum['gap_down_wedge_mean_pct']
        all_sum['breakeven_wedge_pct_10bp'] = bound
        all_sum['gap_down_margin_pct'] = round(bound - gd, 4)
        all_sum['gap_down_status'] = 'ABOVE_BREAKEVEN' if gd > bound else 'BELOW_BREAKEVEN'
        all_sum['note'] = '仅 gap_down（低开，g>0）的楔子可直接与 break-even 比较；全样本混入高开负楔子，不能直接下结论。'
    out = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'audit_files': [os.path.basename(p) for p in paths if os.path.isfile(p)],
        'summary_all': all_sum,
        'summary_by_day': {d: summarize(v) for d, v in sorted(by_day.items())},
        'fills': rows,
        'note': '样本仅含真实竞价审计成交；wedge_pct=fill_px/open-1；g_pct=pre_close/open-1；f=(fill_px-open)/(pre_close-open)，可为负或大于1。',
    }
    d = os.path.dirname(os.path.abspath(args.out))
    if not os.path.isdir(d):
        os.makedirs(d)
    with io.open(args.out, 'w', encoding='utf-8') as fh:
        fh.write(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out['summary_all'], ensure_ascii=False))
    print('wrote', args.out)


if __name__ == '__main__':
    main()