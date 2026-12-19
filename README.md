# 流动性角色与锚定价差理论

**Liquidity-Role and Anchor-Spread Theory**

**版本：v1.1.0（2026-12-20）** · **状态：研究稿 / 可证伪工作假说** · **私有研究仓库**

本仓库把短线交易研究中的理论成果单独成库，与交易执行代码和生产参数解耦。研究对象是可转债等 T+0 品种在开盘集合竞价、连续竞价与 10:30 退出之间的可执行收益边界：给定制度时点、流动性角色、跳空深度、成交方式与订单规模，哪一段价格差能够进入账户。

理论定位为可检验的中层理论，不是永久性市场定律，不构成收益保证或投资建议。当前所有实证来自 99 日分钟回测、3 日 3 秒 tick 与 6 笔实盘成交，样本有限，结论必须经过预注册的样本外检验。

## 核心命题

账户净收益恒等式：

\[
R_{\mathrm{net}}
=F\left[\frac{(1+r_o)(1-\delta_x)}{1+\delta_o}-1\right]-c.
\]

低开时定义跳空深度 \(g=P_{\mathrm{prev}}/P_o-1\)、入场楔子 \(\delta_o=P_f/P_o-1\)，写成 \(\delta_o=fg\)。盈亏平衡回收坐标为

\[
f^*(g)=\frac{1}{g}\left(\frac{1+r_o(g)}{1+c}-1\right).
\]

v1.1 证明其精确导数为

\[
\frac{df^*(g)}{dg}=\frac{r_o'(g)/(1+c)-f^*(g)}{g}.
\]

由此得到三条主线：

1. **深度脆弱性有条件。** 只有当 \(r_o'(g)/(1+c)<f^*(g)\) 时，深跳空才使边界更紧；若毛收益随深度上升足够快，结论反转。仿射基准 \(r_o=a+b g\) 下，\(f^*=A/g+B\)，曲线递减且凸，并留下正渐近线 \(B\)。
2. **执行误差与深度次模。** \(\partial^2 R/(\partial f\,\partial g)<0\)（\(fg<1\)）；同样的执行误差 \(f\) 在深跳空中代价更大，同样的深度在高 \(f\) 下也更致命。
3. **观测楔子与结构楔子分离。** 成交条件期望等于潜在期望加成交选择协方差除以成交概率；现行昨收限价只是执行前沿上的一个点，最优限价规则最大化 \(U(h)=p(h)R(h)-c_0(h)\)，不以楔子最小或成交率最高为标准。

## v1.1 新增内容

- **命题 9**：盈亏平衡回收坐标的导数与深度弹性。
- **命题 10**：执行表面的次模性及交叉偏导。
- **命题 11**：成交选择偏误的精确分解与识别设计。
- **命题 12**：执行前沿表示，把限价规则选择写成期望账户净收益最大化。
- **命题 13**：线性冲击下的退出容量边界 \(Q^*=D\max\{0,(\delta_x^{\max}-\delta_{x0})/\lambda\}\)。
- **H9–H12**：四条新可证伪预测与预注册口径。
- **v25 探索性校准**：476 笔样本上拟合 \(r_o=0.508+0.168g\)；按日聚类标准误 0.257，\(t=0.65\)，\(R^2=0.0028\)。斜率不显著，仅用于参数化演示，不能当作已证实规律。
- **勘误**：修正式（3.19）至（3.20）与附录 A.6 中退出折价因子的代数写法；v1.0 的实证数值不变。

## 阅读路径

| 顺序 | 文件 | 用途 |
|---|---|---|
| 1 | [理论精要 v1.1](theory/理论精要_v1.1_20261220.md) | 一页纸掌握 v1.1 的公式、校准与 H9–H12 |
| 2 | [理论 v1.1 研究稿](theory/流动性角色与锚定价差理论_v1.1_20261220.md) | 比较静态、识别、执行前沿、容量边界 |
| 3 | [理论 v1.0 专著](theory/流动性角色与锚定价差理论_v1.0_20261220.md) | 制度背景、文献坐标、命题 1–8、五组实证、预注册方案与附录 |
| 4 | [理论精要 v1.0](theory/理论精要_v1.0_20261220.md) | v1.0 核心结论对照 |
| 5 | [研究议程](ROADMAP.md) · [迭代协议](ITERATION_PROTOCOL.md) | 后续版本的门槛、证据等级与归档规则 |
| 6 | [版本记录](CHANGELOG.md) | 每次理论变动的理由、范围与验证结果 |

实证材料：`research/v22/`（v0.1 首分钟耗散）、`research/v23/`（v0.2 执行边界与实盘质量）、`research/v24/`（v1.0 tick 条件执行、虚拟价误差、容量）、`research/v25/`（v1.1 比较静态探索性校准）。历史工作稿：`docs/`。

## 目录结构

```text
.
├── README.md
├── VERSION
├── CHANGELOG.md
├── ROADMAP.md
├── ITERATION_PROTOCOL.md
├── CITATION.cff
├── theory/                 # 理论文本：精要、专著、研究稿
├── docs/                   # v0.1 / v0.2 历史工作稿
├── research/               # v22–v25 实证 JSON、样本与说明
├── desk/                   # 可复现脚本与轻量依赖
└── scripts/                # 仓库校验脚本（见 ITERATION_PROTOCOL.md）
```

## 复现

环境：Python 3.9，pandas、numpy、pyarrow。

```bash
export CB_MIN_PATH=/path/to/cb_min_all.parquet
export CB_TICK_PATH=/path/to/cb_tick_5d.parquet
python desk/theory_v1_tests.py       # 输出 research/v24/theory_extensions.json
python desk/theory_v1_1_tests.py     # 输出 research/v25/comparative_statics.json
python scripts/validate_repo.py      # 校验文档、JSON、脱敏与链接
```

仓库自带 `research/v24/live_auction_fills_sanitized.jsonl`，缺本机审计日志时 `theory_v1_tests.py` 自动回退到该文件。脚本只读数据，不修改生产 `main.py`，不连接实盘账户。

## 迭代机制

每次改动遵守 [ITERATION_PROTOCOL.md](ITERATION_PROTOCOL.md)：

1. 理论文本按版本号新增文件，旧版本原样保留；勘误写进新版本与 `CHANGELOG.md`。
2. 每条新命题必须标明证据等级：A 为可复核实证，B 为探索性校准，C 为分析推导或工作假说。不得把 B/C 写成已证实结论。
3. 每条可证伪预测必须写明样本、统计量、拒绝阈值与样本外切分；检验失败保留失败记录。
4. 推送前运行 `scripts/validate_repo.py`，检查公式定界符、编号引用、JSON 可解析、脱敏与版本一致性。

下一阶段见 [ROADMAP.md](ROADMAP.md)：v1.2 的重点是 20 日以上 tick、100 笔以上实盘审计、限价偏移反事实与 H9–H12 的样本外检验。

## 来源与边界

本仓库由私有策略库 `LOT-1/juejin-cb-auction` 的理论分支 `theory/v1-liquidity-role-anchor` 独立而来，后续理论迭代以本仓库为准。仓库内不包含交易账户、token、本机路径与订单敏感标识。引用格式见 [CITATION.cff](CITATION.cff)。

理论是工作假说，不构成投资建议或收益承诺；任何生产参数调整都必须经过独立回测、预注册检验与风控审查。