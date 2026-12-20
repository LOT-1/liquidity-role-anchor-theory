# 投稿版论文：流动性角色、库存补偿与开盘锚定价差

**副标题**：中国可转债集合竞价的可执行边界  
**作者**：LOT-1（独立研究者）  
**日期**：2026年12月  
**篇幅**：24页，A4，XeLaTeX 排版

## 文件

- `liquidity_role_anchor_theory_article.pdf`：投稿版 PDF。
- `main.tex`：LaTeX 主文件；正文位于 `sections/`。
- `build_tables.py`：从 `../research/` 下公开派生 JSON 生成表 2–表 5 与图 1 数据。
- `generated/`：自动生成的 LaTeX 表格与数据文件。

## 编译

```bash
cd submission
python build_tables.py
latexmk -xelatex -interaction=nonstopmode -halt-on-error main.tex
```

需要 Python 3 与 TeX Live（含 ctex、pgfplots、threeparttable、natbib、booktabs）。

## 论文定位

这是一篇独立的投稿论文，不是 70 页长稿的压缩。全文只保留 6 个相互咬合的命题：

1. 可执行收益恒等式与执行楔子分解；
2. 锚定价差的信息—流动性分解；
3. 可执行前沿的保本成交门槛；
4. 流动性角色的信息时点约束；
5. 开盘折价的库存补偿模型；
6. 资本稀缺与深度补偿弹性（斜率与水平的区分）。

实证部分使用 99 日分钟路径、107 日桥接、2019—2026 年 558 只可转债的 423,983 个券日与六笔实盘成交审计。所有结果为探索性证据；价格路径净收益均按开盘价成交假设计算，未扣除实盘执行楔子。论文将四笔实盘低开订单平均 0.581% 的不利楔子与 99 日笔均 0.6263% 的路径净收益并置，明确把执行边界作为理论核心，而不是把它当作稳健性附录。

## 版本校验

- PDF SHA-256：`25AFB7F031F1EF60025230B957F6BCFAED7B7439808DCCB161DED0B1C02DA4EC`
- 页数：24
- 文件大小：544,358 bytes