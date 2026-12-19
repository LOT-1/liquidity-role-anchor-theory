# research/v28：阈值曲线、bootstrap 与分半检验

对应理论：v1.4《保本成交门槛、前沿差异分解与阈值曲线实测》。

## 文件

- `threshold_curves.json`：由 `lab/threshold_curves.py` 生成，包含：
  - `full`：99 日 top5（476 笔、97 个交易日）11 个折价档的 \(p\)、\(w_F\)、\(m\)、\(s\)、\(s^*\)、差距 \(g=w_F-\mu/p\) 与 \(U(q)-\mu\)；
  - `halves`：按 2026-09-22 切分的前后半结果与命题 16 三项分解；
  - `gap_quartiles_h`、`top_n`、`cost_sensitivity`：跳空四分位、top3/5/10 与 5/10/15bp 的描述性切分；
  - `bootstrap`：97 个交易日整群重采样 2000 次的 95% 区间与 \(q=0\) 最优比例；
  - `H15_sign_transfer`：前→后与后→前的符号迁移、恒负基线与相关性。
- 本说明。

## 复现

```bash
export CB_MIN_PATH=/path/to/cb_min_all.parquet
python lab/threshold_curves.py
```

依赖 Python 3.9、numpy、pandas、pyarrow，以及 v1.2 同源分钟面板；不依赖 tick、实盘日志或本机固定路径。随机种子固定为 20261220。

## 证据等级与边界

- 全样本、分半、分位、候选池宽度与成本结果均来自同一段 99 日样本，属于 B 级探索性证据。
- bootstrap 只对交易日整群抽样，不覆盖分钟触价模型误差、制度变化与券池漂移。
- H15 两个方向均为 11/11 但等于恒负基线，属于退化一致，不作为有效支持。
- 不修改生产参数；确认性检验门槛见 `research/v26/PREREGISTRATION.md`。