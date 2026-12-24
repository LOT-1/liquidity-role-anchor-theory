# lab：执行前沿实验台

本目录放解析/合成与实测实验脚本，用于检验理论命题的数值实现与机制边界。

## `etf_factor_v37.py`

- 读取 `ETF_DATA_DIR` 指向的 ETF 日线目录（`SHSE_`/`SZSE_` 前缀的 CSV）。
- 在 16 只 ETF、2019-07 至 2026-12 上比较买入持有、60/40、等权、200 日均线趋势、12-1 动量、双动量、逆波动率、波动率目标与趋势风险平价；输出子区间、年度收益、平均持仓、0/5/10/20bp 成本敏感性与收盘调仓/次日开盘执行敏感性。
- 写出 `research/v37/etf_factor_v37.json`；依赖 Python 3.9+、NumPy、pandas。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
export ETF_DATA_DIR=/path/to/etf_csv_dir
python lab/etf_factor_v37.py --data-dir "$ETF_DATA_DIR" --out research/v37/etf_factor_v37.json
```

## `etf_universe_v38.py`

- 读取 `ETF_DATA_DIR` 或 `--data-dir` 指向的 ETF 日线目录（`SHSE_`/`SZSE_` 前缀的 CSV，包含 `open`、`close`、`volume` 等列）。
- 在 178 只 ETF（143 只存活、35 只退市或停止交易）、2019-08-01 至 2026-12-07（1,782 个交易日）上，按动态流动性资格（上市满 200 日且 20 日中位成交额不低于 2,000 万元）检验 `BH300`、`60_40`、`EW`、`TREND`、`MOM3`、`DUALMOM`、`VOLRP`、`VT_EW`、`TREND_VT`、`TREND_RP`、`TREND_RP_CAP`、`TREND_RP_CLASS50`、`TREND_RP_CLASSEQ`；使用月末信号、次日开盘执行与 5bp 单边成本。
- 输出类别资金份额、活跃只数、活跃只数份额、子区间、1,000 万/2,000 万/5,000 万门槛敏感性、143 只存活样本对比、v37 十六只池对比、成本敏感性与 5% 日均成交额容量代理。
- 写出 `research/v38/etf_universe_v38.json`；依赖 Python 3.9+、NumPy、pandas。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
export ETF_DATA_DIR=/path/to/etf_csv_dir
python lab/etf_universe_v38.py --data-dir "$ETF_DATA_DIR" --out research/v38/etf_universe_v38.json
```

## `limit_up_execution_v39.py`

- 读取 `--data` 指向的 A 股日线面板（`code`、`date`、`open`、`close`、`high`、`low`、`volume`、`amount`、`pct`、`isST`），默认 `data/panel.parquet`。
- 识别 2022-01-01 至 2026-12-16 的收盘封板样本，计算纸面收盘到收盘、隔夜缺口、开盘后收益、T+1 开盘到开盘与 T+1 到收盘收益；按连板高度、年份、板块、开盘缺口、流动性与成本分组，执行 10 日移动块 bootstrap。
- 次日开盘涨幅达到涨停阈值减 0.6 个百分点时视为开盘封板，标记不可买并单独统计。
- 写出 `research/v39/limit_up_execution_v39.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/limit_up_execution_v39.py --data data/panel.parquet --out research/v39/limit_up_execution_v39.json
```

## `limit_up_state_v40.py`

- 读取与 v39 同源的 A 股日线面板（需要 `open`、`close`、`high`、`low`、`volume`、`amount`、`turnover`、`pct`、`isST`），默认 `data/panel.parquet`。
- 在信号日收盘构造事前状态：`pre20`（前 20 日涨幅）、`dist_high60`（距前 60 日最高价）、信号日换手率、成交额/前 20 日均值、全市场涨停家数；按连板高度与六个状态维度统计 T+1 可执行收益的事件均值、日度均值、$t$ 值与事件—日度楔子。
- 复算缺口链恒等式 $1+R^{oo}=(1+R^{cc})(1+G_{t+2})/(1+G_{t+1})$ 的数值误差；对首板 5×5 网格与候选角落报告年份、板块、成本敏感性、10 日块 bootstrap 与信号数—收益相关系数；另用过去 120 个交易日的信息确定 `pre20` 与 `n_lu` 阈值，给出滚动阈值诊断。
- 写出 `research/v40/limit_up_state_v40.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/limit_up_state_v40.py --data data/panel.parquet --out research/v40/limit_up_state_v40.json
```

## `limit_up_seal_v41.py`

- 读取与 v39/v40 同源的 A 股日线面板，沿用同一信号与可买定义；用信号日 OHLC 识别一字板、开盘涨停后开板与盘中封板三种封板形态（阈值 0.999）。
- 输出全样本、可买、不可买、首板全部与首板可买五组统计；计算成交条件选择恒等式 $\mathbb{E}[R\mid I=1]-\mathbb{E}[R]=\mathrm{Cov}(I,R)/P$ 的两端与误差；给出日内对照、10 日块 bootstrap 与 0.995/0.999/0.9995/1.0 阈值敏感性。
- 写出 `research/v41/limit_up_seal_v41.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/limit_up_seal_v41.py --data data/panel.parquet --out research/v41/limit_up_seal_v41.json
```

## `limit_up_strength_v42.py`

- 读取与 v39–v41 同源的 A 股日线面板，沿用同一信号与可买定义；在盘中封板样本内用低点深度、开盘到收盘涨幅与当日振幅的等权分位秩构造封板强度指数 $S\in[0,1]$（三个代理两两相关 0.90–0.996）。
- 输出强度五分位与十分位的成交率、纸面收益、次日缺口、再下日缺口、事件均值与日度均值；给出首板切片、三个单代理多空差、10 日块 bootstrap、分年结果、开盘涨停后开板深度四分位、成交概率与 T+1 收益的日度截面回归，以及五个强度组的选择恒等式核对。
- 写出 `research/v42/limit_up_strength_v42.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/limit_up_strength_v42.py --data data/panel.parquet --out research/v42/limit_up_strength_v42.json
```

## `strategy_league_v43.py`

- 读取与 v39–v42 同源的 A 股日线面板（需要 `open`、`close`、`high`、`low`、`volume`、`amount`、`pct`、`turnover`、`isST`），默认 `data/panel.parquet`；样本为 2022-01-01 至 2026-12-16，剔除 ST、停牌与上市未满 60 日的行。
- 在 t 日收盘构造十三种常见战法信号：20 日动量前 5%、放量突破 20 日新高、5 日超跌前 5%、布林下轨回归、RSI14 超卖、MACD 金叉、缩量回踩 60 日线、首板打板、首板次日回调低吸、涨停后弱转强、爆量追涨、低波动前 20%、低换手前 20%。
- 统一按 t+1 开盘买入、t+2 或 t+6 开盘卖出计算一日与五日可执行收益；t+1 开盘达到涨停价视为买不到；输出信号数、可买率、日度等权均值、日聚类 t 值、相对全市场等权超额、10 日块 bootstrap 与分年结果。
- 写出 `research/v43/strategy_league_v43.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/strategy_league_v43.py --data data/panel.parquet --out research/v43/strategy_league_v43.json
```

## `strategy_edge_v44.py`

- 读取与 v39–v43 同源的 A 股日线面板（需要 `open`、`high`、`low`、`close`、`amount`、`turnover`、`pct`、`isST` 等列），默认 `data/panel.parquet`；样本为 2022-01-01 至 2026-12-16，剔除 ST、停牌、上市未满 60 日的行，并剔除单日绝对涨跌幅超过 25% 的除权异常记录及其前 60 日、后 6 日窗口。
- 同时构造 `pstd20`（20 日收盘价标准差）、`vol20`（20 日收益率标准差）、`turn1`（信号日换手）与 `turn20`（20 日平均换手），并按 20% 分位形成低组与综合防守组；统计定义相关性、日度重叠 cohort 超额、10 日块 bootstrap、5×5 双重排序、Fama-MacBeth 截面回归（NW lag 5）、成交额分层、周频可执行组合、成本敏感性、分年结果与 5% ADV 容量估算。
- 写出 `research/v44/low_risk_premium_v44.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。

```bash
python lab/strategy_edge_v44.py --data data/panel.parquet --out research/v44/low_risk_premium_v44.json
```

## `limit_up_path_v45.py`

- 读取与 v39–v44 同源的 A 股日线面板，默认 `data/panel.parquet`；复用 v39 的涨停信号与 t+1 可买定义、v40 的状态面板与字段、v41 的一字板口径，样本为 2022-01-01 至 2026-12-16、1,200 个交易日、63,175 个完整信号。
- 在 t 日收盘后把首板与全样本分为水下长阳、水上短阳、水上长阳、一字板、开盘涨停后开板五类；计算 mae5、mfe5、close5_ret、exec5（t+1 开盘买入、t+6 开盘卖出）、跌破前低、跌破信号日低点、连续两日放量出逃事件、事件后 `post3_ret`、Fama-MacBeth 截面回归（M1 事前状态、M2 加封板日流动性）、日期固定效应回归、10 日块 bootstrap、事件退出规则、一字板前低止损、时间分段与成本敏感性。
- 写出 `research/v45/limit_up_path_v45.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。公开仓库不含原始行情；全部为 B 级探索性结果，不修改生产参数。`abovewater_short` 阈值取全样本水上盘中封板样本 `close/open - 1` 中位数 8.87%，属于样本内描述性切分。

```bash
python lab/limit_up_path_v45.py --data data/panel.parquet --out research/v45/limit_up_path_v45.json
```

## `frontier_lab.py`

- 读取 `research/v26/execution_frontier.json`，按命题 14 重写 v1.2 执行前沿的阈值与差距，核对符号一致性。
- 用固定种子的合成路径演示下边界 $q=0$、内点解与上边界解。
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

## `large_sample_v29.py`

- 读取 `CB_DAILY_DIR` 指向的 2019–2026 可转债日线 CSV 目录，并在设置 `CB_MIN_PATH` 时叠加 107 日分钟重叠样本。
- 严格滞后构造跳空、5 日动量、20 日均额、昨日涨跌与振幅特征；输出日聚类 bootstrap、复合分 top5 年度/子期/成本/阈值敏感、分位与 Fama–MacBeth、topN、被否决的事前流动性闸门，以及分钟 10:30–收盘窗口偏差与时间路径。
- 写出 `research/v29/large_sample_daily.json` 与 `research/v29/minute_bridge.json`；依赖 Python 3.9+、NumPy、pandas、pyarrow。
- 公开仓库不含原始行情；日线代理只覆盖开盘到收盘，不能替代 10:30 执行窗口。

```bash
export CB_DAILY_DIR=/path/to/data_cb2
export CB_MIN_PATH=/path/to/cb_min_all.parquet
python lab/large_sample_v29.py
```

## `large_sample_v30.py`、`cb_minute_lib.py` 与 `exit_geometry_v30.py`

- `large_sample_v30.py`：按生产 `_universe` 口径改用昨收 `pre_close` 90–250 元过滤，重算 2019–2026 年基础复合分 top5、纯深度低开 top5、权重候选与 2,000 次随机选券安慰剂；写出 `research/v30/large_sample_v30.json`。
- `cb_minute_lib.py`：v30 公开分钟面板与 RRST/打分镜像库；`exit_geometry_v30.py` 在同一 99 日、476 笔生产镜像 top5 上比较固定退出时钟、止损、止盈、组合规则、移动止损、时点判定、首分钟弱势退出与权重 × RRST 交互；写出 `research/v30/exit_geometry_v30.json`。

```bash
export CB_DAILY_DIR=/path/to/data_cb2
export CB_MIN_PATH=/path/to/cb_min_all.parquet
python lab/large_sample_v30.py
python lab/exit_geometry_v30.py
```

## `pressure_state_v31.py` 与 `state_dependence_v32.py`

- `pressure_state_v31.py`：读取 `CB_MIN_PATH`，重建 99 日、476 笔 10:30 基线 top5，检验首分钟/前 5 分钟卖压对 09:31 后收益的预测、延迟 5 分钟买入代价、市场压力交互与首分钟收益分组；写出 `research/v31/pressure_state_v31.json`。
- `state_dependence_v32.py`：读取 `CB_DAILY_DIR`，构造开盘可见压力指数（负跳空广度、市场平均跳空、前 5 日市场收益、前 20 日市场波动，扩展窗口至少 60 日），检验压力对基础/纯深度低开相对候选带等权超额、rank IC 与年度稳健性的影响；写出 `research/v32/state_dependence_v32.json`。

```bash
export CB_DAILY_DIR=/path/to/data_cb2
export CB_MIN_PATH=/path/to/cb_min_all.parquet
python lab/pressure_state_v31.py
python lab/state_dependence_v32.py
```

## `fundamental_split_v33.py`

- 读取 `CB_DAILY_DIR`（可转债日线）、`CB_STOCK_DIR`（按六位股票代码命名的正股日线）与 `CB_STOCK_MAP`（默认 `research/v33/cb_stock_map.csv`）。
- 用正股开盘跳空 $u$ 代理隔夜基本面修正，检验 H25：控制 $u$ 前后低开深度 $A$ 的 Fama–MacBeth 系数变化、 $A\times u$ 交互项，以及按 $u$ 五等分后的组内 top5 毛收益、同组候选带等权与相对超额。
- 写出 `research/v33/fundamental_split_v33.json`；依赖 Python 3.9+、NumPy、pandas。公开仓库不含原始行情。

```bash
export CB_DAILY_DIR=/path/to/data_cb2
export CB_STOCK_DIR=/path/to/stocks
export CB_STOCK_MAP=/path/to/cb_stock_map.csv
python lab/fundamental_split_v33.py
```

## `fundamental_split_v34.py`

- 与 v33 同构，但读取全样本：985 只转债、900 只正股（补齐 427 只被本地缓存漏掉的转债与 371 只正股）与 `research/v34/cb_stock_map.csv`（985 行）。补齐部分来自新浪日线，转债成交额用 `volume × (high + low) / 2` 近似；样本期 2019-01-02 至 2026-12-18，Fama–MacBeth 1,696 个交易日。
- 写出 `research/v34/fundamental_split_v34.json`；公开仓库不含原始行情。

```bash
export CB_DAILY_DIR=/path/to/cb_full
export CB_STOCK_DIR=/path/to/stocks_full
export CB_STOCK_MAP=/path/to/research/v34/cb_stock_map.csv
python lab/fundamental_split_v34.py
```

## `disagreement_anchor_v35.py`

- 读取与 v34 相同的 `CB_DAILY_DIR`、`CB_STOCK_DIR`、`CB_STOCK_MAP`（默认 `research/v35/cb_stock_map.csv`，985 行）。
- 构造 $D=A+u$ 与 $B=|D|$；检验 M6–M10（控制 $A$ 后 $B$ 的系数、同时含 $A,u,B$、 $A\times B$ 与 $u^2$）、按 $B$ 五等分的前 3/5/10 只双排序、各 $B$ 组内 $A$ 的条件斜率、有符号 $D$ 对照与年度稳健性。
- 写出 `research/v35/disagreement_anchor_v35.json`；公开仓库不含原始行情。全部为收盘锚定 B 级探索性证据。

```bash
export CB_DAILY_DIR=/path/to/cb_full
export CB_STOCK_DIR=/path/to/stocks_full
export CB_STOCK_MAP=/path/to/research/v35/cb_stock_map.csv
python lab/disagreement_anchor_v35.py
```

## `anchor_elasticity_v36.py`

- 读取与 v34/v35 相同的 `CB_DAILY_DIR`、`CB_STOCK_DIR`、`CB_STOCK_MAP`（默认 `research/v35/cb_stock_map.csv`，985 行）；无原始行情时需显式设置 `CB_STOCK_DIR` 与 `CB_STOCK_MAP`。
- 构造两种事前股权暴露代理：每日横截面去中位数的价格水位 $pc_c=(P_{t-1}-\mathrm{median})/10$，以及过去 60 日（至少 40 个观测）转债日收益对对应正股日收益的滚动 Beta（整体滞后一日、截断到 $[0,1.5]$），并以 120 日（至少 80 个观测）做窗口稳健性。
- 检验价格分层与 Beta 分层下 $u$、 $A$、 $B$ 的异质斜率（加控制 $A$、`mom5`、`log(prev_amt20)`、`prev_range`）、价格/Beta 五等分、2×2 双排序前 5 只相对超额、年度稳健性，以及 $u_{\mathrm{eff}}=\lambda u$、 $D_{\mathrm{eff}}=A+\lambda u$、 $B_{\mathrm{eff}}=|D_{\mathrm{eff}}|$ 的 FM $R^2$ 与双排序比较。
- 写出 `research/v36/anchor_elasticity_v36.json`；公开仓库不含原始行情。全部为收盘锚定 B 级探索性证据。

```bash
export CB_DAILY_DIR=/path/to/cb_full
export CB_STOCK_DIR=/path/to/stocks_full
export CB_STOCK_MAP=/path/to/research/v35/cb_stock_map.csv
python lab/anchor_elasticity_v36.py
```

全部脚本的合成/实测参数边界见各自输出 JSON 与 `research/v27`、`research/v28`、`research/v29`、`research/v30`、`research/v31`、`research/v32`、`research/v33`、`research/v34`、`research/v35`、`research/v36`、`research/v37`、`research/v38`、`research/v39`、`research/v40`、`research/v41`、`research/v42`、`research/v43`、`research/v44`、`research/v45` 说明；均不构成投资建议，也不修改生产参数。