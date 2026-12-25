# 预注册模板 v1（A 级证据前置）

每次新实验在**运行之前**复制本模板填写并追加到 `research/trial_ledger.csv`。
运行后再补写字段的，一律标为 `post_hoc`，不得计入 A 级证据。

## 1. 身份与试验计数

- `trial_id`：形如 `PREREG-20261225-001`
- `date`：预注册日期（北京时间）
- `n_trials_so_far`：截至本次运行，同一研究族已执行的所有参数/规则/模型变体总数。
  历史 v29→v45 已至少 18 个脚本版本，计数基线从 18 起，不得清零重计。
- 与既有命题关系：替代 / 扩展 / 特例 / 独立模块

## 2. 命题与口径（缺项不得运行）

- 假设（外生性、成交机制、锚的定义）：
- 符号与单位（收益、楔子用百分比；深度用元；时间用北京时间）：
- 适用市场与样本期：
- 数据来源、复权口径、PIT 可见性：
- 成交口径（`close_next` / `next_open` / `limit_price_fill` 选一或全报）：
- 成本口径（`commission_bp + transfer_bp + stamp_bp + slippage_bp` 四元组）：
- 容量约束与最低佣金：

## 3. 决策规则（运行前固定）

- 主统计量与拒绝阈值：
- 多重检验修正：显式输入 `n_trials` 运行 `lab/cpcv_gate.py`，要求
  `PBO < 0.05` 且 `DSR >= 0.95`；按日（或按日×行业）聚类 `t > 1.96`，
  块状 bootstrap 95% 区间不含 0。
- 稳健性三件套：参数邻域、前后半段、成本 0 / 10bp / 20bp 三档。
- 样本外切分：IS → 滚动 WFA → 锁定 OOS；OOS 参数冻结，不得回改。
- 灾难性否决条件（如最大回撤超过阈值即 FAIL）：

## 4. 结果留档

- 运行后写入 `outcome`：`PASS_CONFIRMED` / `FAIL` / `INCONCLUSIVE`；
  失败原预测不删除、阈值不回改。
- 附 `python lab/cpcv_gate.py --csv ... --n-trials ... --out ...` 的完整 JSON 报告。
