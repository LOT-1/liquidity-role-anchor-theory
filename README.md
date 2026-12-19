# 流动性角色与锚定价差理论

**Liquidity-Role and Anchor-Spread Theory**

**版本：v1.4.1 公开版（2026-12-20，学术排版版）** · **状态：可证伪工作假说** · **许可：文档 CC BY 4.0 / 代码 MIT**

本仓库研究可转债等 T+0 品种在开盘集合竞价、连续竞价与 10:30 退出之间的可执行收益边界：给定制度时点、限价规则、成交方式与订单规模，哪一段价格差能够真正进入账户。

理论定位为可检验的中层理论，不是永久性市场定律，不构成收益保证或投资建议。当前实证来自 99 日分钟样本（97 个交易日、476 笔）、4 日可推前收 tick（66 个低开候选）与 6 笔脱敏实盘成交；结论仍需预注册的样本外检验。

**学术排版版（v1.4.1）：** 全部理论命题、实证表格、三幅执行前沿/阈值曲线图、参考文献与复现附录已整理为 LaTeX 论文，见 [`paper/liquidity_role_anchor_theory.pdf`](paper/liquidity_role_anchor_theory.pdf) 与 [`paper/README.md`](paper/README.md)。论文理论内容对应 v1.4.0，不新增市场样本、不改变生产参数。

## 核心命题

账户净收益恒等式：

\[
R_{\mathrm{net}}
=F\left[\frac{(1+r_o)(1-\delta_x)}{1+\delta_o}-1\right]-c.
\]

低开时定义跳空深度 \(g=P_{\mathrm{prev}}/P_o-1\)、入场楔子 \(\delta_o=P_f/P_o-1\)，写成 \(\delta_o=fg\)。盈亏平衡回收坐标为

\[
f^*(g)=\frac{1}{g}\left(\frac{1+r_o(g)}{1+c}-1\right),
\qquad
\frac{df^*(g)}{dg}=\frac{r_o'(g)/(1+c)-f^*(g)}{g}.
\]

由此得到三条主线：

1. **深度脆弱性有条件。** 只有当 \(r_o'(g)/(1+c)<f^*(g)\) 时，深跳空才使边界更紧；若毛收益随深度上升足够快，结论反转。仿射基准 \(r_o=a+b g\) 下，\(f^*=A/g+B\)，曲线递减且凸，留下正渐近线 \(B\)。
2. **执行误差与深度次模。** \(\partial^2 R/(\partial f\,\partial g)<0\)（\(fg<1\)）；但样本中的负交叉差主要来自分母的代数结构，不能当作独立行为证据。
3. **观测楔子与结构楔子分离。** 成交条件期望等于潜在期望加成交选择协方差除以成交概率；限价规则应比较执行前沿 \(U(q)=E[W(q)F(q)]\)，不以楔子最小或成交率最高为标准。

v1.3 进一步给出执行前沿的边界判据（命题 14）。对折价 \(q=-h>0\)，令 \(p(q)\) 为成交概率、\(c\) 为单位成本、\(\mu=E[W(0)]\)、\(s(q)\) 为成交者条件净收益减去全候选假设均值，则

\[
U(q)-U(0)=p(q)\bigl[s(q)-s^*(q)\bigr],
\qquad
s^*(q)=\frac{\mu}{p(q)}-\frac{\mu+(1+c)q}{1-q}.
\]

折价 \(q\) 优于按开盘价成交，当且仅当 \(s(q)>s^*(q)\)。这是恒等式（C 级分析推导），不是经验发现；它说明边界解与内点解由同一阈值曲线决定，v1.2 的 \(h=0\) 只是该样本的参数点。

v1.4 把判据进一步化简为保本成交门槛：令 \(w_F(q)=E[W(q)\mid F(q)=1]\)，则

\[
g(q)=s(q)-s^*(q)=w_F(q)-\frac{\mu}{p(q)},
\qquad
q>0\text{ 更优}\iff w_F(q)>\frac{\mu}{p(q)}.
\]

跨样本前沿差可精确分解为 \(D_B-D_A=\bar p\,\Delta w_F+\bar w_F\,\Delta p-\Delta\mu\)，其中 \(D_i=U_i(q)-U_i(0)\)。在同一 99 日 top5 样本上，11 档 \(g(q)\) 全部为负，最接近 0 为 \(q=0.05\%\) 的 \(-0.5666\) 个百分点；2000 次日聚类 bootstrap 中所有档位 \(g<0\) 与 \(q=0\) 最优的比例均为 100%。

## 当前结果速览

| 对象 | 状态 | 关键数字 |
|---|---|---|
| H9 深度与毛收益线性斜率 | 未获支持（不稳定） | 全样本斜率 0.168（聚类 \(t=0.65\)）；前半 -0.338，后半 0.524，符号翻转 |
| H10 执行表面次模性 | 机械成立 | 交叉差 \(D(0,0.5)=-1.071\) 个百分点，区间 \([-1.190,-0.969]\) |
| H11 成交选择项 | 探索性支持 | \(h=-0.1\%\) 时选择项 -0.467 个百分点，区间 \([-0.648,-0.306]\)，恒等式误差 0 |
| H12 执行前沿内点最优 | 未获支持（边界解） | 99 日盘前协议最优 \(h=0\)，日均 0.552%（\(t=3.74\)）；4 日 tick 最优也在边界且整体为负 |
| H13 订单提交协议差异 | 未检验 | 已冻结预注册设计，待 100 笔以上匹配订单 |
| H14 退出时间窗容量 | 未检验 | 已冻结预注册设计；分钟代理显示容量是 \((Q,H,\rho)\) 可行面 |
| 命题 14 执行前沿边界判据 | 代数恒等式（C 级） | \(U(q)-U(0)=p(q)[s(q)-s^*(q)]\)；v1.2 的 11 个折价档全部 \(s(q)<s^*(q)\)，与组合日均差 11/11 同向 |
| 命题 15–16 保本门槛与差异分解 | 代数恒等式（C 级） | \(g(q)=w_F(q)-\mu/p(q)\)；\(D_B-D_A=\bar p\Delta w_F+\bar w_F\Delta p-\Delta\mu\) |
| v1.4 阈值曲线与 H15 | 探索性实证 / 退化一致 | 11 档 \(g<0\)、bootstrap 100% 为负、全部子样本最优 \(q=0\)；H15 符号 11/11 但等于恒负基线 |

v1.2.1 稳健性检查没有改变上述判断：限价取整、两跳缓冲、严格穿价、5/10/15bp 成本、前后半样本与剔除极端日下，\(h=0\) 仍优于负偏移；严格穿价下 \(h=-0.1\%\) 日均降至 -0.199%。H11 四个跳空分位的选择项均为负，中间分位最强。tick 推算前收在 2026-12-07、12-08、12-09 三日校验中，中位绝对误差均为 0bp。

v1.3 不新增真实市场样本。它把 v1.2 的执行前沿改写为阈值差距，并用固定种子的合成实验台演示三种解的形态：负选择下边界 \(q=0\)、高成交率内点解、深折价恢复上边界。合成参数全部是假设值，只用于验证恒等式与机制分类，不是校准或收益预测。H13/H14 的预注册门槛不变。

v1.4 回到同一份 99 日分钟面板估计 11 档阈值曲线并量化抽样不确定性：两半、四个跳空分位、top3/5/10 与 5/10/15bp 成本下最优全部为 \(q=0\)；top10 最近差距收窄到 \(-0.4765\) 个百分点但未翻转。事先登记的分半方向迁移 H15 两个方向均为 11/11，但测试集全负、恒负基线也是 11/11，属于退化一致，不作为有效支持。全部新实证仍为 B 级探索性证据。

## 阅读路径

| 顺序 | 文件 | 用途 |
|---|---|---|
| 0 | [LaTeX 学术版 PDF](paper/liquidity_role_anchor_theory.pdf) · [论文源码与构建说明](paper/README.md) | 一册读完全部命题 1–16、26 张表、3 幅图、参考文献与复现附录（对应 v1.4.0 理论内容） |
| 1 | [理论精要 v1.4](theory/理论精要_v1.4_20261220.md) | 一页纸掌握保本成交门槛、差异分解与实测结论 |
| 2 | [理论 v1.4 研究稿](theory/流动性角色与锚定价差理论_v1.4_20261220.md) | 命题 15–16、阈值曲线、bootstrap、分半分解与 H15 |
| 3 | [理论精要 v1.3](theory/理论精要_v1.3_20261220.md) | 命题 14、v1.2 核算与合成实验结论 |
| 4 | [理论 v1.3 研究稿](theory/流动性角色与锚定价差理论_v1.3_20261220.md) | 执行前沿边界判据的推导、核算、合成机制图与边界 |
| 5 | [公开精要 v1.2.2](theory/理论精要_v1.2.2_20261220.md) | v1.2 实证结论的一页纸入口 |
| 6 | [公开审阅与复现指南](docs/公开审阅与复现指南.md) | 复核清单、复现步骤与最值得质疑的识别假设 |
| 7 | [v1.2.1 审计与稳健性附注](theory/流动性角色与锚定价差理论_v1.2.1_附注_20261220.md) | 成本、成交规则、分位、分半与三日 tick 校验 |
| 8 | [理论 v1.2 研究稿](theory/流动性角色与锚定价差理论_v1.2_20261220.md) | H9–H12 样本内检验、执行协议差异与容量时间窗 |
| 9 | [理论精要 v1.2](theory/理论精要_v1.2_20261220.md) | v1.2 的一页纸版本，保留供版本对照 |
| 10 | [理论 v1.1 研究稿](theory/流动性角色与锚定价差理论_v1.1_20261220.md) | 命题 9–13、比较静态、识别、执行前沿与容量边界 |
| 11 | [理论 v1.0 专著](theory/流动性角色与锚定价差理论_v1.0_20261220.md) | 制度背景、文献坐标、命题 1–8、五组实证与附录 |
| 12 | [全面检查核验记录 v1.2.2](docs/全面检查核验记录_v1.2.2.md) | 公开仓库、复现哈希、数字口径与历史隐私扫描的核验结果 |
| 13 | [研究议程](ROADMAP.md) · [迭代协议](ITERATION_PROTOCOL.md) · [版本记录](CHANGELOG.md) | 后续门槛、证据分级与版本差异 |

实证材料：`research/v22/`（v0.1 首分钟耗散）、`research/v23/`（v0.2 执行边界与实盘质量）、`research/v24/`（v1.0 tick 条件执行、虚拟价误差、容量）、`research/v25/`（v1.1 比较静态探索性校准）、`research/v26/`（v1.2 执行前沿、选择分解、容量时间窗与 v1.2.1 稳健性）、`research/v27/`（v1.3 会计重写与合成实验台输出）、`research/v28/`（v1.4 阈值曲线、bootstrap 与 H15）。历史工作稿：`docs/`。

## 目录结构

```text
.
├── README.md
├── VERSION
├── CHANGELOG.md
├── ROADMAP.md
├── ITERATION_PROTOCOL.md
├── CITATION.cff
├── LICENSE.md              # 文档 CC BY 4.0；代码 MIT
├── theory/                 # 理论文本：公开精要、研究稿、专著
├── paper/                  # LaTeX 学术版：源码、生成表格、PDF 与构建说明
├── docs/                   # 公开审阅指南与 v0.1 / v0.2 历史工作稿
├── lab/                    # 执行前沿实验台（合成 + 分钟阈值实测）
├── research/               # v22–v28 实证 JSON、脱敏样本与说明
├── desk/                   # 可复现脚本与轻量依赖
└── scripts/                # 仓库校验脚本
```

## 复现

环境：Python 3.9，pandas、numpy、pyarrow。

```bash
export CB_MIN_PATH=/path/to/cb_min_all.parquet
export CB_TICK_PATH=/path/to/cb_tick_5d.parquet
export CB_AUDIT_PATH=/path/to/cb_auction_audit.jsonl

python desk/theory_v1_tests.py        # 输出 research/v24/theory_extensions.json
python desk/theory_v1_1_tests.py      # 输出 research/v25/comparative_statics.json
python desk/theory_v1_2_tests.py      # 输出 research/v26/execution_frontier.json
python desk/theory_v1_2_robustness.py # 输出 research/v26/robustness.json
python lab/frontier_lab.py            # 输出 research/v27/simulation_lab.json（无需行情文件）
python lab/threshold_curves.py        # 输出 research/v28/threshold_curves.json（需 CB_MIN_PATH）
python scripts/validate_repo.py       # 校验文档、JSON、论文、脱敏与链接
```

学术版论文的表格与 PDF 可独立重建（不需要原始行情文件）：

```bash
cd paper
python build_tables.py
latexmk -xelatex -interaction=nonstopmode -halt-on-error main.tex
```

`build_tables.py` 仅使用 Python 标准库，读取 `research/` 下 10 个公开 JSON，生成 26 张表、3 个绘图数据文件与 `paper/generated/manifest.json`。需要 TeX Live 2026（含 `ctex`、`pgfplots`、`booktabs`、`tcolorbox`、`hyperref` 等宏包）与 XeLaTeX；详细说明见 `paper/README.md`。

原始分钟、tick 面板与完整审计日志不随仓库公开；缺 `CB_AUDIT_PATH` 时 `theory_v1_tests.py` 自动回退到仓库自带的 6 笔脱敏成交样本 `research/v24/live_auction_fills_sanitized.jsonl`。脚本只读数据，不修改生产 `main.py`，不连接实盘账户。

## 版本脉络

| 版本 | 内容 |
|---|---|
| v1.0 | 账户恒等式、执行楔子、盈亏平衡边界、流动性角色与信息时点约束；命题 1–8、H1–H8 |
| v1.1 | 命题 9–13 与 H9–H12；补入退出折价公式勘误 |
| v1.2 | H9–H12 样本内检验、执行协议差异、容量时间窗与 H13/H14 预注册 |
| v1.2.1 | 审计与稳健性层：成本、成交规则、分位、分半、三日 tick 前收校验 |
| v1.2.2 | 公开版整理：公开精要、审阅指南、许可与仓库入口优化；不新增实证结论 |
| v1.2.3 | 全面检查核验：四脚本复算哈希一致、历史隐私扫描通过；修正成本表头“单边”误写为“总成本” |
| v1.3.0 | 命题 14 执行前沿边界判据、v1.2 数值会计重写、合成实验台（`lab/frontier_lab.py` 与 `research/v27`）；不新增真实市场样本 |
| v1.4.0 | 命题 15 保本成交门槛、命题 16 前沿差异三项分解、99 日阈值曲线实测、日聚类 bootstrap、分半/分位/候选池/成本敏感性与 H15 退化检验（`lab/threshold_curves.py` 与 `research/v28`） |
| v1.4.1 | 学术排版版：LaTeX 论文与可编译 PDF，整合命题 1–16、26 张自动生成表、3 幅图、18 条参考文献、完整复现附录；不新增实证结论（`paper/` 与 `build_tables.py`） |

## 迭代机制

每次改动遵守 [ITERATION_PROTOCOL.md](ITERATION_PROTOCOL.md)：

1. 理论文本按版本号新增文件，旧版本原样保留；勘误写进新版本与 `CHANGELOG.md`。
2. 每条新命题标明证据等级：A 为可复核实证，B 为探索性校准，C 为分析推导或工作假说。不得把 B/C 写成已证实结论。
3. 每条可证伪预测写明样本、统计量、拒绝阈值与样本外切分；检验失败保留失败记录。
4. 推送前运行 `scripts/validate_repo.py`，检查公式定界符、相对链接、JSON 可解析、脱敏与版本一致性。

下一阶段见 [ROADMAP.md](ROADMAP.md) 与 [预注册文件](research/v26/PREREGISTRATION.md)：确认性检验需要 20 日以上 tick、500 个候选券日、100 笔以上实盘成交、订单提交协议 A/B 与未成交反事实；在此之前不把探索性结果转成生产参数。

## 来源、许可与边界

本仓库由同一研究体系的策略研究分支拆分而来，后续理论迭代以本仓库为准；策略执行代码、账户与原始数据不在本仓库。仓库内不包含交易账户、持仓、token、本机路径与订单敏感标识。引用格式见 [CITATION.cff](CITATION.cff)，许可条款见 [LICENSE.md](LICENSE.md)。

理论是工作假说，不构成投资建议或收益承诺；任何生产参数调整都必须经过独立回测、预注册检验与风控审查。