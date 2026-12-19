# lab：执行前沿实验台

本目录放解析/合成与实测实验脚本，用于检验理论命题的数值实现与机制边界。

## `frontier_lab.py`

- 读取 `research/v26/execution_frontier.json`，按命题 14 重写 v1.2 执行前沿的阈值与差距，核对符号一致性。
- 用固定种子的合成路径演示下边界 \(q=0\)、内点解与上边界解。
- 写出 `research/v27/simulation_lab.json`；只依赖 Python 3.9+ 与 NumPy。

```bash
python lab/frontier_lab.py
```

## `threshold_curves.py`

- 读取 `CB_MIN_PATH` 指向的 v1.2 同源分钟面板，重建 99 日 top5 样本（476 笔、97 个交易日）。
- 计算 11 个折价档的保本成交门槛、阈值差距、2000 次日聚类 bootstrap、分半分解、跳空分位、top3/5/10 与 5/10/15bp 成本敏感性，并执行 H15 方向迁移检验。
- 写出 `research/v28/threshold_curves.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。

```bash
export CB_MIN_PATH=/path/to/cb_min_all.parquet
python lab/threshold_curves.py
```

两个脚本的合成/实测参数边界见各自输出 JSON 与 `research/v27`、`research/v28` 说明；均不构成投资建议，也不修改生产参数。