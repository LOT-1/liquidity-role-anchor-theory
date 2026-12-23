# 实证材料索引

本目录是理论文本的证据层，按研究批次保存 JSON、脱敏样本与口径说明。所有收益均为历史样本结果，不构成收益承诺。

| 目录 | 对应理论 | 主要内容 | 证据等级 |
|---|---|---|---|
| `v22/` | v0.1 | 首分钟耗散、入场时点敏感性、锚定回收曲线 | B（探索性，可复算历史样本） |
| `v23/` | v0.2 | 99 日执行边界、GAP_LO 扫描、实盘成交质量、盘前覆盖 | B（探索性，可复算历史样本；实盘仅 6 笔） |
| `v24/` | v1.0 | 3 日 tick 条件执行四分位、虚拟价误差、10:30 五档容量、实盘订单规模 | B（探索性，tick 仅 3 日）/ C（容量静态下界） |
| `v25/` | v1.1 | 476 笔毛收益-深度仿射拟合与边界几何校准 | B（探索性，斜率不显著） |
| `v26/` | v1.2 / v1.2.1 | H9–H12 样本内复核、限价路径选择分解、执行前沿边界解、容量时间窗、4 日 tick 对照；v1.2.1 成本、成交规则、分位、分半与三日 tick 前收校验 | B（探索性，99 日可复算历史样本；路径与 tick 为同源探索） |
| `v27/` | v1.3 | 命题 14 的 v1.2 数值会计重写与固定种子合成实验台；不含新真实市场样本 | C（分析推导与合成演示） |
| `v28/` | v1.4 | 99 日 top5 阈值曲线实测、2000 次日聚类 bootstrap、分半/跳空分位/top3-5-10/成本敏感性、命题 16 分解与 H15 方向迁移 | B/C（同源分钟样本的探索性证据；H15 退化一致） |
| `v29/` | v1.5 | 2019–2026 可转债日线大样本（558 只、423,983 券日）、107 日分钟桥接、IC/FM、topN 与妙想 MCP 交叉核验 | B（探索性长样本，收盘代理） |
| `v30/` | v1.6 | 生产昨收口径八年复算、2,000 次安慰剂、权重 × RRST 交互、99 日退出几何与 40 日预注册 | B（探索性；预注册自 2026-12-21 起） |
| `v31/` | v2.1 | 99 日分钟压力实验：首分钟/前 5 分钟卖压与 09:31 后修复、延迟 5 分钟买入、压力状态交互与首分钟收益分组 | B（97 日单一半年探索性） |
| `v32/` | v2.1 | 八年日线压力状态检验：压力指数、五分位、Newey–West 斜率、中位高低组、分项纯深度超额与年度稳健性 | B（1,808 交易日探索性，收盘代理） |
| `v33/` | v2.2 | 基本面修正与流动性折价分割：558 只转债、529 只正股、423,983 券日、1,428 个 Fama–MacBeth 交易日；命题 24 的小样本先行检验 | B（探索性，收盘代理） |
| `v34/` | v2.3 | 全样本复核与生存者偏差校正：补齐 427 只转债与 371 只正股至 985 只转债、900 只正股；746,436 券日、87,406 个 Fama–MacBeth 券日、1,696 个交易日；H25 主检验 | B（探索性，收盘代理） |
| `v35/` | v2.4 | 分歧锚边界检验：绝对股债分歧 $B=\|A+u\|$ 的 Fama–MacBeth 回归、五等分双排序（前 3/5/10 只）、组内 $A$ 条件斜率、有符号 $D$ 对照与年度稳健性；H30a/H30b/H30c | B（探索性，收盘代理；分组事后选择） |
| `v36/` | v2.5 | 锚定弹性异质性：价格水位与 60/120 日滚动 Beta 两种股权暴露代理， $u$、 $A$、 $B$ 的异质斜率与 2×2 双排序、 $B_{\mathrm{eff}}=\|A+\lambda u\|$ 比较与年度稳健性；H31a–H31d、H32 | B（探索性，收盘代理；Beta 窗口敏感；H32 事后登记） |
| `v37/` | v2.8 | 阅读经验到 ETF 实验：16 只 ETF、行情 2019-07 至 2026-12、收益 1,782 日、10 种配置/趋势/动量/风险预算规则、子区间、0–20bp 成本与次日开盘执行敏感性 | B（探索性；接口前复权未独立审计；当前存续 ETF 幸存者偏差；基准收盘调仓偏乐观） |
| `v38/` | v3.0 | 宽基 ETF 稳健性与权重映射：178 只 ETF（143 只存活、35 只退市或停止交易）、2019-08 至 2026-12、1,782 日、动态流动性、次日开盘执行、5bp 成本、类别资本与活跃只数分解、退市样本与门槛敏感性、bootstrap 与静态容量 | B（探索性；非预注册；接口前复权未独立审计；容量为 5% 日均成交额代理） |
| `v39/` | v3.1 / v3.1.1 | 涨停接力执行边界（v3.1.0 与 v3.1.1 共用；v3.1.1 只重述与订正文献，数字与 JSON 不变）：2022-01 至 2026-12、5,222 只股票、1,200 个交易日、67,375 次收盘封板、63,175 个完整信号；纸面收益、隔夜缺口、开盘后收益、T+1 开盘到开盘、连板高度、缺口分桶、年份与成本敏感性、bootstrap | B（探索性；非预注册；日线面板无法识别封单与盘中开板；开盘价成交为乐观假设；未独立审计分红与退市覆盖） |

## 证据等级

本表证据等级与根 README 及 `scripts/validate_repo.py` 保持一致。本仓库当前没有 A 级确认性结论。

- **A**：预注册后的独立样本外确认；可用于生产参数评估。
- **B**：探索性结果：数据、脚本与口径齐全，数字可从原始面板复算并经多种稳健性检验，但没有独立确认样本；不得作为确认性证据或直接用于生产参数。
- **C**：代数恒等式、会计定义、比较静态、合成校准或工作假说，见 `theory/`。

旧表曾把“可复算历史样本”写作 A 级，已统一改为 B 级；该修订只涉及表述口径，不改变任何 JSON、样本、系数或既有结论。

## 复现与数据

原始分钟、tick 面板与实盘日志不进入仓库。设置 `CB_MIN_PATH`、`CB_DAILY_DIR`、`CB_TICK_PATH`、`CB_AUDIT_PATH` 后运行：

```bash
python desk/theory_v1_tests.py
python desk/theory_v1_1_tests.py
python desk/theory_v1_2_tests.py
python desk/theory_v1_2_robustness.py
python lab/frontier_lab.py
python lab/threshold_curves.py
python lab/large_sample_v30.py
python lab/exit_geometry_v30.py
python lab/pressure_state_v31.py
python lab/state_dependence_v32.py
python lab/fundamental_split_v33.py
python lab/fundamental_split_v34.py
python lab/disagreement_anchor_v35.py
python lab/anchor_elasticity_v36.py
ETF_DATA_DIR=/path/to/etf_csv_dir python lab/etf_factor_v37.py --data-dir "$ETF_DATA_DIR" --out research/v37/etf_factor_v37.json
ETF_DATA_DIR=/path/to/etf_csv_dir python lab/etf_universe_v38.py --data-dir "$ETF_DATA_DIR" --out research/v38/etf_universe_v38.json
python lab/limit_up_execution_v39.py --data data/panel.parquet --out research/v39/limit_up_execution_v39.json
```

`v24/live_auction_fills_sanitized.jsonl` 只保留 `t`、`symbol`、`fill_px`、`fill_vol` 四个字段，供缺少本机日志时回退。v22/v23 的脚本与 JSON 保留了原策略库口径；其中依赖本机路径的脚本已改为环境变量。若缺少原始数据，脚本会报错而不是伪造输出。