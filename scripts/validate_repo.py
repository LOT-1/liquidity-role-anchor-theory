# coding=utf-8
"""理论仓库推送前校验：结构、版本、JSON、LaTeX 定界符、相对链接与脱敏。"""
from __future__ import print_function

import io
import json
import os
import re
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

REQUIRED = [
    'README.md', 'VERSION', 'CHANGELOG.md', 'ROADMAP.md',
    'ITERATION_PROTOCOL.md', 'CITATION.cff', 'LICENSE.md',
    'theory/README.md',
    'theory/流动性角色与锚定价差理论_v1.0_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.1_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.2_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.2.1_附注_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.3_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.4_20261220.md',
    'theory/理论精要_v1.0_20261220.md',
    'theory/理论精要_v1.1_20261220.md',
    'theory/理论精要_v1.2_20261220.md',
    'theory/理论精要_v1.2.2_20261220.md',
    'theory/理论精要_v1.3_20261220.md',
    'theory/理论精要_v1.4_20261220.md',
    'docs/公开审阅与复现指南.md',
    'docs/全面检查核验记录_v1.2.2.md',
    'research/v22/anchor_theory_tests.json',
    'research/v23/execution_boundary_tests.json',
    'research/v23/execution_aware_gap_tests.json',
    'research/v24/theory_extensions.json',
    'research/v24/live_auction_fills_sanitized.jsonl',
    'research/v25/comparative_statics.json',
    'research/v26/execution_frontier.json',
    'research/v26/robustness.json',
    'research/v26/README.md',
    'research/v26/PREREGISTRATION.md',
    'research/v27/README.md',
    'research/v27/simulation_lab.json',
    'research/v28/README.md',
    'research/v28/threshold_curves.json',
    'lab/README.md',
    'lab/frontier_lab.py',
    'lab/threshold_curves.py',
    'desk/theory_v1_tests.py', 'desk/theory_v1_1_tests.py', 'desk/theory_v1_2_tests.py',
    'desk/theory_v1_2_robustness.py',
]

TEXT_EXT = {'.md', '.txt', '.json', '.jsonl', '.py', '.cff', '.yml', '.yaml', 'VERSION'}
SENSITIVE = [
    re.compile('279' + '39'),
    re.compile('Work' + 'Buddy'),
    re.compile(r'gho_[A-Za-z0-9]'),
    re.compile('app_' + '17m2'),
    re.compile('client:' + '582478'),
    re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'),
]


def walk_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__')]
        for f in files:
            yield os.path.relpath(os.path.join(base, f), ROOT).replace(os.sep, '/')


def check_required(errors):
    for rel in REQUIRED:
        if not os.path.isfile(os.path.join(ROOT, rel)):
            errors.append('missing required file: ' + rel)


def check_version(errors):
    ver = io.open(os.path.join(ROOT, 'VERSION'), encoding='utf-8').read().strip()
    cl = io.open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8').read()
    m = re.search(r'^##\s+v([0-9]+\.[0-9]+\.[0-9]+)', cl, re.M)
    if not m:
        errors.append('CHANGELOG has no version header')
    elif m.group(1) != ver:
        errors.append('VERSION %s != changelog top %s' % (ver, m.group(1)))
    cit = io.open(os.path.join(ROOT, 'CITATION.cff'), encoding='utf-8').read()
    cm = re.search(r'^version:\s*"([0-9]+\.[0-9]+\.[0-9]+)"', cit, re.M)
    if not cm:
        errors.append('CITATION.cff has no version field')
    elif cm.group(1) != ver:
        errors.append('VERSION %s != CITATION.cff version %s' % (ver, cm.group(1)))
    rm = re.search(r'\*\*版本：v([0-9]+\.[0-9]+\.[0-9]+)', io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read())
    if not rm:
        errors.append('README has no version banner')
    elif rm.group(1) != ver:
        errors.append('VERSION %s != README banner %s' % (ver, rm.group(1)))


def check_sensitive(rel, text, errors):
    for pat in SENSITIVE:
        if pat.search(text):
            errors.append('sensitive residue %s in %s' % (pat.pattern, rel))


def check_markdown(rel, text, errors):
    if text.count('\\(') != text.count('\\)'):
        errors.append('unbalanced inline LaTeX in ' + rel)
    if text.count('\\[') != text.count('\\]'):
        errors.append('unbalanced display LaTeX in ' + rel)
    if text.count('```') % 2:
        errors.append('unbalanced code fence in ' + rel)
    for m in re.finditer(r'\]\(([^)]+)\)', text):
        target = m.group(1).strip()
        if target.startswith(('http://', 'https://', 'mailto:', '#')):
            continue
        target = unquote(target.split('#')[0])
        if not target:
            continue
        p = os.path.normpath(os.path.join(os.path.dirname(os.path.join(ROOT, rel)), target))
        if not os.path.exists(p):
            errors.append('broken relative link %s in %s' % (target, rel))


def check_python(rel, text, errors):
    try:
        compile(text, rel, 'exec')
    except SyntaxError as exc:
        errors.append('python syntax error in %s: %s' % (rel, exc))


def main():
    errors = []
    check_required(errors)
    check_version(errors)
    files = sorted(walk_files())
    checked = 0
    for rel in files:
        path = os.path.join(ROOT, rel.replace('/', os.sep))
        if os.path.splitext(rel)[1].lower() in TEXT_EXT or rel == 'VERSION':
            text = io.open(path, encoding='utf-8').read()
            check_sensitive(rel, text, errors)
            checked += 1
            if rel.endswith('.md'):
                check_markdown(rel, text, errors)
            elif rel.endswith('.py'):
                check_python(rel, text, errors)
            elif rel.endswith('.json'):
                try:
                    obj = json.loads(text)
                    if not isinstance(obj, (dict, list)):
                        errors.append('JSON root is not object/array: ' + rel)
                except Exception as exc:
                    errors.append('invalid JSON %s: %s' % (rel, exc))
            elif rel.endswith('.jsonl'):
                for i, ln in enumerate(text.splitlines(), 1):
                    if ln.strip():
                        try:
                            json.loads(ln)
                        except Exception as exc:
                            errors.append('invalid JSONL %s:%d: %s' % (rel, i, exc))
    if errors:
        print('VALIDATION FAILED (%d)' % len(errors))
        for e in errors:
            print(' -', e)
        return 1
    print('VALIDATION OK: %d text files, %d required files' % (checked, len(REQUIRED)))
    return 0


if __name__ == '__main__':
    sys.exit(main())