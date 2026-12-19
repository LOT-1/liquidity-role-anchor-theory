# research/v27：执行前沿实验台输出

对应理论：v1.3《执行前沿的边界判据与合成实验台》。

## 文件

- `simulation_lab.json`：由 `lab/frontier_lab.py` 生成，包含三部分：
  1. `proposition`：命题 14 的符号、恒等式与阈值公式；
  2. `real_data_accounting_check`：对 `research/v26/execution_frontier.json` 的会计重写，11 个折价档与组合日均差符号 11/11 一致；
  3. `synthetic_regimes` 与 `synthetic_regime_map`：固定随机种子的合成路径实验，演示下边界、内点解与上边界解。
- 本说明。

## 复现

```bash
python lab/frontier_lab.py
```

脚本只读取 `research/v26/execution_frontier.json`，不依赖分钟/tick 原始文件或本机路径，输出确定性 JSON（固定随机种子 20261220 起）。

## 证据等级与边界

- 命题 14 是代数恒等式：C 级（分析推导），本身不是经验发现。
- `real_data_accounting_check` 是对既有 v1.2 公开数值的 C 级核算重写；其最大数值误差 \(6.5\times10^{-6}\) 来自源 JSON 百分比字段的四位小数舍入。
- `synthetic_regimes` 与 `synthetic_regime_map` 是 C 级合成演示，参数全部为假设值；不是对真实市场的校准、回测或收益预测，不能用于生产参数。
- 确认性检验门槛不变，见 `research/v26/PREREGISTRATION.md`。