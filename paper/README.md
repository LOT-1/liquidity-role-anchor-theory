# 学术排版版：流动性角色与锚定价差理论

本目录是 `liquidity-role-anchor-theory` 公开仓库的 LaTeX 学术论文版本，文献版本为 **学术版 v1.5.0**，理论内容对应 **v1.5.0**。论文把 v1.0–v1.5 的全部命题、数据表、实验与复现说明按学术论文结构统一编排，**不改变任何生产参数**。

- 最终 PDF：[`liquidity_role_anchor_theory.pdf`](liquidity_role_anchor_theory.pdf)（A4，55 页；SHA-256 `a01886ff0979986595ccf8508e791455633d5dccccb8b1fb944585eb3f7c13c6`）
- 主源文件：[`main.tex`](main.tex)（XeLaTeX，`ctexart`，Fandol 中文字体）
- 表格生成器：[`build_tables.py`](build_tables.py)（仅 Python 标准库）
- 自动生成目录：[`generated/`](generated/)（31 张表、4 个绘图数据文件与 `manifest.json`）
- 章节源文件：[`sections/`](sections/)

## 论文结构

| 部分 | 文件 | 内容 |
|---|---|---|
| 封面、摘要与阅读约定 | `sections/frontmatter.tex` | 中英文摘要、关键词、证据状态与阅读说明 |
| 1 导论 | `sections/01_introduction.tex` | 三个失败、研究问题、边际贡献、证据分级 |
| 2 制度背景与文献坐标 | `sections/02_background.tex` | 集合竞价制度、执行成本、信息与流动性、可转债微观结构 |
| 3 理论框架 | `sections/03_theory.tex` | 命题 1–16、推论 15.1、全部证明与证据状态总表（含命题 17–18 索引） |
| 4 数据与实证设计 | `sections/04_data.tex` | 四类数据、基准口径、成交协议、统计方法、H1–H15 证据地图 |
| 5 早期证据 | `sections/05_early_evidence.tex` | 时间边界、6 笔实盘、深度脆弱性、退出容量、盘前信息时点 |
| 6 H9–H12 检验 | `sections/06_frontier_tests.tex` | 比较静态、次模性、成交选择、执行前沿与稳健性 |
| 7 保本门槛与阈值曲线 | `sections/07_threshold.tex` | 命题 14–16 实测、bootstrap、分半分解、分层与 H15 |
| 8 大样本日度检验与执行窗口桥接 | `sections/10_large_sample.tex` | 命题 17–18、H16–H20、2019–2026 日线面板与 107 日分钟桥接 |
| 9 讨论 | `sections/08_discussion.tex` | 统一解释、文献对话、替代解释、预注册议程与生产含义 |
| 10 结论 | `sections/09_conclusion.tex` | 结论、边界与后续研究优先级 |
| 参考文献 | `sections/references.tex` | 19 条文献（含 Fama–MacBeth 1973） |
| 附录 | `sections/appendix.tex` | 公式推导、成本边界表、术语表与复现索引 |

## 构建方法

依赖：Python 3.9（仅标准库）；TeX Live 2026（或同等版本），使用 `xelatex`、`ctex`、`pgfplots`、`booktabs`、`tabularx`、`longtable`、`tcolorbox`、`hyperref`、`microtype` 等。

在仓库根目录执行：

```bash
cd paper
python build_tables.py
latexmk -xelatex -interaction=nonstopmode -halt-on-error main.tex
```

说明：

1. `python build_tables.py` 读取 `../research` 下的 12 个公开 JSON，确定性输出 `generated/` 中的 31 张 `.tex` 表、4 个 `.dat` 绘图文件与 `manifest.json`（输出 35 个数据/表格对象 + manifest；仅使用相对路径，不写入仓库外文件）。
2. `latexmk -xelatex` 会编译 `main.tex` 并生成 `main.pdf`。仓库交付的最终 PDF 为复制后的 `liquidity_role_anchor_theory.pdf`；不要把 `.aux`、`.log`、`.xdv` 等中间文件提交到仓库（见 `.gitignore`）。
3. 只重建表格与校验哈希时，不需要原始分钟/tick 行情；只有重跑 `lab/threshold_curves.py`、`lab/large_sample_v29.py` 或 `desk/theory_v1_*.py` 才需要设置 `CB_DAILY_DIR`、`CB_MIN_PATH`、`CB_TICK_PATH`、`CB_AUDIT_PATH`。原始数据不随仓库公开。
4. `scripts/validate_repo.py` 会检查本目录必需文件、`manifest.json` 的输入/输出 SHA-256、PDF 存在性与 LaTeX 引用闭包。

## 数据与证据口径

论文的实证数字全部来自 `research/v22`–`v29` 公开 JSON；`build_tables.py` 只读取这些公开派生文件，不访问原始行情，不读取本机路径或账户信息。主要口径在论文第 4.3 节与第 8.1 节区分：

- 99 日分钟样本：2026-07-15 至 2026-12-08，99 个交易日（97 个有成交交易日）、476 笔；分钟触价是回测代理。
- 4 日 tick 样本：2026-12-07 至 2026-12-10，66 个低开候选；3 秒快照，忽略排队与部分成交。
- 实盘 6 笔：2026-12-14 两笔高开、2026-12-17 四笔低开；仅有脱敏成交价与数量，无 10:30 价格，因此只校准楔子位置。
- 8 年日线面板（v1.5）：2019-01-02 至 2026-12-18，558 只可转债、423,983 个券日、1,932 个交易日；开盘到收盘为代理，扣 10bp，不等同于 10:30 执行。
- 107 日分钟桥接（v1.5）：2026-07-01 至 2026-12-08，1 分钟 K 线，4,655 个候选券日、525 笔 top5；与八年日线不可混为同一收益序列。

证据分级保持原仓库标准：C 级为代数恒等式/分析推导；B 级为同源样本探索性证据；A 级为独立可复现实证（当前尚无）。论文不构成收益承诺或投资建议。

## 可复现哈希

`generated/manifest.json` 记录生成器、12 个输入 JSON 的 `sources_sha256` 与 35 个输出文件的 `outputs_sha256`。核验方式：

```bash
cd paper
python build_tables.py
python ../scripts/validate_repo.py
```

重新运行生成器后，`generated/` 下文件与 `manifest.json` 应逐字节一致（仅换行符按平台一致生成）。