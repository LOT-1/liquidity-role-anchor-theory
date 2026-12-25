# coding=utf-8
"""跨仓口径单一事实来源对账（MASTER REGISTRY）。

从三仓实际源码/数据读取常量，与 research/MASTER_REGISTRY.json 逐项比对；
任何漂移都会返回非零退出码并列出差异，避免「文档改了、代码没改」或反之。
"""
import csv
import importlib.util
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
THEORY = os.path.join(ROOT, "liquidity-role-anchor-theory")
BUTIAN = os.path.join(ROOT, "butian")
JUEJIN = os.path.join(ROOT, "juejin-cb-auction-public")
REG = os.path.join(THEORY, "research", "MASTER_REGISTRY.json")


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


def main():
    reg = json.load(open(REG, encoding="utf-8"))
    errs = []
    checks = []

    def eq(label, got, want):
        close = (isinstance(got, (int, float)) and isinstance(want, (int, float))
                 and abs(float(got) - float(want)) < 1e-6)
        if got != want and not close:
            errs.append("%s: got=%r want=%r" % (label, got, want))
        else:
            checks.append(label)

    # 1. butian 成本与风险预算
    em = load_module(os.path.join(BUTIAN, "butian2", "execution_model.py"), "em")
    c = reg["butian"]["cost_bp"]
    eq("butian.legacy_bp", em.LEGACY_ROUND_TRIP_BP, c["legacy_round_trip"])
    eq("butian.explicit_post_bp", em.CostModel().round_trip_bp("2026-01-01"), c["explicit_post_20230828"])
    eq("butian.explicit_pre_bp", em.CostModel().round_trip_bp("2023-01-01"), c["explicit_pre_20230828"])
    ms = load_module(os.path.join(BUTIAN, "butian2", "market_state.py"), "ms")
    eq("butian.risk_multiplier", ms.TIER_MULTIPLIER, reg["butian"]["risk_tier_multiplier"])

    # 2. butian PIT 与 P2 样本
    pit_path = os.path.join(BUTIAN, reg["butian"]["pit"]["file"])
    with open(pit_path, encoding="utf-8") as f:
        pit_rows = list(csv.DictReader(f))
    eq("butian.pit_rows", len(pit_rows), reg["butian"]["pit"]["rows"])
    eq("butian.pit_codes", len({r["code"] for r in pit_rows}), reg["butian"]["pit"]["codes"])
    qg = open(os.path.join(BUTIAN, "butian2", "quality_gate.py"), encoding="utf-8").read()
    if '"point_in_time": False' not in qg or '"pit_check"' not in qg:
        errs.append("butian.quality_gate: point_in_time/pit_check metadata missing")
    else:
        checks.append("butian.quality_gate_metadata")
    if not os.path.exists(os.path.join(BUTIAN, "research", "p2_empirical_summary.md")):
        errs.append("butian.p2_summary_missing")
    else:
        checks.append("butian.p2_summary")

    # 3. theory 试验账本与门控
    with open(os.path.join(THEORY, "research", "trial_ledger.csv"), encoding="utf-8-sig") as f:
        ledger = list(csv.DictReader(f))
    if len(ledger) < reg["liquidity-role-anchor-theory"]["historical_trials_floor"]:
        errs.append("theory.trial_ledger: fewer than declared historical trials")
    else:
        checks.append("theory.trial_ledger")
    out = subprocess.check_output(
        [sys.executable, os.path.join(THEORY, "lab", "cpcv_gate.py"), "--self-test"],
        cwd=THEORY, text=True, encoding="utf-8")
    gates = json.loads(out)
    expected = {"good_with_n": "PASS", "no_n_trials": "FAIL", "noise_with_n": "FAIL"}
    if any(gates.get(k, {}).get("gate") != v for k, v in expected.items()):
        errs.append("theory.cpcv_gate self-test unexpected: %s" % {
            k: gates.get(k, {}).get("gate") for k in expected})
    else:
        checks.append("theory.cpcv_gate")

    # 4. juejin 三口径与隐私门禁
    ec = load_module(os.path.join(JUEJIN, "desk", "execution_caliber.py"), "ec")
    eq("juejin.reference_annual_pct", ec.REFERENCE_ANNUAL_PCT,
       reg["juejin-cb-auction-public"]["execution_reference_annual_pct"])
    for k, v in reg["juejin-cb-auction-public"]["execution_wedge_pp"].items():
        eq("juejin.wedge_" + k, ec.wedge_report()[k]["total_execution_wedge_pp"], v)
    pv = open(os.path.join(JUEJIN, "desk", "validate_public_repo.py"), encoding="utf-8").read()
    if "real account" not in pv or "real holding security code" not in pv:
        errs.append("juejin.privacy_rules_missing")
    else:
        checks.append("juejin.privacy_rules")

    if errs:
        print("MASTER REGISTRY DRIFT (%d):" % len(errs))
        for e in errs:
            print("  -", e)
        return 1
    print("MASTER REGISTRY OK: %d checks" % len(checks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
