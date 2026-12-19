# lab：执行前沿实验台

本目录放不依赖行情原始文件的解析/合成实验脚本，用于检验理论命题的数值实现与机制边界。

## `frontier_lab.py`

- 读取 `research/v26/execution_frontier.json`，按命题 14 重写 v1.2 执行前沿的阈值与差距，核对符号一致性。
- 用固定种子的合成路径演示下边界 \(q=0\)、内点解与上边界解。
- 写出 `research/v27/simulation_lab.json`；只依赖 Python 3.9+ 与 NumPy。

```bash
python lab/frontier_lab.py
```

合成参数是假设值，不是市场校准，也不构成投资建议或收益证据。