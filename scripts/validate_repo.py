# coding=utf-8
"""理论仓库推送前校验：结构、版本、JSON、LaTeX 定界符、相对链接与脱敏。"""
from __future__ import print_function

import hashlib
import io
import json
import os
import re
import subprocess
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
    'theory/流动性角色与锚定价差理论_v1.5_20261220.md',
    'theory/流动性角色与锚定价差理论_v1.6_20261220.md',
    'theory/流动性角色与锚定价差理论_v2.0_20261220.md',
    'theory/流动性角色与锚定价差理论_v2.1_20261220.md',
    'theory/流动性角色与锚定价差理论_v2.2_20261220.md',
    'theory/流动性角色与锚定价差理论_v2.3_20261220.md',
    'theory/流动性角色与锚定价差理论_v2.4_20261221.md',
    'theory/流动性角色与锚定价差理论_v2.5_20261222.md',
    'theory/流动性角色与锚定价差理论_v2.6_20261223.md',
    'theory/流动性角色与锚定价差理论_v2.9_20261224.md',
    'theory/流动性角色与锚定价差理论_v3.0_20261224.md',
    'theory/注意力溢价与T+1执行边界_v3.1_20261224.md',
    'theory/可见的价格与可取的收益_v3.1.1_20261224.md',
    'theory/情绪的地形_状态依赖与执行边界_v3.2_20261224.md',
    'theory/封板的形状_日线封板形态与成交选择_v3.3_20261224.md',
    'theory/封板的强度_连续梯度与成交选择_v3.4_20261224.md',
    'theory/流派理论与战法_可检验谱系_v3.5_20261224.md',
    'theory/净优势的边界_低风险溢价的来源成本与容量_v3.6_20261224.md',
    'theory/涨停前路径_成本分布与回踩容忍_v3.7_20261225.md',
    'theory/投资思想综合与市场认识论_v2.7_20261223.md',
    'theory/投资思想综合与市场认识论_v2.8_20261223.md',
    'theory/理论精要_v1.0_20261220.md',
    'theory/理论精要_v1.1_20261220.md',
    'theory/理论精要_v1.2_20261220.md',
    'theory/理论精要_v1.2.2_20261220.md',
    'theory/理论精要_v1.3_20261220.md',
    'theory/理论精要_v1.4_20261220.md',
    'theory/理论精要_v1.5_20261220.md',
    'theory/理论精要_v1.6_20261220.md',
    'theory/理论精要_v2.0_20261220.md',
    'theory/理论精要_v2.1_20261220.md',
    'theory/理论精要_v2.2_20261220.md',
    'theory/理论精要_v2.3_20261220.md',
    'theory/理论精要_v2.4_20261221.md',
    'theory/理论精要_v2.5_20261222.md',
    'theory/理论精要_v2.6_20261223.md',
    'theory/理论精要_v2.7_20261223.md',
    'theory/理论精要_v2.8_20261223.md',
    'theory/理论精要_v2.9_20261224.md',
    'theory/理论精要_v3.0_20261224.md',
    'theory/理论精要_v3.1_20261224.md',
    'theory/理论精要_v3.1.1_20261224.md',
    'theory/理论精要_v3.2_20261224.md',
    'theory/理论精要_v3.3_20261224.md',
    'theory/理论精要_v3.4_20261224.md',
    'theory/理论精要_v3.5_20261224.md',
    'theory/理论精要_v3.6_20261224.md',
    'theory/理论精要_v3.7_20261225.md',
    'reading/书目索引_v1.0_20261223.md',
    'docs/公开审阅与复现指南.md',
    'docs/全面检查核验记录_v1.2.2.md',
    'docs/研究方法与经验总结_v1.0_20261224.md',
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
    'research/v29/README.md',
    'research/v29/large_sample_daily.json',
    'research/v29/minute_bridge.json',
    'research/v29/mx_mcp_crosscheck.json',
    'research/v30/README.md',
    'research/v30/PREREGISTRATION_v1_6.md',
    'research/v30/AMENDMENT_01_20261221.md',
    'research/v30/shadow_v16_analyze.py',
    'research/v30/large_sample_v30.json',
    'research/v30/exit_geometry_v30.json',
    'research/v31/README.md',
    'research/v31/pressure_state_v31.json',
    'research/v32/README.md',
    'research/v32/state_dependence_v32.json',
    'research/v33/README.md',
    'research/v33/fundamental_split_v33.json',
    'research/v33/cb_stock_map.csv',
    'research/v34/README.md',
    'research/v34/fundamental_split_v34.json',
    'research/v34/cb_stock_map.csv',
    'research/v35/README.md',
    'research/v35/disagreement_anchor_v35.json',
    'research/v35/cb_stock_map.csv',
    'research/v36/README.md',
    'research/v36/anchor_elasticity_v36.json',
    'research/v37/README.md',
    'research/v37/etf_factor_v37.json',
    'research/v38/README.md',
    'research/v38/etf_universe_v38.json',
    'research/v39/README.md',
    'research/v39/limit_up_execution_v39.json',
    'research/v40/README.md',
    'research/v40/limit_up_state_v40.json',
    'research/v41/README.md',
    'research/v41/limit_up_seal_v41.json',
    'research/v42/README.md',
    'research/v42/limit_up_strength_v42.json',
    'research/v43/README.md',
    'research/v43/strategy_league_v43.json',
    'research/v44/README.md',
    'research/v44/low_risk_premium_v44.json',
    'research/v45/README.md',
    'research/v45/limit_up_path_v45.json',
    'lab/README.md',
    'lab/frontier_lab.py',
    'lab/threshold_curves.py',
    'lab/large_sample_v29.py',
    'lab/large_sample_v30.py',
    'lab/cb_minute_lib.py',
    'lab/exit_geometry_v30.py',
    'lab/pressure_state_v31.py',
    'lab/state_dependence_v32.py',
    'lab/fundamental_split_v33.py',
    'lab/fundamental_split_v34.py',
    'lab/disagreement_anchor_v35.py',
    'lab/anchor_elasticity_v36.py',
    'lab/etf_factor_v37.py',
    'lab/etf_universe_v38.py',
    'lab/limit_up_execution_v39.py',
    'lab/limit_up_state_v40.py',
    'lab/limit_up_seal_v41.py',
    'lab/limit_up_strength_v42.py',
    'lab/strategy_league_v43.py',
    'lab/strategy_edge_v44.py',
    'lab/limit_up_path_v45.py',
    'desk/theory_v1_tests.py', 'desk/theory_v1_1_tests.py', 'desk/theory_v1_2_tests.py',
    'desk/theory_v1_2_robustness.py',
    'paper/README.md', 'paper/main.tex', 'paper/build_tables.py',
    'paper/liquidity_role_anchor_theory.pdf', 'paper/generated/manifest.json',
    'paper/sections/frontmatter.tex',
    'paper/sections/01_introduction.tex', 'paper/sections/02_economics.tex',
    'paper/sections/02_background.tex',
    'paper/sections/03_theory.tex', 'paper/sections/04_data.tex',
    'paper/sections/05_early_evidence.tex', 'paper/sections/06_frontier_tests.tex',
    'paper/sections/07_threshold.tex', 'paper/sections/10_large_sample.tex',
    'paper/sections/11_exit_geometry.tex',
    'paper/sections/12_state_dependence.tex',
    'paper/sections/08_discussion.tex',
    'paper/sections/09_conclusion.tex', 'paper/sections/references.tex',
    'paper/sections/appendix.tex',
    'submission/README.md', 'submission/main.tex', 'submission/build_tables.py',
    'submission/liquidity_role_anchor_theory_article.pdf',
    'submission/generated/manifest.json',
    'submission/sections/00_front.tex', 'submission/sections/01_intro.tex',
    'submission/sections/02_literature.tex', 'submission/sections/03_theory.tex',
    'submission/sections/04_model.tex', 'submission/sections/05_data.tex',
    'submission/sections/06_evidence.tex', 'submission/sections/07_discussion.tex',
    'submission/sections/08_conclusion.tex', 'submission/sections/09_english.tex',
    'submission/sections/references.tex', 'submission/sections/appendix.tex',
]

TEXT_EXT = {'.md', '.txt', '.json', '.jsonl', '.py', '.cff', '.yml', '.yaml',
            '.tex', '.dat', '.bib', '.csv', 'VERSION'}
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
    # GitHub 数学语法：行内 $...$，块级 $$ 独立成行；跳过代码块与行内代码。
    in_fence = False
    fence = None
    display_markers = 0
    for line in text.splitlines():
        s = line.lstrip()
        if not in_fence and (s.startswith('```') or s.startswith('~~~')):
            in_fence = True
            fence = s[:3]
            continue
        if in_fence:
            if s.startswith(fence):
                in_fence = False
                fence = None
            continue
        if line.strip() == '$$':
            display_markers += 1
            continue
        clean = re.sub(r'`[^`]*`', '', line)
        if rel != 'research/v30/PREREGISTRATION_v1_6.md' and (
                '\\(' in clean or '\\)' in clean or '\\[' in clean or '\\]' in clean):
            errors.append('GitHub-incompatible LaTeX delimiter in ' + rel + ': ' + line.strip()[:80])
        if '$$' in clean:
            errors.append('display math $$ must be on its own line in ' + rel)
        if clean.count('$') % 2:
            errors.append('odd inline $ count in ' + rel + ': ' + line.strip()[:80])
    if display_markers % 2:
        errors.append('unbalanced display math $$ in ' + rel)
    for macro in ('\\operatorname', '\\DeclareMathOperator'):
        if macro in text:
            errors.append('GitHub-disallowed macro %s in %s' % (macro, rel))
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


BINARY_EXT = {'.pdf', '.png', '.jpg', '.jpeg', '.gif', '.zip', '.gz',
              '.parquet', '.xlsx', '.xls', '.docx', '.pptx', '.bin', '.woff2'}


def sha256_file(path, canonical_text=None):
    """Canonical LF-normalized SHA-256 for text; raw bytes for binary artifacts."""
    if canonical_text is None:
        canonical_text = os.path.splitext(path)[1].lower() not in BINARY_EXT
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk.replace(b'\r\n', b'\n') if canonical_text else chunk)
    return h.hexdigest()


def check_pdf(path, rel, errors):
    if not os.path.isfile(path):
        errors.append('missing PDF: ' + rel)
        return
    if os.path.getsize(path) < 50000:
        errors.append('%s is unexpectedly small' % rel)
    with open(path, 'rb') as f:
        if f.read(5) != b'%PDF-':
            errors.append('%s has invalid header' % rel)


def check_latex_tree(proj_rel, errors):
    """校验论文 LaTeX 目录：标签、引用、文献、\\input 与 main.tex 结构。"""
    proj_dir = os.path.join(ROOT, proj_rel)
    labels = set()
    refs = []
    cites = set()
    bibitems = set()
    tex_files = []
    for base, dirs, files in os.walk(proj_dir):
        dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__')]
        for fn in files:
            if fn.endswith('.tex'):
                tex_files.append(os.path.join(base, fn))
    for path in sorted(tex_files):
        rel = os.path.relpath(path, ROOT).replace(os.sep, '/')
        text = io.open(path, encoding='utf-8').read()
        for m in re.finditer(r'\\label\{([^}]+)\}', text):
            lab = m.group(1)
            if lab in labels:
                errors.append('duplicate LaTeX label %s in %s' % (lab, rel))
            labels.add(lab)
        refs.extend((m.group(1), rel) for m in
                    re.finditer(r'\\(?:ref|eqref|pageref|autoref)\{([^}]+)\}', text))
        for m in re.finditer(r'\\cite[a-zA-Z]*\{([^}]+)\}', text):
            for key in m.group(1).split(','):
                if key.strip():
                    cites.add(key.strip())
        for m in re.finditer(r'\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}', text):
            bibitems.add(m.group(1))
        for m in re.finditer(r'\\input\{([^}]+)\}', text):
            target = m.group(1).strip()
            base = target if os.path.splitext(target)[1] else target + '.tex'
            candidates = [
                os.path.join(os.path.dirname(path), base),
                os.path.join(proj_dir, base),
            ]
            if not any(os.path.isfile(c) for c in candidates):
                errors.append('missing LaTeX input %s in %s' % (target, rel))
    for ref, rel in refs:
        if ref not in labels:
            errors.append('undefined LaTeX reference %s in %s' % (ref, rel))
    for key in sorted(cites):
        if key not in bibitems:
            errors.append('missing bibliography item for cite key: ' + key)
    main_tex = os.path.join(proj_dir, 'main.tex')
    if os.path.isfile(main_tex):
        mt = io.open(main_tex, encoding='utf-8').read()
        for token in ('\\begin{document}', '\\end{document}'):
            if token not in mt:
                errors.append(proj_rel + '/main.tex missing ' + token)


def check_paper(errors):
    """校验长稿论文产物：manifest 哈希、生成文件清单、PDF 与 LaTeX 引用闭包。"""
    paper_dir = os.path.join(ROOT, 'paper')
    gen_dir = os.path.join(paper_dir, 'generated')
    manifest_path = os.path.join(gen_dir, 'manifest.json')
    if not os.path.isfile(manifest_path):
        errors.append('missing paper manifest')
        return
    try:
        manifest = json.loads(io.open(manifest_path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid paper manifest JSON: %s' % exc)
        return
    for section in ('sources_sha256', 'outputs_sha256'):
        entries = manifest.get(section)
        if not isinstance(entries, dict) or not entries:
            errors.append('paper manifest missing section ' + section)
            continue
        for rel, expected in sorted(entries.items()):
            path = os.path.join(ROOT, rel.replace('/', os.sep))
            if not os.path.isfile(path):
                errors.append('paper manifest missing input/output: ' + rel)
            elif sha256_file(path) != expected:
                errors.append('paper manifest hash mismatch: ' + rel)
    outputs = manifest.get('outputs_sha256', {})
    if os.path.isdir(gen_dir):
        actual = sorted('paper/generated/' + f for f in os.listdir(gen_dir)
                        if f != 'manifest.json' and not f.startswith('.'))
        if sorted(outputs.keys()) != actual:
            errors.append('paper generated file list differs from manifest')
    check_pdf(os.path.join(paper_dir, 'liquidity_role_anchor_theory.pdf'),
              'paper/liquidity_role_anchor_theory.pdf', errors)
    check_latex_tree('paper', errors)


def check_submission(errors):
    """校验独立投稿稿：生成表清单、PDF 哈希/大小与文档一致、LaTeX 引用闭包。"""
    sub_dir = os.path.join(ROOT, 'submission')
    gen_dir = os.path.join(sub_dir, 'generated')
    manifest_path = os.path.join(gen_dir, 'manifest.json')
    if not os.path.isfile(manifest_path):
        errors.append('missing submission manifest')
        return
    try:
        manifest = json.loads(io.open(manifest_path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid submission manifest JSON: %s' % exc)
        return
    expected_names = ['tab_threshold.tex', 'tab_large_sample.tex', 'tab_stress.tex',
                      'tab_mechanism.tex', 'stress_quintiles.dat']
    if not isinstance(manifest, dict) or not manifest:
        errors.append('submission manifest is empty')
    else:
        for name in expected_names:
            if name not in manifest:
                errors.append('submission manifest missing ' + name)
            path = os.path.join(gen_dir, name)
            if not os.path.isfile(path) or os.path.getsize(path) == 0:
                errors.append('submission generated file missing or empty: ' + name)
    if os.path.isdir(gen_dir):
        actual = sorted(f for f in os.listdir(gen_dir)
                        if f != 'manifest.json' and not f.startswith('.'))
        if sorted(manifest.keys() if isinstance(manifest, dict) else []) != actual:
            errors.append('submission generated file list differs from manifest')
    pdf_rel = 'submission/liquidity_role_anchor_theory_article.pdf'
    pdf = os.path.join(ROOT, pdf_rel)
    check_pdf(pdf, pdf_rel, errors)
    if os.path.isfile(pdf):
        digest = sha256_file(pdf)
        size = os.path.getsize(pdf)
        for doc in ('submission/README.md', 'README.md'):
            text = io.open(os.path.join(ROOT, doc), encoding='utf-8').read()
            if digest.upper() not in text.upper():
                errors.append('%s missing current submission PDF SHA-256 %s' % (doc, digest.upper()))
            if ('{:,}'.format(size) not in text) and (str(size) not in text):
                errors.append('%s missing current submission PDF size %d' % (doc, size))
    check_latex_tree('submission', errors)


def check_v33(errors):
    """校验 v33 H25 代理检验 JSON 的关键统计量与文档引用一致。"""
    path = os.path.join(ROOT, 'research', 'v33', 'fundamental_split_v33.json')
    if not os.path.isfile(path):
        return
    try:
        obj = json.loads(io.open(path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid v33 JSON: %s' % exc)
        return
    if obj.get('version') != 'v33.0':
        errors.append('v33 JSON version mismatch')
    sp = obj.get('sample_profile', {})
    expected_sample = {'cb_daily_rows': 423983, 'cb_bonds': 558, 'mapped_stocks': 529,
                       'band_rows': 50065, 'band_days': 1873, 'fm_rows': 48013, 'fm_days': 1428}
    for key, val in expected_sample.items():
        if sp.get(key) != val:
            errors.append('v33 sample %s=%r expected %r' % (key, sp.get(key), val))
    if abs(sp.get('corr_A_u', 0.0) - (-0.3928)) > 1e-4:
        errors.append('v33 corr_A_u mismatch')
    fm = obj.get('fm_models', {})
    try:
        raw_a = fm['M1_raw']['A']['mean']
        controlled_a = fm['M2_control_u']['A']['mean']
        u_coef = fm['M2_control_u']['u']['mean']
        shift = obj['h25_beta_shift']
        if abs(raw_a - 0.130879) > 1e-5:
            errors.append('v33 raw A coefficient mismatch')
        if abs(controlled_a - 0.299621) > 1e-5:
            errors.append('v33 controlled A coefficient mismatch')
        if abs(u_coef - 0.160345) > 1e-5:
            errors.append('v33 u coefficient mismatch')
        if abs(shift['change_controlled_minus_raw'] - (controlled_a - raw_a)) > 1e-5:
            errors.append('v33 beta shift identity mismatch')
        if abs(shift['nw_t'] - 5.12) > 1e-6:
            errors.append('v33 beta shift NW t mismatch')
        q = obj['quintile_differences']['Q0_minus_Q4']
        if abs(q['top5_gross_diff_pct'] - (-0.2779)) > 1e-6 or abs(q['excess_diff_pct'] - 0.0237) > 1e-6:
            errors.append('v33 quintile difference mismatch')
    except (KeyError, TypeError) as exc:
        errors.append('v33 JSON missing field: %s' % exc)
    docs = ['README.md', 'research/v33/README.md',
            'theory/流动性角色与锚定价差理论_v2.2_20261220.md',
            'theory/理论精要_v2.2_20261220.md']
    for rel in docs:
        p = os.path.join(ROOT, rel.replace('/', os.sep))
        if not os.path.isfile(p):
            continue
        text = io.open(p, encoding='utf-8').read()
        for token in ('0.2996', '-0.2779'):
            if token not in text:
                errors.append('%s missing v33 key figure %s' % (rel, token))
    map_path = os.path.join(ROOT, 'research', 'v33', 'cb_stock_map.csv')
    if os.path.isfile(map_path):
        rows = [ln for ln in io.open(map_path, encoding='utf-8').read().splitlines() if ln.strip()]
        if len(rows) != 559:
            errors.append('v33 cb_stock_map.csv rows=%d expected 559' % len(rows))


def check_v34(errors):
    """校验 v34 全样本复核 JSON 的关键统计量与 v2.3 文档引用一致。"""
    path = os.path.join(ROOT, 'research', 'v34', 'fundamental_split_v34.json')
    if not os.path.isfile(path):
        return
    try:
        obj = json.loads(io.open(path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid v34 JSON: %s' % exc)
        return
    if obj.get('version') != 'v34.0':
        errors.append('v34 JSON version mismatch')
    if obj.get('generated_for') != 'theory v2.3.0':
        errors.append('v34 JSON generated_for mismatch')
    sp = obj.get('sample_profile', {})
    expected_sample = {'cb_daily_rows': 746436, 'cb_bonds': 985, 'mapped_stocks': 900,
                       'band_rows': 88635, 'band_days': 1920, 'fm_rows': 87406, 'fm_days': 1696}
    for key, val in expected_sample.items():
        if sp.get(key) != val:
            errors.append('v34 sample %s=%r expected %r' % (key, sp.get(key), val))
    if abs(sp.get('corr_A_u', 0.0) - (-0.3856)) > 1e-4:
        errors.append('v34 corr_A_u mismatch')
    fm = obj.get('fm_models', {})
    try:
        raw_a = fm['M1_raw']['A']['mean']
        controlled_a = fm['M2_control_u']['A']['mean']
        u_coef = fm['M2_control_u']['u']['mean']
        shift = obj['h25_beta_shift']
        if abs(raw_a - 0.041837) > 1e-5:
            errors.append('v34 raw A coefficient mismatch')
        if abs(controlled_a - 0.206762) > 1e-5:
            errors.append('v34 controlled A coefficient mismatch')
        if abs(u_coef - 0.151739) > 1e-5:
            errors.append('v34 u coefficient mismatch')
        if abs(shift['change_controlled_minus_raw'] - 0.164925) > 1e-5:
            errors.append('v34 beta shift mismatch')
        if abs(shift['nw_t'] - 9.21) > 1e-6:
            errors.append('v34 beta shift NW t mismatch')
        if shift.get('years_controlled_gt_raw') != '8/8':
            errors.append('v34 years_controlled_gt_raw mismatch')
        d = obj['quintile_differences']
        if abs(d['Q0_minus_Q4']['top5_gross_diff_pct'] - (-0.2931)) > 1e-6:
            errors.append('v34 Q0-Q4 gross diff mismatch')
        if abs(d['Q0_minus_Q4']['excess_diff_pct'] - 0.0434) > 1e-6:
            errors.append('v34 Q0-Q4 excess diff mismatch')
        if abs(d['Q0_minus_Q2']['excess_diff_pct'] - (-0.0379)) > 1e-6:
            errors.append('v34 Q0-Q2 excess diff mismatch')
        if abs(d['Q2_minus_Q4']['excess_diff_pct'] - 0.0813) > 1e-6:
            errors.append('v34 Q2-Q4 excess diff mismatch')
    except (KeyError, TypeError) as exc:
        errors.append('v34 JSON missing field: %s' % exc)
    docs = ['README.md', 'research/v34/README.md',
            'theory/流动性角色与锚定价差理论_v2.3_20261220.md',
            'theory/理论精要_v2.3_20261220.md']
    for rel in docs:
        p = os.path.join(ROOT, rel.replace('/', os.sep))
        if not os.path.isfile(p):
            continue
        text = io.open(p, encoding='utf-8').read().replace(u'\u2212', '-').replace(u'\uff0d', '-')
        for token in ('0.2068', '-0.2931', '8/8'):
            if token not in text:
                errors.append('%s missing v34 key figure %s' % (rel, token))
    map_path = os.path.join(ROOT, 'research', 'v34', 'cb_stock_map.csv')
    if os.path.isfile(map_path):
        rows = [ln for ln in io.open(map_path, encoding='utf-8').read().splitlines() if ln.strip()]
        if len(rows) != 986:
            errors.append('v34 cb_stock_map.csv rows=%d expected 986' % len(rows))
        if len(set(r.split(',')[0] for r in rows[1:])) != 985:
            errors.append('v34 cb_stock_map.csv unique cb codes mismatch')


def check_v35(errors):
    """校验 v35 分歧锚全样本检验 JSON 的关键统计量与 v2.4 文档引用一致。"""
    path = os.path.join(ROOT, 'research', 'v35', 'disagreement_anchor_v35.json')
    if not os.path.isfile(path):
        return
    try:
        obj = json.loads(io.open(path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid v35 JSON: %s' % exc)
        return
    if obj.get('version') != 'v35.0':
        errors.append('v35 JSON version mismatch')
    if obj.get('generated_for') != 'theory v2.4.0':
        errors.append('v35 JSON generated_for mismatch')
    sp = obj.get('sample_profile', {})
    expected_sample = {'cb_daily_rows': 746436, 'cb_bonds': 985, 'mapped_stocks': 900,
                       'band_rows': 88635, 'band_days': 1920, 'fm_rows': 87406, 'fm_days': 1696}
    for key, val in expected_sample.items():
        if sp.get(key) != val:
            errors.append('v35 sample %s=%r expected %r' % (key, sp.get(key), val))
    for key, val in (('mean_absD_pct', 0.7987), ('corr_A_D', 0.0496), ('corr_u_D', 0.9024)):
        if abs(sp.get(key, 0.0) - val) > 1e-4:
            errors.append('v35 sample %s mismatch' % key)
    fm = obj.get('fm_models', {})
    try:
        m6, m7, m8 = fm['M6_A_absD'], fm['M7_A_absD_characteristics'], fm['M8_A_u_absD_characteristics']
        if abs(m6['A']['mean'] - 0.1808) > 1e-4 or abs(m6['A']['nw_t'] - 4.06) > 1e-2:
            errors.append('v35 M6 A mismatch')
        if abs(m6['absD']['mean'] - (-0.1552)) > 1e-4 or abs(m6['absD']['nw_t'] - (-8.18)) > 1e-2:
            errors.append('v35 M6 absD mismatch')
        if abs(m6['r2_mean'] - 0.1394) > 1e-4:
            errors.append('v35 M6 R2 mismatch')
        if abs(m7['absD']['mean'] - (-0.1451)) > 1e-4 or abs(m7['absD']['nw_t'] - (-7.28)) > 1e-2:
            errors.append('v35 M7 absD mismatch')
        if abs(m8['absD']['mean'] - (-0.2628)) > 1e-4 or abs(m8['r2_mean'] - 0.4024) > 1e-4:
            errors.append('v35 M8 absD/R2 mismatch')
        if abs(fm['M9_A_absD_interaction_characteristics']['AD']['nw_t'] - (-1.53)) > 1e-2:
            errors.append('v35 M9 interaction mismatch')
        u2 = fm['M10_A_u_quadratic'].get('u2')
        if u2 is None or abs(u2['mean'] - (-0.0366)) > 1e-4 or abs(u2['nw_t'] - (-2.84)) > 1e-2:
            errors.append('v35 M10 u2 mismatch')
        q4 = obj['absD_quintile_top5']['Q4']
        if abs(q4['top_gross_pct'] - (-0.0073)) > 1e-4 or abs(q4['excess_pct'] - 0.0226) > 1e-4:
            errors.append('v35 Q4 top5 mismatch')
        d = obj['absD_quintile_differences']['Q4_minus_Q0']
        if abs(d['top_gross_diff_pct'] - (-0.2941)) > 1e-4 or abs(d['top_gross_nw_t'] - (-6.97)) > 1e-2:
            errors.append('v35 Q4-Q0 gross diff mismatch')
        if abs(d['excess_diff_pct'] - (-0.0472)) > 1e-4 or abs(d['excess_nw_t'] - (-2.03)) > 1e-2:
            errors.append('v35 Q4-Q0 excess diff mismatch')
        topn = obj['absD_quintile_topn']
        for nkey, val in (('top3', 0.0077), ('top5', 0.0226), ('top10', 0.0181)):
            if abs(topn[nkey]['Q4']['excess_pct'] - val) > 1e-4:
                errors.append('v35 Q4 %s excess mismatch' % nkey)
        slopes = obj['within_absD_quintile_A_slope']
        for q, val in (('Q0', 0.0557), ('Q1', 0.2304), ('Q2', 0.4460), ('Q3', 0.3685), ('Q4', -0.0308)):
            if abs(slopes[q]['slope'] - val) > 1e-4:
                errors.append('v35 within %s A slope mismatch' % q)
        if abs(slopes['Q2']['nw_t'] - 3.27) > 1e-2 or abs(slopes['Q3']['nw_t'] - 3.33) > 1e-2:
            errors.append('v35 within Q2/Q3 NW t mismatch')
        if abs(slopes['Q4']['nw_t'] - (-0.46)) > 1e-2:
            errors.append('v35 within Q4 NW t mismatch')
        yearly = obj['by_year']
        neg = sum(1 for y in yearly.values() if y.get('gross_Q4_minus_Q0_pct', 1) < 0)
        if neg != 8:
            errors.append('v35 yearly gross Q4-Q0 negative years=%d expected 8' % neg)
    except (KeyError, TypeError) as exc:
        errors.append('v35 JSON missing field: %s' % exc)
    docs = ['README.md', 'research/v35/README.md',
            'theory/流动性角色与锚定价差理论_v2.4_20261221.md',
            'theory/理论精要_v2.4_20261221.md']
    for rel in docs:
        p = os.path.join(ROOT, rel.replace('/', os.sep))
        if not os.path.isfile(p):
            continue
        text = io.open(p, encoding='utf-8').read().replace(u'\u2212', '-').replace(u'\uff0d', '-')
        for token in ('-0.1552', '-0.2941', '0.0226'):
            if token not in text:
                errors.append('%s missing v35 key figure %s' % (rel, token))
    map_path = os.path.join(ROOT, 'research', 'v35', 'cb_stock_map.csv')
    if os.path.isfile(map_path):
        rows = [ln for ln in io.open(map_path, encoding='utf-8').read().splitlines() if ln.strip()]
        if len(rows) != 986:
            errors.append('v35 cb_stock_map.csv rows=%d expected 986' % len(rows))
        if len(set(r.split(',')[0] for r in rows[1:])) != 985:
            errors.append('v35 cb_stock_map.csv unique cb codes mismatch')


def check_v27(errors):
    """校验 v2.7 投资思想综合：版本、核心主题、书目索引与 README 入口一致。"""
    path = os.path.join(ROOT, 'theory', '投资思想综合与市场认识论_v2.7_20261223.md')
    if not os.path.isfile(path):
        errors.append('missing v2.7 synthesis document')
        return
    doc = io.open(path, encoding='utf-8').read()
    for token in ('v2.7.0', '71 个 PDF', '64 部著作', '安全边际', '游资',
                  'H31b', '不新增命题'):
        if token not in doc:
            errors.append('v2.7 synthesis missing token: %s' % token)
    brief = io.open(os.path.join(ROOT, 'theory', '理论精要_v2.7_20261223.md'), encoding='utf-8').read()
    for token in ('七条主线', '研究检查表', '不新增命题'):
        if token not in brief:
            errors.append('v2.7 brief missing token: %s' % token)
    index = io.open(os.path.join(ROOT, 'reading', '书目索引_v1.0_20261223.md'), encoding='utf-8').read()
    for token in ('71 个 PDF', '64 部著作', '重复文件对照'):
        if token not in index:
            errors.append('reading index missing token: %s' % token)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v2.7', '理论精要_v2.7_20261223.md',
                  '投资思想综合与市场认识论_v2.7_20261223.md',
                  '书目索引_v1.0_20261223.md'):
        if token not in readme:
            errors.append('README missing v2.7 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v2.7.0', '理论精要_v2.7_20261223.md',
                  '投资思想综合与市场认识论_v2.7_20261223.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v2.7 token: %s' % token)


def check_v28(errors):
    """校验 v2.8 阅读综合附录与 v37 ETF 实验：文档、关键词、JSON 数值与入口一致。"""
    doc_path = os.path.join(ROOT, 'theory', '投资思想综合与市场认识论_v2.8_20261223.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v2.8 synthesis document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v2.8.4', '16 只 ETF', '1,805', '1,782', 'TREND_RP', '51.2%',
                  '次日开盘', '不新增命题'):
        if token not in doc:
            errors.append('v2.8 synthesis missing token: %s' % token)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v2.8_20261223.md')
    if os.path.isfile(brief_path):
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v37 初步检验', '16 只 ETF', '51.2%', '次日开盘', '不构成投资建议'):
            if token not in brief:
                errors.append('v2.8 brief missing token: %s' % token)
    else:
        errors.append('missing v2.8 brief')
    r37_path = os.path.join(ROOT, 'research', 'v37', 'README.md')
    if os.path.isfile(r37_path):
        r37 = io.open(r37_path, encoding='utf-8').read()
        for token in ('v37', '1,805', '1,782', '10.03%', '51.2%', '次日开盘', '幸存者偏差'):
            if token not in r37:
                errors.append('v37 README missing token: %s' % token)
    else:
        errors.append('missing v37 README')
    j_path = os.path.join(ROOT, 'research', 'v37', 'etf_factor_v37.json')
    if not os.path.isfile(j_path):
        errors.append('missing v37 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v37.0':
                errors.append('v37 JSON version mismatch')
            sample = obj.get('sample', {})
            if sample.get('n_days') != 1805 or sample.get('n_assets') != 16:
                errors.append('v37 sample metadata mismatch')
            sts = obj.get('strategies', {})
            if len(sts) != 10:
                errors.append('v37 strategies count=%d expected 10' % len(sts))
            trp = sts.get('TREND_RP', {})
            if abs(trp.get('cagr', 0) - 0.1003) > 1e-4 or abs(trp.get('sharpe', 0) - 1.1691) > 1e-3:
                errors.append('v37 TREND_RP metrics mismatch')
            top = trp.get('avg_weights', {}).get('avg_weights_top', [])
            if not top or top[0].get('code') != '511260' or abs(top[0].get('avg_weight', 0) - 0.5123) > 1e-4:
                errors.append('v37 TREND_RP avg weight mismatch')
            cs = obj.get('cost_sensitivity', {}).get('TREND_RP', {})
            if len(cs) != 4:
                errors.append('v37 TREND_RP cost sensitivity count mismatch')
            es = obj.get('execution_sensitivity', {})
            if len(es) != 10:
                errors.append('v37 execution sensitivity count=%d expected 10' % len(es))
            op = es.get('TREND_RP', {}).get('next_open', {})
            if abs(op.get('cagr', 0) - 0.095739) > 1e-4 or abs(op.get('sharpe', 0) - 1.1268) > 1e-3:
                errors.append('v37 TREND_RP next-open metrics mismatch')
        except Exception as exc:
            errors.append('v37 JSON check failed: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v2.8.4', '理论精要_v2.8_20261223.md',
                  '投资思想综合与市场认识论_v2.8_20261223.md', 'v37'):
        if token not in readme:
            errors.append('README missing v2.8 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v2.8.4', '理论精要_v2.8_20261223.md',
                  '投资思想综合与市场认识论_v2.8_20261223.md', 'research/v37'):
        if token not in theory_index:
            errors.append('theory/README.md missing v2.8 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    if 'etf_factor_v37.py' not in lab_readme:
        errors.append('lab/README.md missing etf_factor_v37.py')


def check_v26(errors):
    """校验 v2.6 统一表述：版本、关键定义、符号校正与 README 入口一致。"""
    if not os.path.isfile(os.path.join(ROOT, 'theory', '流动性角色与锚定价差理论_v2.6_20261223.md')):
        errors.append('missing v2.6 theory document')
        return
    doc = io.open(os.path.join(ROOT, 'theory', '流动性角色与锚定价差理论_v2.6_20261223.md'), encoding='utf-8').read()
    for token in ('v2.6.0', '1+d=(1+h)(1+u)', 'R_\\tau=R_c+B_\\tau',
                  'a=-g_C', 's=g_S', 'h=a/(1-a)', 'D-D^\\ast=(1-\\lambda)s',
                  '低开不是折价', '收盘回测不是可执行收益'):
        if token not in doc:
            errors.append('v2.6 theory document missing token: %s' % token)
    brief = io.open(os.path.join(ROOT, 'theory', '理论精要_v2.6_20261223.md'), encoding='utf-8').read()
    for token in ('1+d=(1+h)(1+u)', 'R_\\tau=R_c+B_\\tau', 'H31b', '不修改生产参数'):
        if token not in brief:
            errors.append('v2.6 brief missing token: %s' % token)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v2.6.0', '理论精要_v2.6_20261223.md', '流动性角色与锚定价差理论_v2.6_20261223.md',
                  '低开不是折价', '收盘回测不是可执行收益'):
        if token not in readme:
            errors.append('README missing v2.6 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v2.6.0', '理论精要_v2.6_20261223.md', '流动性角色与锚定价差理论_v2.6_20261223.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v2.6 token: %s' % token)


def check_v36(errors):
    """校验 v36 锚定弹性异质性 JSON 的关键统计量与 v2.5 文档引用一致。"""
    path = os.path.join(ROOT, 'research', 'v36', 'anchor_elasticity_v36.json')
    if not os.path.isfile(path):
        return
    try:
        obj = json.loads(io.open(path, encoding='utf-8').read())
    except Exception as exc:
        errors.append('invalid v36 JSON: %s' % exc)
        return
    if obj.get('version') != 'v36.0':
        errors.append('v36 JSON version mismatch')
    if obj.get('generated_for') != 'theory v2.5.0':
        errors.append('v36 JSON generated_for mismatch')
    sp = obj.get('sample_profile', {})
    expected_sample = {'cb_daily_rows': 746436, 'cb_bonds': 985, 'mapped_stocks': 900,
                       'band_rows_u_filter': 88635, 'band_rows_with_lambda': 84086,
                       'fm_rows': 82758, 'fm_days': 1654,
                       'start': '2019-03-05', 'end': '2026-12-17'}
    for key, val in expected_sample.items():
        if sp.get(key) != val:
            errors.append('v36 sample %s=%r expected %r' % (key, sp.get(key), val))
    if abs(sp.get('lambda_coverage_pct', 0.0) - 94.87) > 5e-2:
        errors.append('v36 lambda_coverage_pct mismatch')
    try:
        pp = obj['price_proxy_models']
        p1 = pp['P1_A_u_price']['upc']
        p2 = pp['P2_A_u_price_controls']['upc']
        if abs(p1['mean'] - 0.0456) > 5e-4 or abs(p1['nw_t'] - 4.37) > 2e-2:
            errors.append('v36 P1 upc mismatch')
        if abs(p2['mean'] - 0.0776) > 5e-4 or abs(p2['nw_t'] - 4.06) > 2e-2:
            errors.append('v36 P2 upc mismatch')
        if abs(pp['P1_A_u_price']['r2_mean'] - 0.3238) > 5e-4:
            errors.append('v36 P1 R2 mismatch')
        if abs(pp['P2_A_u_price_controls']['r2_mean'] - 0.4559) > 5e-4:
            errors.append('v36 P2 R2 mismatch')
        pq = obj['price_quintile_models']
        if abs(pq['Q0']['A_u']['u']['mean'] - 0.1020) > 1e-3:
            errors.append('v36 price Q0 u slope mismatch')
        if abs(pq['Q4']['A_u']['u']['mean'] - 0.2690) > 1e-3:
            errors.append('v36 price Q4 u slope mismatch')
        if abs(pq['Q4']['A_u']['u']['nw_t'] - 5.89) > 2e-2:
            errors.append('v36 price Q4 u NW t mismatch')
        if abs(pq['Q0']['A_B']['B']['mean'] - (-0.1040)) > 1e-3:
            errors.append('v36 price Q0 B slope mismatch')
        if abs(pq['Q4']['A_B']['B']['mean'] - (-0.2620)) > 1e-3:
            errors.append('v36 price Q4 B slope mismatch')
        if abs(pq['Q4']['A_B']['B']['nw_t'] - (-3.53)) > 2e-2:
            errors.append('v36 price Q4 B NW t mismatch')
        t2 = obj['two_by_two_price_B']
        if abs(t2['HighPrice_HighB']['excess_pct'] - 0.0185) > 5e-4:
            errors.append('v36 price 2x2 HighPrice_HighB excess mismatch')
        if abs(t2['HighPrice_HighB']['excess_nw_t'] - 0.61) > 2e-2:
            errors.append('v36 price 2x2 HighPrice_HighB NW t mismatch')
        if abs(t2['DiD_HighPrice_minus_LowPrice']['excess_diff_pct'] - (-0.0961)) > 5e-4:
            errors.append('v36 price 2x2 DiD mismatch')
        if abs(t2['DiD_HighPrice_minus_LowPrice']['nw_t'] - (-2.46)) > 2e-2:
            errors.append('v36 price 2x2 DiD NW t mismatch')
        fm = obj['fm_models']
        m2 = fm['M2_anchor_loading']['uxlam']
        m3 = fm['M3_anchor_loading_plain_controls']['uxlam']
        m5 = fm['M5_raw_B_inter']['Bxlam']
        m5b = fm['M5b_raw_B_inter_controls']['Bxlam']
        if abs(m2['mean'] - 0.3353) > 5e-4 or abs(m2['nw_t'] - 3.27) > 2e-2:
            errors.append('v36 M2 uxlam mismatch')
        if abs(m3['mean'] - 0.4551) > 5e-4 or abs(m3['nw_t'] - 2.00) > 2e-2:
            errors.append('v36 M3a uxlam mismatch')
        if abs(m5['mean'] - (-0.4227)) > 5e-4 or abs(m5['nw_t'] - (-2.53)) > 2e-2:
            errors.append('v36 M5 Bxlam mismatch')
        if abs(m5b['mean'] - (-0.5569)) > 5e-4 or abs(m5b['nw_t'] - (-2.41)) > 2e-2:
            errors.append('v36 M5b Bxlam mismatch')
        tb = obj['two_by_two_lambda_B']['DiD_HighLam_minus_LowLam']
        if abs(tb['excess_diff_pct'] - (-0.0935)) > 5e-4 or abs(tb['nw_t'] - (-2.24)) > 2e-2:
            errors.append('v36 lambda 2x2 DiD mismatch')
        h31 = obj['h31_summary']
        rb = h31['raw_B_vs_eff_B_r2']
        if abs(rb['r2_diff_b_minus_a_pct'] - 0.3481) > 5e-4 or abs(rb['r2_diff_nw_t'] - 2.10) > 2e-2:
            errors.append('v36 raw B vs Beff R2 difference mismatch')
        rob = obj['robustness_beta120']
        if rob['sample']['fm_rows'] != 77878 or rob['sample']['fm_days'] != 1625:
            errors.append('v36 beta120 sample mismatch')
        rfm = rob['fm_models']
        r_m3 = rfm['M3_anchor_loading_plain_controls']['uxlam']
        r_m5b = rfm['M5b_raw_B_inter_controls']['Bxlam']
        r_did = rob['two_by_two_lambda_B']['DiD_HighLam_minus_LowLam']
        if abs(r_m3['mean'] - (-0.8827)) > 5e-4 or abs(r_m3['nw_t'] - (-1.07)) > 2e-2:
            errors.append('v36 beta120 M3a uxlam mismatch')
        if abs(r_m5b['mean'] - 2.0112) > 5e-4 or abs(r_m5b['nw_t'] - 1.19) > 2e-2:
            errors.append('v36 beta120 M5b Bxlam mismatch')
        if abs(r_did['excess_diff_pct'] - (-0.0124)) > 5e-4 or abs(r_did['nw_t'] - (-0.32)) > 2e-2:
            errors.append('v36 beta120 DiD mismatch')
        py = obj['price_by_year']
        pos_upc = sum(1 for y in py.values() if y.get('upc', -1) > 0)
        neg_did = sum(1 for y in py.values() if y.get('DiD', {}).get('excess_diff_pct', 1) < 0)
        if pos_upc != 7 or neg_did != 5:
            errors.append('v36 price by-year direction counts=%d/%d expected 7/5' % (pos_upc, neg_did))
    except (KeyError, TypeError) as exc:
        errors.append('v36 JSON missing field: %s' % exc)
    docs = ['README.md', 'research/v36/README.md',
            'theory/流动性角色与锚定价差理论_v2.5_20261222.md',
            'theory/理论精要_v2.5_20261222.md']
    for rel in docs:
        p = os.path.join(ROOT, rel.replace('/', os.sep))
        if not os.path.isfile(p):
            continue
        text = io.open(p, encoding='utf-8').read().replace(u'\u2212', '-').replace(u'\uff0d', '-')
        for token in ('0.0456', '-0.4227', '-0.0961', '0.0185', '0.269'):
            if token not in text:
                errors.append('%s missing v36 key figure %s' % (rel, token))


def check_v30(errors):
    """校验 v3.0 风险预算理论、v38 宽基 ETF 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '流动性角色与锚定价差理论_v3.0_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.0 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.0.0', '命题 28（逆波动率的类别漂移，C 级）',
                  '命题 29（两层风险预算的夏普聚合，C 级）',
                  '命题 30（逆波动率权重的自由度偏差，C 级）',
                  'S_p=\\sum_C \\sqrt{b_C}\\,S_C', 'H35', 'H36', 'H37',
                  '预算审计', '不授权修改生产参数', '80.8%', '8.80%', '3.46%'):
        if token not in doc:
            errors.append('v3.0 theory document missing token: %s' % token)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.0_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.0 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('命题 28', '命题 29', '命题 30', '预算审计', 'H35', 'H36', 'H37',
                      '8.80%', '3.46%', '80.8%'):
            if token not in brief:
                errors.append('v3.0 brief missing token: %s' % token)
    r38_path = os.path.join(ROOT, 'research', 'v38', 'README.md')
    if not os.path.isfile(r38_path):
        errors.append('missing v38 README')
    else:
        r38 = io.open(r38_path, encoding='utf-8').read()
        for token in ('v38', '178 只 ETF', '1,782', '3.46%', '8.80%', '80.8%',
                      'CLASSEQ', '幸存者偏差', '5% 日均成交额', 'B 级探索'):
            if token not in r38:
                errors.append('v38 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v38', 'etf_universe_v38.json')
    if not os.path.isfile(j_path):
        errors.append('missing v38 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v38.0':
                errors.append('v38 JSON version mismatch')
            sample = obj.get('sample', {})
            if sample.get('files') != 178 or sample.get('n_days') != 1782:
                errors.append('v38 sample files/n_days mismatch')
            if sample.get('survivors') != 143 or sample.get('delisted_total') != 35:
                errors.append('v38 sample survivors/delisted mismatch')
            if sample.get('delisted_after_2019') != 19:
                errors.append('v38 delisted_after_2019 mismatch')
            b = obj['variants']['broad_all_20m']['strategies']
            checks = [
                ('TREND_RP', 'cagr', 0.034586, 1e-4),
                ('TREND_RP', 'sharpe', 0.9772, 1e-3),
                ('TREND_RP', 'max_drawdown', -0.042952, 1e-3),
                ('TREND_RP_CLASSEQ', 'cagr', 0.088024, 1e-4),
                ('TREND_RP_CLASSEQ', 'sharpe', 0.8874, 1e-3),
                ('TREND_RP_CLASSEQ', 'max_drawdown', -0.144776, 1e-3),
                ('TREND_RP_CAP', 'cagr', 0.069241, 1e-4),
                ('TREND_RP_CLASS50', 'cagr', 0.061125, 1e-4),
                ('MOM3', 'cagr', -0.006468, 1e-4),
                ('MOM3', 'max_drawdown', -0.640274, 1e-3),
            ]
            for st, key, want, tol in checks:
                got = b.get(st, {}).get(key)
                if got is None or abs(got - want) > tol:
                    errors.append('v38 %s %s mismatch: %r vs %r' % (st, key, got, want))
            trp = b['TREND_RP']['avg_weights']
            for k, want in (('bond', 0.8083), ('gold_commodity', 0.0307),
                            ('overseas', 0.0239), ('domestic_equity', 0.1371)):
                if abs(trp.get('avg_class', {}).get(k, -1) - want) > 1e-4:
                    errors.append('v38 TREND_RP avg_class %s mismatch' % k)
            for k, want in (('bond', 4.38), ('gold_commodity', 3.52),
                            ('overseas', 4.43), ('domestic_equity', 26.13)):
                if abs(trp.get('avg_active_class', {}).get(k, -1) - want) > 1e-2:
                    errors.append('v38 TREND_RP avg_active_class %s mismatch' % k)
            v37trp = obj['variants']['v37_16']['strategies']['TREND_RP']
            if abs(v37trp.get('cagr', 0) - 0.095739) > 1e-4:
                errors.append('v38 v37_16 TREND_RP cagr mismatch')
            boot = obj['variants']['broad_all_20m']['bootstrap']
            if abs(boot['TREND_RP-EW']['diff'] - 0.847) > 1e-3:
                errors.append('v38 bootstrap TREND_RP-EW mismatch')
            if abs(boot['TREND_RP_CLASSEQ-TREND_RP']['diff'] - (-0.2957)) > 1e-3:
                errors.append('v38 bootstrap CLASSEQ-TREND_RP mismatch')
        except (KeyError, TypeError) as exc:
            errors.append('v38 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.0.0', '理论精要_v3.0_20261224.md',
                  '流动性角色与锚定价差理论_v3.0_20261224.md',
                  'research/v38/README.md', 'v2.9.0', 'v2.8.4', 'v37'):
        if token not in readme:
            errors.append('README missing v3.0 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.0.0', '理论精要_v3.0_20261224.md',
                  '流动性角色与锚定价差理论_v3.0_20261224.md',
                  'v2.9.0', 'research/v38'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.0 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v38/', 'etf_universe_v38', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.0 token: %s' % token)


def check_v31(errors):
    """校验 v3.1 注意力溢价与 T+1 执行边界、v39 涨停接力结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '注意力溢价与T+1执行边界_v3.1_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.1 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.1.0', '命题 31（收盘信号的可执行收益分解，C 级）',
                  '1+R^{cc}_{t+1}=(1+G_{t+1})(1+R^{oc}_{t+1})',
                  'H38', 'H39', 'H40', '2.01%', '2.38%', '-0.32%',
                  '-0.49%', '-0.69%', 'T+1'):
        if token not in doc:
            errors.append('v3.1 theory document missing token: %s' % token)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.1_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.1 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('命题 31', 'H38', 'H39', 'H40', '2.01%', '-0.49%', '-0.69%'):
            if token not in brief:
                errors.append('v3.1 brief missing token: %s' % token)
    r39_path = os.path.join(ROOT, 'research', 'v39', 'README.md')
    if not os.path.isfile(r39_path):
        errors.append('missing v39 README')
    else:
        r39 = io.open(r39_path, encoding='utf-8').read()
        for token in ('v39', '5,222', '1,200', '67,375', '63,175',
                      '2.01%', '-0.49%', '-0.69%', 'B 级探索'):
            if token not in r39:
                errors.append('v39 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v39', 'limit_up_execution_v39.json')
    if not os.path.isfile(j_path):
        errors.append('missing v39 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v39.0':
                errors.append('v39 JSON version mismatch')
            sample = obj.get('sample', {})
            checks = [('n_days', 1200), ('n_stocks', 5222), ('n_limit_up', 67375),
                      ('n_signals', 63175)]
            for key, want in checks:
                if sample.get(key) != want:
                    errors.append('v39 sample %s=%r expected %r' % (key, sample.get(key), want))
            all_row = obj['overall'][0]
            if abs(all_row.get('paper', 0) - 0.020146) > 2e-4:
                errors.append('v39 overall paper mismatch')
            if abs(all_row.get('exec_oo', 0) - (-0.004906)) > 2e-4:
                errors.append('v39 overall exec_oo mismatch')
            if abs(all_row.get('t_exec', 0) - (-7.127)) > 0.02:
                errors.append('v39 overall t_exec mismatch')
            fill_row = obj['overall'][1]
            if abs(fill_row.get('exec_oo', 0) - (-0.006895)) > 2e-4:
                errors.append('v39 fill exec_oo mismatch')
            if abs(fill_row.get('t_exec', 0) - (-10.142)) > 0.02:
                errors.append('v39 fill t_exec mismatch')
            if len(obj.get('by_streak', [])) != 5:
                errors.append('v39 by_streak count mismatch')
            bs = obj.get('bootstrap', {})
            if abs(bs.get('paper_minus_exec_mean', 0) - 0.023939) > 1e-4:
                errors.append('v39 bootstrap paper_minus_exec_mean mismatch')
        except (KeyError, TypeError, IndexError) as exc:
            errors.append('v39 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.1.0', '理论精要_v3.1_20261224.md',
                  '注意力溢价与T+1执行边界_v3.1_20261224.md',
                  'research/v39/README.md', 'v3.0.0'):
        if token not in readme:
            errors.append('README missing v3.1 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.1.0', '理论精要_v3.1_20261224.md',
                  '注意力溢价与T+1执行边界_v3.1_20261224.md', 'research/v39'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.1 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v39/', 'limit_up_execution_v39', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.1 token: %s' % token)


def check_v311(errors):
    """校验 v3.1.1 论述修订、制度不对称、文献订正与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '可见的价格与可取的收益_v3.1.1_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.1.1 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.1.1', '命题 31（收盘信号的可执行收益分解，C 级）',
                  '1+R^{cc}_{t+1}=(1+G_{t+1})(1+R^{oc}_{t+1})',
                  '注意力租金', '时间税', '两只时钟', '五个反驳', '大样本',
                  'R^{co}_{t+1}', 'Jiang, H., and X. Li. 2026',
                  '顾明、曾力、陈海强、倪博', '刘莉亚、金正轩、陈瑞华',
                  '2.01%', '2.38%', '-0.32%', '-0.49%', '-0.69%',
                  'H38', 'H39', 'H40'):
        if token not in doc:
            errors.append('v3.1.1 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.1.1 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.1.1_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.1.1 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.1.1', '命题 31', '两只时钟', '2.01%', '-0.49%', '-0.69%', 'H39', 'H40'):
            if token not in brief:
                errors.append('v3.1.1 brief missing token: %s' % token)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.1.1', '可见的价格与可取的收益_v3.1.1_20261224.md',
                  '理论精要_v3.1.1_20261224.md', 'v3.1.0'):
        if token not in readme:
            errors.append('README missing v3.1.1 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.1.1', '可见的价格与可取的收益_v3.1.1_20261224.md',
                  '理论精要_v3.1.1_20261224.md', 'research/v39'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.1.1 token: %s' % token)
    old_doc = io.open(os.path.join(ROOT, 'theory', '注意力溢价与T+1执行边界_v3.1_20261224.md'), encoding='utf-8').read()
    r39 = io.open(os.path.join(ROOT, 'research', 'v39', 'README.md'), encoding='utf-8').read()
    for name, text in (('v3.1.0 document', old_doc), ('v39 README', r39)):
        for bad in ('北大光华', 'Li, D., and G. Hu'):
            if bad in text:
                errors.append('%s has uncorrected citation: %s' % (name, bad))
    for token in ('北京大学经济学院', '顾明、曾力、陈海强、倪博', '刘莉亚、金正轩、陈瑞华'):
        if token not in old_doc:
            errors.append('v3.1.0 document missing corrected citation: %s' % token)
    for token in ('Jiang 和 Li（2026，北京大学经济学院）', '顾明、曾力、陈海强、倪博', '刘莉亚、金正轩、陈瑞华'):
        if token not in r39:
            errors.append('v39 README missing corrected citation: %s' % token)


def check_v32(errors):
    """校验 v3.2 状态依赖论文、精要、v40 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '情绪的地形_状态依赖与执行边界_v3.2_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.2 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.2.0', '命题 32（缺口链恒等式，C 级）',
                  '命题 33（事件等权—日度等权楔子，C 级）',
                  '1+R^{oo}_{t+1}=(1+R^{cc}_{t+1})',
                  '\\bar r_E-\\bar r_D=\\frac{\\mathrm{Cov}_D(n_d,\\bar r_d)}{\\bar n}',
                  '注意力租金', '三只时钟', '4.4\\times10^{-16}',
                  '+1.27%', '+0.32%', '69 个交易日',
                  '滚动阈值', '4,936', '+0.87%', '-0.09%',
                  'H41', 'H42', 'H43'):
        if token not in doc:
            errors.append('v3.2 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.2 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.2_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.2 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.2.0', '命题 32', '命题 33', '+1.27%', '+0.32%',
                      '4,936', '+0.87%', '-0.09%', 'H41', 'H42', 'H43'):
            if token not in brief:
                errors.append('v3.2 brief missing token: %s' % token)
    r40_path = os.path.join(ROOT, 'research', 'v40', 'README.md')
    if not os.path.isfile(r40_path):
        errors.append('missing v40 README')
    else:
        r40 = io.open(r40_path, encoding='utf-8').read()
        for token in ('v40', '55,578', '45,130', '69 个交易日', '+1.27%',
                      '+0.32%', 'H41', 'H42', '缺口链'):
            if token not in r40:
                errors.append('v40 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v40', 'limit_up_state_v40.json')
    if not os.path.isfile(j_path):
        errors.append('missing v40 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v40.0':
                errors.append('v40 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v40 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            checks = [('n_days', 1200), ('n_stocks', 5222), ('n_fill', 55578),
                      ('n_first_board_fill', 45130)]
            for key, want in checks:
                if sample.get(key) != want:
                    errors.append('v40 sample %s=%r expected %r' % (key, sample.get(key), want))
            cand = obj.get('candidate_exception', {})
            if cand.get('n') != 3326 or cand.get('n_days') != 69:
                errors.append('v40 candidate n/n_days mismatch')
            for key, want, tol in (('event_mean', 0.012657, 2e-4),
                                   ('day_mean', 0.003206, 2e-4),
                                   ('t_day', 0.7542, 0.05),
                                   ('event_minus_day', 0.009451, 2e-4),
                                   ('gap_next', -0.002109, 2e-4)):
                if abs(cand.get(key, 0) - want) > tol:
                    errors.append('v40 candidate %s mismatch' % key)
            roll = obj.get('rolling_candidate', {})
            if roll.get('n') != 4936 or roll.get('n_days') != 212:
                errors.append('v40 rolling n/n_days mismatch')
            for key, want, tol in (('event_mean', 0.008692, 2e-4),
                                   ('day_mean', -0.000947, 2e-4),
                                   ('t_day', -0.3736, 0.05),
                                   ('event_minus_day', 0.009639, 2e-4)):
                if abs(roll.get(key, 0) - want) > tol:
                    errors.append('v40 rolling %s mismatch' % key)
            ident = obj.get('identity_check', {})
            if ident.get('max_abs_error', 1.0) > 1e-12:
                errors.append('v40 identity max_abs_error too large')
            grid = obj.get('first_board_pre20_x_breadth', [])
            if len(grid) != 25:
                errors.append('v40 first_board grid length mismatch')
            pos = sum(1 for r in grid if r.get('exec_oo', 0) > 0)
            if pos != 3:
                errors.append('v40 positive grid cells mismatch: %r' % pos)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v40 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.2.0', '情绪的地形_状态依赖与执行边界_v3.2_20261224.md',
                  '理论精要_v3.2_20261224.md', 'research/v40/README.md'):
        if token not in readme:
            errors.append('README missing v3.2 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.2.0', '情绪的地形_状态依赖与执行边界_v3.2_20261224.md',
                  '理论精要_v3.2_20261224.md', 'research/v40/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.2 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v40/', 'limit_up_state_v40', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.2 token: %s' % token)


def check_v41(errors):
    """校验 v3.3 封板形态论文、精要、v41 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '封板的形状_日线封板形态与成交选择_v3.3_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.3 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.3.0', '命题 34（成交条件选择恒等式，C 级）',
                  '\\mathbb{E}[R\\mid I=1]-\\mathbb{E}[R]',
                  '\\frac{\\mathrm{Cov}(I,R)}{P}',
                  'H44', 'H45', 'H46', '+6.16%', '-2.32%', '-2.28%',
                  '-8.62', '42.1%', '6.9\\times10^{-18}', '2.989'):
        if token not in doc:
            errors.append('v3.3 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.3 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.3_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.3 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.3.0', '命题 34', '+6.16%', '-2.32%', '-2.28%',
                      '42.09%', 'H44', 'H45', 'H46'):
            if token not in brief:
                errors.append('v3.3 brief missing token: %s' % token)
    r41_path = os.path.join(ROOT, 'research', 'v41', 'README.md')
    if not os.path.isfile(r41_path):
        errors.append('missing v41 README')
    else:
        r41 = io.open(r41_path, encoding='utf-8').read()
        for token in ('v41', '4,524', '3,107', '55,544', '+6.16%', '-2.32%',
                      '-2.28%', 'H44', 'H45', 'H46', 'B 级探索'):
            if token not in r41:
                errors.append('v41 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v41', 'limit_up_seal_v41.json')
    if not os.path.isfile(j_path):
        errors.append('missing v41 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v41.0':
                errors.append('v41 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v41 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            for key, want in (('n_days', 1200), ('n_stocks', 5222),
                              ('n_signals', 63175), ('n_fill', 55578)):
                if sample.get(key) != want:
                    errors.append('v41 sample %s=%r expected %r' % (key, sample.get(key), want))
            tables = obj.get('tables', {})
            for group, n in (('all', 3), ('fill', 3), ('nofill', 3),
                             ('first_board_all', 3), ('first_board_fill', 3)):
                if len(tables.get(group, [])) != n:
                    errors.append('v41 tables %s length mismatch' % group)
            by_type = {}
            for group in ('all', 'fill', 'nofill', 'first_board_all', 'first_board_fill'):
                by_type[group] = dict((row.get('seal_type'), row) for row in tables.get(group, []))
            checks = [
                ('all', 'one_word', 'n', 4524, 0),
                ('all', 'one_word', 'paper', 0.06156, 1e-4),
                ('all', 'one_word', 'exec_oo', 0.006649, 1e-4),
                ('all', 'one_word', 'day_mean', 0.003213, 1e-4),
                ('all', 'one_word', 't_day', 1.60, 0.02),
                ('all', 'one_word', 'fill_rate', 0.4209, 1e-3),
                ('fill', 'one_word', 'n', 1904, 0),
                ('fill', 'one_word', 'paper', 0.02427, 1e-4),
                ('fill', 'one_word', 'exec_oo', -0.023245, 1e-4),
                ('fill', 'one_word', 'day_mean', -0.022815, 1e-4),
                ('fill', 'one_word', 't_day', -8.62, 0.02),
                ('fill', 'open_broken', 'exec_oo', -0.01210, 1e-4),
                ('fill', 'intraday', 'exec_oo', -0.006015, 1e-4),
                ('nofill', 'one_word', 'n', 2620, 0),
                ('nofill', 'one_word', 'day_mean', 0.026114, 1e-4),
                ('nofill', 'one_word', 't_day', 10.70, 0.02),
                ('first_board_fill', 'one_word', 'n', 734, 0),
                ('first_board_fill', 'one_word', 'day_mean', -0.024197, 1e-4),
                ('first_board_fill', 'one_word', 't_day', -8.35, 0.02),
            ]
            for group, st, key, want, tol in checks:
                got = by_type.get(group, {}).get(st, {}).get(key)
                if got is None or abs(got - want) > tol:
                    errors.append('v41 %s %s %s mismatch: %r vs %r' % (group, st, key, got, want))
            ident = obj.get('selection_identity', {}).get('all_signals', {}).get('one_word', {})
            if abs(ident.get('fill_minus_all', 0) - (-0.029894)) > 1e-4:
                errors.append('v41 selection fill_minus_all mismatch')
            if abs(ident.get('selection_identity_error', 1.0)) > 1e-15:
                errors.append('v41 selection identity error too large')
            wd = obj.get('within_day', {}).get('fill', {}).get('one_word', {})
            if abs(wd.get('mean_diff', 0) - (-0.015175)) > 1e-4 or abs(wd.get('t', 0) - (-6.01)) > 0.02:
                errors.append('v41 within-day fill one_word mismatch')
            bs = obj.get('bootstrap', {})
            ci = bs.get('one_word_fill_ci', [])
            if len(ci) != 2 or abs(ci[0] - (-0.0268)) > 2e-4 or abs(ci[1] - (-0.0183)) > 2e-4:
                errors.append('v41 bootstrap one_word_fill_ci mismatch')
            fb_ci = bs.get('one_word_first_board_fill_ci', [])
            if len(fb_ci) != 2 or abs(fb_ci[0] - (-0.0294)) > 2e-4 or abs(fb_ci[1] - (-0.0188)) > 2e-4:
                errors.append('v41 bootstrap first_board_fill_ci mismatch')
            ts = obj.get('threshold_sensitivity', [])
            if len(ts) != 4:
                errors.append('v41 threshold_sensitivity count=%d expected 4' % len(ts))
            for row in ts:
                dm = row.get('fill_day_mean', 0)
                if dm > -0.022 or dm < -0.024:
                    errors.append('v41 threshold %r day mean out of range: %r' % (row.get('tolerance'), dm))
            yearly = obj.get('by_year_first_board_fill', {})
            if len(yearly) != 5:
                errors.append('v41 by_year_first_board_fill years=%d expected 5' % len(yearly))
            neg_years = 0
            for rows in yearly.values():
                ow = [r for r in rows if r.get('seal_type') == 'one_word']
                if ow and ow[0].get('day_mean', 1) < 0:
                    neg_years += 1
            if neg_years != 5:
                errors.append('v41 first-board one_word negative years=%d expected 5' % neg_years)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v41 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.3.0', '封板的形状_日线封板形态与成交选择_v3.3_20261224.md',
                  '理论精要_v3.3_20261224.md', 'research/v41/README.md',
                  'v40/README.md'):
        if token not in readme:
            errors.append('README missing v3.3 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.3.0', '封板的形状_日线封板形态与成交选择_v3.3_20261224.md',
                  '理论精要_v3.3_20261224.md', 'research/v41/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.3 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v41/', 'limit_up_seal_v41', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.3 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    for token in ('limit_up_seal_v41.py', 'limit_up_seal_v41.json'):
        if token not in lab_readme:
            errors.append('lab/README.md missing v3.3 token: %s' % token)


def check_v42(errors):
    """校验 v3.4 封板强度论文、精要、v42 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '封板的强度_连续梯度与成交选择_v3.4_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.4 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.4.0', 'H47', 'H48', 'H49', 'H50', '82.64%', '95.48%',
                  '-1.11%', '-0.477', '-2.95', '-0.1047', '-14.89',
                  '-0.317%', '-1.48', '-0.432', '-2.54', '79.15%', '-2.28%',
                  '2.2\\times10^{-18}'):
        if token not in doc:
            errors.append('v3.4 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.4 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.4_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.4 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.4.0', '82.64%', '-1.11%', '-0.477', '-2.95',
                      '-0.1047', '-14.89', '-0.317%', '-1.48', 'H47', 'H48', 'H49', 'H50'):
            if token not in brief:
                errors.append('v3.4 brief missing token: %s' % token)
    r42_path = os.path.join(ROOT, 'research', 'v42', 'README.md')
    if not os.path.isfile(r42_path):
        errors.append('missing v42 README')
    else:
        r42 = io.open(r42_path, encoding='utf-8').read()
        for token in ('v42', '55,544', '51,033', '82.64%', '95.48%', '-1.11%',
                      '-0.477', '-2.95', '-0.1047', '-14.89', 'H47', 'H48', 'H49', 'H50',
                      'B（可复算的探索性证据'):
            if token not in r42:
                errors.append('v42 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v42', 'limit_up_strength_v42.json')
    if not os.path.isfile(j_path):
        errors.append('missing v42 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v42.0':
                errors.append('v42 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v42 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            for key, want in (('n_days', 1200), ('n_stocks', 5222), ('n_signals', 63175),
                              ('n_intraday', 55544), ('n_intraday_fill', 51033),
                              ('n_first_board_intraday', 46781), ('n_open_broken', 3107)):
                if sample.get(key) != want:
                    errors.append('v42 sample %s=%r expected %r' % (key, sample.get(key), want))
            rows = obj.get('quintiles_all', [])
            if len(rows) != 5:
                errors.append('v42 quintiles_all length=%d expected 5' % len(rows))
            by_q = dict((r.get('group'), r) for r in rows)
            checks = [
                ('Q1', 'fill_rate', 0.9548, 1e-3), ('Q1', 'fill_day_mean', -0.0063, 1e-4),
                ('Q1', 'fill_t_day', -4.78, 0.03), ('Q5', 'fill_rate', 0.8264, 1e-3),
                ('Q5', 'paper', 0.0224, 1e-4), ('Q5', 'gap', 0.0298, 1e-4),
                ('Q5', 'exec_all', -0.0075, 1e-4), ('Q5', 'fill_day_mean', -0.0111, 1e-4),
                ('Q5', 'fill_t_day', -7.76, 0.03),
            ]
            for q, key, want, tol in checks:
                got = by_q.get(q, {}).get(key)
                if got is None or abs(got - want) > tol:
                    errors.append('v42 %s %s mismatch: %r vs %r' % (q, key, got, want))
            fb = obj.get('first_board_quintiles', [])
            if len(fb) != 5 or abs(fb[4].get('fill_day_mean', 0) - (-0.0094)) > 1e-4:
                errors.append('v42 first_board_quintiles mismatch')
            ls = obj.get('long_short', {})
            if abs(ls.get('fill_strength', {}).get('mean_diff', 0) - (-0.004769)) > 1e-4:
                errors.append('v42 long_short fill_strength mean mismatch')
            if abs(ls.get('fill_strength', {}).get('t', 0) - (-2.945)) > 0.03:
                errors.append('v42 long_short fill_strength t mismatch')
            if abs(ls.get('first_board_fill_strength', {}).get('t', 0) - (-2.542)) > 0.03:
                errors.append('v42 long_short first_board t mismatch')
            ci = obj.get('bootstrap', {}).get('q5_minus_q1_ci', [])
            if len(ci) != 2 or abs(ci[0] - (-0.008324)) > 2e-4 or abs(ci[1] - (-0.001347)) > 2e-4:
                errors.append('v42 bootstrap q5_minus_q1_ci mismatch')
            fp = obj.get('fm_fill_probability', {}).get('m2_with_state_controls', {}).get('terms', {}).get('strength', {})
            if abs(fp.get('mean', 0) - (-0.10469)) > 1e-3 or abs(fp.get('t', 0) - (-14.89)) > 0.1:
                errors.append('v42 fm fill probability strength mismatch')
            fs = obj.get('fm_fill_sample', {}).get('m2_with_state_controls', {}).get('terms', {}).get('strength', {})
            if abs(fs.get('mean', 0) - (-0.00317)) > 5e-4 or abs(fs.get('t', 0) - (-1.48)) > 0.05:
                errors.append('v42 fm fill sample strength mismatch')
            years = obj.get('by_year_q5_fill', {})
            if len(years) != 5:
                errors.append('v42 by_year_q5_fill count=%d expected 5' % len(years))
            for y, r in years.items():
                if r.get('fill_day_mean', 1) >= 0:
                    errors.append('v42 by_year_q5_fill %s not negative' % y)
            ob = obj.get('open_broken_depth_quartiles', [])
            if len(ob) != 4 or abs(ob[3].get('fill_day_mean', 0) - (-0.0228)) > 1e-4:
                errors.append('v42 open_broken_depth_quartiles mismatch')
            sel = obj.get('selection_identity', {})
            if len(sel) != 5:
                errors.append('v42 selection_identity count=%d expected 5' % len(sel))
            for q, r in sel.items():
                if abs(r.get('selection_identity_error', 1.0)) > 1e-15:
                    errors.append('v42 selection identity error %s too large' % q)
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v42 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.4.0', '封板的强度_连续梯度与成交选择_v3.4_20261224.md',
                  '理论精要_v3.4_20261224.md', 'research/v42/README.md',
                  'v41/README.md'):
        if token not in readme:
            errors.append('README missing v3.4 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.4.0', '封板的强度_连续梯度与成交选择_v3.4_20261224.md',
                  '理论精要_v3.4_20261224.md', 'research/v42/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.4 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v42/', 'limit_up_strength_v42', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.4 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    for token in ('limit_up_strength_v42.py', 'limit_up_strength_v42.json'):
        if token not in lab_readme:
            errors.append('lab/README.md missing v3.4 token: %s' % token)


def check_v43(errors):
    """校验 v3.5 流派谱系论文、精要、v43 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '流派理论与战法_可检验谱系_v3.5_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.5 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.5.0', 'H51', 'H56', '5,210', '5,433,742',
                  '-0.639%', '-8.93', '-1.049%', '-8.58', '-0.920%', '-6.63',
                  '+0.308%', '+0.331%', '3.19', '4.08', '八种主持仓'):
        if token not in doc:
            errors.append('v3.5 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.5 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.5_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.5 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.5.0', 'H51', 'H56', '-0.639%', '-8.93', '0.308%', '0.331%',
                      '主持仓均值为负的有八个'):
            if token not in brief:
                errors.append('v3.5 brief missing token: %s' % token)
        for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
            if re.search(pat, brief):
                errors.append('v3.5 brief has template pattern: %s' % pat)
    r43_path = os.path.join(ROOT, 'research', 'v43', 'README.md')
    if not os.path.isfile(r43_path):
        errors.append('missing v43 README')
    else:
        r43 = io.open(r43_path, encoding='utf-8').read()
        for token in ('v43.0', '5,210', '5,433,742', '-0.639%', '-8.93', '-1.049%',
                      '-8.58', '+0.308%', '+0.331%', 'B（可复算的探索性证据'):
            if token not in r43:
                errors.append('v43 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v43', 'strategy_league_v43.json')
    if not os.path.isfile(j_path):
        errors.append('missing v43 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v43.0':
                errors.append('v43 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v43 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            for key, want in (('n_days', 1200), ('n_stocks', 5210), ('n_rows', 5433742)):
                if sample.get(key) != want:
                    errors.append('v43 sample %s=%r expected %r' % (key, sample.get(key), want))
            market = obj.get('market', {})
            for h, m, t in (('h1', 0.000283, 0.56), ('h5', 0.001542, 1.34)):
                if abs(market.get(h, {}).get('mean', 0) - m) > 1e-5:
                    errors.append('v43 market %s mean mismatch' % h)
                if abs(market.get(h, {}).get('t', 0) - t) > 0.03:
                    errors.append('v43 market %s t mismatch' % h)
            rows = obj.get('strategies', [])
            if len(rows) != 13:
                errors.append('v43 strategies length=%d expected 13' % len(rows))
            by_key = dict((r.get('key'), r) for r in rows)
            checks = [
                ('first_limit_up', 1, 'mean', -0.006390, 1e-5),
                ('first_limit_up', 1, 't', -8.934, 0.03),
                ('first_limit_up', 1, 'excess_mean', -0.006673, 1e-5),
                ('breakout20', 5, 'mean', -0.010492, 1e-5),
                ('breakout20', 5, 't', -8.58, 0.05),
                ('mom20_top5', 5, 'mean', -0.00920, 1e-5),
                ('mom20_top5', 5, 't', -6.63, 0.05),
                ('low_vol20', 5, 'mean', 0.00308, 1e-5),
                ('low_vol20', 5, 'excess_mean', 0.00153, 1e-5),
                ('low_vol20', 5, 'excess_t', 3.19, 0.05),
                ('low_turn20', 5, 'mean', 0.00331, 1e-5),
                ('low_turn20', 5, 'excess_mean', 0.00177, 1e-5),
                ('low_turn20', 5, 'excess_t', 4.08, 0.05),
            ]
            for key, horizon, field, want, tol in checks:
                got = by_key.get(key, {}).get('h%d' % horizon, {}).get(field)
                if got is None or abs(got - want) > tol:
                    errors.append('v43 %s h%d %s mismatch: %r vs %r' % (key, horizon, field, got, want))
            if abs(by_key.get('first_limit_up', {}).get('fill_rate', 0) - 0.92878) > 1e-3:
                errors.append('v43 first_limit_up fill_rate mismatch')
            years = by_key.get('first_limit_up', {}).get('h1', {}).get('yearly', {})
            if len(years) != 5:
                errors.append('v43 first_limit_up yearly count=%d expected 5' % len(years))
            for y, r in years.items():
                if r.get('mean', 1) >= 0:
                    errors.append('v43 first_limit_up %s not negative' % y)
            summary = obj.get('summary', {})
            for key, want in (('n_strategies', 13), ('n_negative_h1', 8), ('n_positive_excess_h_main', 3)):
                if summary.get(key) != want:
                    errors.append('v43 summary %s=%r expected %r' % (key, summary.get(key), want))
            if summary.get('best_main', [None])[0] != 'low_turn20':
                errors.append('v43 summary best_main mismatch')
            if summary.get('worst_main', [None])[0] != 'breakout20':
                errors.append('v43 summary worst_main mismatch')
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v43 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.5.0', '流派理论与战法_可检验谱系_v3.5_20261224.md',
                  '理论精要_v3.5_20261224.md', 'research/v43/README.md'):
        if token not in readme:
            errors.append('README missing v3.5 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.5.0', '流派理论与战法_可检验谱系_v3.5_20261224.md',
                  '理论精要_v3.5_20261224.md', 'research/v43/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.5 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v43/', 'strategy_league_v43', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.5 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    for token in ('strategy_league_v43.py', 'strategy_league_v43.json'):
        if token not in lab_readme:
            errors.append('lab/README.md missing v3.5 token: %s' % token)


def check_v44(errors):
    """校验 v3.6 净优势论文、精要、v44 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '净优势的边界_低风险溢价的来源成本与容量_v3.6_20261224.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.6 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.6', 'H54', 'H58', '5,396,912', '0.887', '116.5bp', '36.3bp',
                  '10.7bp', '+0.199%', '+0.196%', '+0.902%', '-0.167%',
                  '1.79 / 14.15 / 28.10', 'B 级'):
        if token not in doc:
            errors.append('v3.6 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.6 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.6_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.6 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.6', 'H54', 'H58', '0.887', '116.5bp', '36.3bp', '10.7bp',
                      '+0.199%', '1.82', 'B'):
            if token not in brief:
                errors.append('v3.6 brief missing token: %s' % token)
        for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
            if re.search(pat, brief):
                errors.append('v3.6 brief has template pattern: %s' % pat)
    r44_path = os.path.join(ROOT, 'research', 'v44', 'README.md')
    if not os.path.isfile(r44_path):
        errors.append('missing v44 README')
    else:
        r44 = io.open(r44_path, encoding='utf-8').read()
        for token in ('v44.0', '5,396,912', '0.887', '116.5bp', 'B（探索性'):
            if token not in r44:
                errors.append('v44 README missing token: %s' % token)
    j_path = os.path.join(ROOT, 'research', 'v44', 'low_risk_premium_v44.json')
    if not os.path.isfile(j_path):
        errors.append('missing v44 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v44.0':
                errors.append('v44 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v44 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            for key, want in (('n_days', 1200), ('n_stocks', 5210), ('n_rows', 5396912),
                              ('n_rebalance_dates', 240), ('n_clean_excluded', 36175)):
                if sample.get(key) != want:
                    errors.append('v44 sample %s=%r expected %r' % (key, sample.get(key), want))
            if abs(obj.get('correlations', {}).get('pstd20_r', {}).get('log_price_r', 0) - 0.887) > 1e-6:
                errors.append('v44 pstd20/log_price correlation mismatch')
            base = obj.get('baseline', {})
            for key, ex, t in (('vol20_low20', 0.000439, 0.85), ('turn20_low20', 0.001985, 4.29)):
                got = base.get(key, {})
                if abs(got.get('excess_mean', 0) - ex) > 2e-5:
                    errors.append('v44 baseline %s excess mismatch' % key)
                if abs(got.get('excess_t', 0) - t) > 0.03:
                    errors.append('v44 baseline %s t mismatch' % key)
            m6 = obj.get('fm', {}).get('models', {}).get('M6_vol_turn20_controls', {}).get('terms', {})
            if abs(m6.get('low_vol', {}).get('mean_pct', 0) + 0.1669) > 2e-3:
                errors.append('v44 FM M6 low_vol mismatch')
            if abs(m6.get('low_turn20', {}).get('mean_pct', 0) - 0.9017) > 2e-3:
                errors.append('v44 FM M6 low_turn20 mismatch')
            ports = obj.get('portfolios', {})
            lt = ports.get('low_turn20', {})
            for key, want, tol in (('breakeven_oneway_bp', 116.5, 0.3), ('ann_return', 0.1612, 0.002),
                                   ('sharpe', 0.807, 0.01), ('turnover_avg_excl_first', 0.084, 0.002),
                                   ('capacity_yi_median_of_min', 1.79, 0.05),
                                   ('capacity_yi_median_of_p25', 14.15, 0.1),
                                   ('capacity_yi_median_of_med', 28.10, 0.1)):
                if abs(lt.get(key, 0) - want) > tol:
                    errors.append('v44 low_turn20 %s mismatch: %r vs %r' % (key, lt.get(key), want))
            lv = ports.get('low_vol20', {})
            if abs(lv.get('breakeven_oneway_bp', 0) - 10.7) > 0.3:
                errors.append('v44 low_vol20 breakeven mismatch')
            if abs(ports.get('low_turn1', {}).get('breakeven_oneway_bp', 0) - 36.3) > 0.3:
                errors.append('v44 low_turn1 breakeven mismatch')
            bw = obj.get('benchmark_weekly', {})
            if abs(bw.get('ann_return', 0) - 0.0403) > 0.002:
                errors.append('v44 benchmark weekly annual return mismatch')
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v44 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.6.0', '净优势的边界_低风险溢价的来源成本与容量_v3.6_20261224.md',
                  '理论精要_v3.6_20261224.md', 'research/v44/README.md'):
        if token not in readme:
            errors.append('README missing v3.6 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.6.0', '净优势的边界_低风险溢价的来源成本与容量_v3.6_20261224.md',
                  '理论精要_v3.6_20261224.md', 'research/v44/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.6 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v44/', 'strategy_edge_v44', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.6 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    for token in ('strategy_edge_v44.py', 'low_risk_premium_v44.json'):
        if token not in lab_readme:
            errors.append('lab/README.md missing v3.6 token: %s' % token)
    roadmap = io.open(os.path.join(ROOT, 'ROADMAP.md'), encoding='utf-8').read()
    for token in ('v3.6', 'v44', 'H54', 'H58'):
        if token not in roadmap:
            errors.append('ROADMAP.md missing v3.6 token: %s' % token)


def check_v45(errors):
    """校验 v3.7 涨停前路径论文、精要、v45 结果与目录入口。"""
    doc_path = os.path.join(ROOT, 'theory', '涨停前路径_成本分布与回踩容忍_v3.7_20261225.md')
    if not os.path.isfile(doc_path):
        errors.append('missing v3.7 theory document')
        return
    doc = io.open(doc_path, encoding='utf-8').read()
    for token in ('v3.7', 'H59', 'H62', 'H63', 'H66', '1,200', '63,175', '48,893',
                  '44,944', '-7.54%', '-6.62%', '-7.22%', '-10.79%', '-3.68%',
                  '52.02%', '+0.70%', '+16.40%', '+0.32%', '-0.04%', '-1.49%',
                  't=-3.87', '+0.07%', '+3.26%', '10.31', '+0.58%', '-3.66%',
                  '19.92%', '-12.05%', '0.95%', '8.87%', '证据等级：B'):
        if token not in doc:
            errors.append('v3.7 theory document missing token: %s' % token)
    for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
        if re.search(pat, doc):
            errors.append('v3.7 theory document has template pattern: %s' % pat)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v3.7_20261225.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v3.7 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('v3.7', 'H63', 'H66', '-7.54%', '-6.62%', '-7.22%', '-10.79%',
                      '52.02%', '+16.40%', '+0.07%', '0.57', '-3.66%', '-3.02%', 'B'):
            if token not in brief:
                errors.append('v3.7 brief missing token: %s' % token)
        for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
            if re.search(pat, brief):
                errors.append('v3.7 brief has template pattern: %s' % pat)
    r45_path = os.path.join(ROOT, 'research', 'v45', 'README.md')
    if not os.path.isfile(r45_path):
        errors.append('missing v45 README')
    else:
        r45 = io.open(r45_path, encoding='utf-8').read()
        for token in ('v45.0', 'B（可复算探索性证据', '63,175', '44,944', '52.02%',
                      'H59', 'H62', '-7.54%', '-3.68%'):
            if token not in r45:
                errors.append('v45 README missing token: %s' % token)
        for pat in (r'不是[^。；\n]{0,24}而是', r'并非[^。；\n]{0,24}而是', r'——'):
            if re.search(pat, r45):
                errors.append('v45 README has template pattern: %s' % pat)
    j_path = os.path.join(ROOT, 'research', 'v45', 'limit_up_path_v45.json')
    if not os.path.isfile(j_path):
        errors.append('missing v45 JSON')
    else:
        try:
            obj = json.loads(io.open(j_path, encoding='utf-8').read())
            if obj.get('version') != 'v45.0':
                errors.append('v45 JSON version mismatch')
            if obj.get('evidence_grade') != 'B':
                errors.append('v45 JSON evidence_grade mismatch')
            sample = obj.get('sample', {})
            for key, want in (('n_days', 1200), ('n_signals', 63175), ('n_valid5', 62864),
                              ('n_first', 48893), ('n_first_fill', 44944),
                              ('n_days_valid5', 1135)):
                if sample.get(key) != want:
                    errors.append('v45 sample %s=%r expected %r' % (key, sample.get(key), want))
            if abs(sample.get('fill_rate_first', 0) - 0.91923179) > 1e-5:
                errors.append('v45 first fill rate mismatch')
            ff = obj.get('class_table', {}).get('first_fill', {})
            for key, col, want, tol in (
                    ('underwater_long', 'mae5', -0.0754, 0.0005),
                    ('abovewater_short', 'mae5', -0.0662, 0.0005),
                    ('abovewater_long', 'mae5', -0.0650, 0.0005),
                    ('one_word', 'mae5', -0.0722, 0.0005),
                    ('open_broken', 'mae5', -0.1079, 0.0005),
                    ('one_word', 'fill_exec5_net10', -0.0368, 0.0005)):
                got = ff.get(key, {}).get(col)
                if got is None or abs(got - want) > tol:
                    errors.append('v45 class_table %s/%s mismatch: %r vs %r' % (key, col, got, want))
            fa = obj.get('class_table', {}).get('first_all', {}).get('one_word', {})
            if abs(fa.get('fill_rate', 0) - 0.5202) > 0.002:
                errors.append('v45 first_all one_word fill_rate mismatch')
            if abs(fa.get('mae5', 0) + 0.0323) > 0.0005:
                errors.append('v45 first_all one_word mae5 mismatch')
            fm = obj.get('fm_regression', {}).get('first_fill', {})
            for model, name, want, tol in (
                    ('mae5__pre', 'd_abovewater_short', 0.00319, 0.0003),
                    ('mae5__seal', 'd_abovewater_short', -0.00040, 0.0003),
                    ('mae5__pre', 'd_open_broken', -0.01490, 0.0004)):
                term = fm.get(model, {}).get('coef', {}).get(name, {})
                if abs(term.get('coef', 0) - want) > tol:
                    errors.append('v45 FM %s/%s coef mismatch' % (model, name))
            fe = obj.get('vol_exit_fe', {}).get('coef', {}).get('vol_exit_2_f', {})
            if abs(fe.get('coef', 0) - 0.000738) > 0.00025:
                errors.append('v45 vol_exit_fe event coef mismatch')
            if abs(fe.get('t_cluster', 0) - 0.574) > 0.05:
                errors.append('v45 vol_exit_fe event t mismatch')
            stops = obj.get('one_word_support', {}).get('stop_rules', {})
            for key, want in (('no_stop', -0.03678), ('prev_low', -0.03662),
                              ('fixed_5pct', -0.03016)):
                if abs(stops.get(key, {}).get('mean_net', 0) - want) > 0.0004:
                    errors.append('v45 one_word stop %s mean_net mismatch' % key)
            delta = obj.get('vol_exit_rule', {}).get('all', {}).get('delta', 0)
            if abs(delta - 0.000738) > 0.00025:
                errors.append('v45 vol_exit_rule delta mismatch')
        except (KeyError, TypeError, IndexError, ValueError) as exc:
            errors.append('v45 JSON missing field: %s' % exc)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v3.7.0', '涨停前路径_成本分布与回踩容忍_v3.7_20261225.md',
                  '理论精要_v3.7_20261225.md', 'research/v45/README.md'):
        if token not in readme:
            errors.append('README missing v3.7 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v3.7.0', '涨停前路径_成本分布与回踩容忍_v3.7_20261225.md',
                  '理论精要_v3.7_20261225.md', 'research/v45/README.md'):
        if token not in theory_index:
            errors.append('theory/README.md missing v3.7 token: %s' % token)
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('v45/', 'limit_up_path_v45', 'B（探索性'):
        if token not in research_index:
            errors.append('research/README.md missing v3.7 token: %s' % token)
    lab_readme = io.open(os.path.join(ROOT, 'lab', 'README.md'), encoding='utf-8').read()
    for token in ('limit_up_path_v45.py', 'limit_up_path_v45.json'):
        if token not in lab_readme:
            errors.append('lab/README.md missing v3.7 token: %s' % token)
    roadmap = io.open(os.path.join(ROOT, 'ROADMAP.md'), encoding='utf-8').read()
    for token in ('v3.7', 'v45', 'H59', 'H66'):
        if token not in roadmap:
            errors.append('ROADMAP.md missing v3.7 token: %s' % token)


def check_v29(errors):
    """校验 v2.9 组合执行边界、容量判据、经验总结与目录索引一致。"""
    v29_path = os.path.join(ROOT, 'theory', '流动性角色与锚定价差理论_v2.9_20261224.md')
    if not os.path.isfile(v29_path):
        errors.append('missing v2.9 theory document')
        return
    doc = io.open(v29_path, encoding='utf-8').read()
    for token in ('v2.9.0', '命题 26（组合层执行楔子聚合，C 级）',
                  '命题 27（静态容量盈亏平衡，C 级）', 'R_{\\mathrm{net}}^{P}',
                  'q^\\ast', 'H33，容量衰减', 'H34，组合层楔子解释力',
                  '不新增实证样本', '不授权修改生产参数'):
        if token not in doc:
            errors.append('v2.9 theory document missing token: %s' % token)
    brief_path = os.path.join(ROOT, 'theory', '理论精要_v2.9_20261224.md')
    if not os.path.isfile(brief_path):
        errors.append('missing v2.9 brief')
    else:
        brief = io.open(brief_path, encoding='utf-8').read()
        for token in ('命题 26', '命题 27', '证据门槛', '容量门槛', '退出条件', 'H33', 'H34'):
            if token not in brief:
                errors.append('v2.9 brief missing token: %s' % token)
    exp_path = os.path.join(ROOT, 'docs', '研究方法与经验总结_v1.0_20261224.md')
    if not os.path.isfile(exp_path):
        errors.append('missing research experience summary')
    else:
        exp = io.open(exp_path, encoding='utf-8').read()
        for token in ('大样本不等于独立样本', '代理变量决定结论的边界',
                      '负结果比成功故事更能约束理论', '预注册与版本管理', '一页检查清单'):
            if token not in exp:
                errors.append('research experience summary missing token: %s' % token)
    readme = io.open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
    for token in ('v2.9.0', '理论精要_v2.9_20261224.md',
                  '流动性角色与锚定价差理论_v2.9_20261224.md',
                  '研究方法与经验总结_v1.0_20261224.md', 'v2.8.4', 'v37'):
        if token not in readme:
            errors.append('README missing v2.9 token: %s' % token)
    theory_index = io.open(os.path.join(ROOT, 'theory', 'README.md'), encoding='utf-8').read()
    for token in ('v2.9.0', '理论精要_v2.9_20261224.md',
                  '流动性角色与锚定价差理论_v2.9_20261224.md',
                  '研究方法与经验总结_v1.0_20261224.md', 'v2.8.4', 'research/v37'):
        if token not in theory_index:
            errors.append('theory/README.md missing v2.9 token: %s' % token)
    # 阅读顺序必须从 1 连续编号，防止再次出现 5、6 重复。
    lines = theory_index.splitlines()
    try:
        start = lines.index('## 阅读顺序')
        end = lines.index('## 版本关系')
    except ValueError:
        errors.append('theory/README.md missing reading-order section')
    else:
        nums = []
        for line in lines[start + 1:end]:
            m = re.match(r'^(\d+)\.\s', line)
            if m:
                nums.append(int(m.group(1)))
        if nums != list(range(1, len(nums) + 1)):
            errors.append('theory/README.md reading-order numbering is not contiguous: %r' % nums[:12])
    research_index = io.open(os.path.join(ROOT, 'research', 'README.md'), encoding='utf-8').read()
    for token in ('预注册后的独立样本外确认', '本仓库当前没有 A 级确认性结论'):
        if token not in research_index:
            errors.append('research/README.md missing unified evidence token: %s' % token)
    if 'A（可复算历史样本）' in research_index:
        errors.append('research/README.md still labels reproducible historical samples as A-level')


def check_v16_shadow(errors):
    """v1.6 影子检验：冻结预注册文件不得改动；修正案 01 与采集记录约定存在。"""
    prereg = os.path.join(ROOT, 'research', 'v30', 'PREREGISTRATION_v1_6.md')
    amend = os.path.join(ROOT, 'research', 'v30', 'AMENDMENT_01_20261221.md')
    if os.path.isfile(prereg):
        h = hashlib.sha256(io.open(prereg, 'rb').read()).hexdigest()
        if h != 'cc75c31f2e83e2297676ceb2de84f34624f7c08d4f2933d99fb45880ade96eab':
            errors.append('PREREGISTRATION_v1_6.md changed (sha256=%s)' % h)
    if os.path.isfile(amend):
        text = io.open(amend, encoding='utf-8').read()
        for tok in ('2026-12-21 记为样本无效日', '40 个有效交易日',
                    'v21.7', '不改变任何变体定义、权重、阈值、主终点或判定规则'):
            if tok not in text:
                errors.append('AMENDMENT_01 missing token: %s' % tok)
    r30 = os.path.join(ROOT, 'research', 'v30', 'README.md')
    if os.path.isfile(r30):
        text = io.open(r30, encoding='utf-8').read()
        for tok in ('AMENDMENT_01_20261221.md', 'shadow_v16_collect.py',
                    'shadow_v16_analyze.py', '40 个有效交易日', '600'):
            if tok not in text:
                errors.append('research/v30/README.md missing shadow token: %s' % tok)
    ana = os.path.join(ROOT, 'research', 'v30', 'shadow_v16_analyze.py')
    if os.path.isfile(ana):
        text = io.open(ana, encoding='utf-8').read()
        for tok in (
            'cc75c31f2e83e2297676ceb2de84f34624f7c08d4f2933d99fb45880ade96eab',
            'd97a0c65d5a9763c9dce8e9ab9c68d1ef3fe4cce1da8db7e7f021831a9f02f63',
            'TARGET_CANDIDATE_BOND_DAYS = 600',
            'BOOTSTRAP_DRAWS = 2000',
            'NON_INFERIORITY_MARGIN_PP = -0.01',
            'confirmatory',
        ):
            if tok not in text:
                errors.append('shadow_v16_analyze.py missing frozen constant: %s' % tok)


def main():
    errors = []
    check_required(errors)
    check_version(errors)
    check_paper(errors)
    check_submission(errors)
    check_v33(errors)
    check_v34(errors)
    check_v35(errors)
    check_v26(errors)
    check_v27(errors)
    check_v28(errors)
    check_v29(errors)
    check_v30(errors)
    check_v31(errors)
    check_v311(errors)
    check_v32(errors)
    check_v41(errors)
    check_v42(errors)
    check_v43(errors)
    check_v44(errors)
    check_v45(errors)
    check_v36(errors)
    check_v16_shadow(errors)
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
    check_governance(errors)
    if errors:
        print('VALIDATION FAILED (%d)' % len(errors))
        for e in errors:
            print(' -', e)
        return 1
    print('VALIDATION OK: %d text files, %d required files' % (checked, len(REQUIRED)))
    return 0


def check_governance(errors):
    """把试验账本与统计门控纳入推送前校验，防止门控代码被误删或绕过。"""
    ledger = os.path.join(ROOT, 'research', 'trial_ledger.csv')
    if not os.path.isfile(ledger):
        errors.append('missing research/trial_ledger.csv')
    else:
        first = io.open(ledger, encoding='utf-8-sig').readline().strip()
        if 'n_trials_so_far' not in first:
            errors.append('trial_ledger.csv missing n_trials_so_far column')
    gate = os.path.join(ROOT, 'lab', 'cpcv_gate.py')
    if not os.path.isfile(gate):
        errors.append('missing lab/cpcv_gate.py')
    else:
        try:
            out = subprocess.check_output(
                [sys.executable, gate, '--self-test'],
                cwd=os.path.join(ROOT, 'lab'), stderr=subprocess.STDOUT, timeout=120)
            obj = json.loads(out.decode('utf-8'))
            expected = {'good_with_n': 'PASS', 'no_n_trials': 'FAIL', 'noise_with_n': 'FAIL'}
            actual = {k: v.get('gate') for k, v in obj.items()}
            if actual != expected:
                errors.append('cpcv_gate self-test: unexpected gate status %s' % actual)
        except Exception as exc:
            errors.append('cpcv_gate self-test failed: %s' % exc)
    # 跨仓口径总控：仅当三仓处于同一工作区时对账，单仓克隆不误报
    reg_check = os.path.join(ROOT, 'scripts', 'check_master_registry.py')
    if os.path.isfile(reg_check) and os.path.isdir(os.path.join(ROOT, '..', 'butian')):
        try:
            out = subprocess.check_output(
                [sys.executable, reg_check], cwd=os.path.join(ROOT, 'scripts'),
                stderr=subprocess.STDOUT, timeout=120)
            if b'MASTER REGISTRY OK' not in out:
                errors.append('check_master_registry: unexpected output')
        except Exception as exc:
            errors.append('check_master_registry failed: %s' % exc)


if __name__ == '__main__':
    sys.exit(main())
