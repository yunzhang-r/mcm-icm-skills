# 最小费用流

## 定义与关键公式

给定有向弧的非负有限容量 $U_e$、整数单位成本 $c_e$ 和节点整数净供给 $b_v$，最小化 $\sum_e c_e x_e$，满足 $0\le x_e\le U_e$ 及逐节点流量守恒。供给为正，需求为负，净供给之和为零。若存在可行流且容量、供给为整数，可取得整数最优流。

## 适用与不适用

适用于单商品、独立弧容量和可加总的单位成本。多商品共享容量、开启固定费用、递增计价和流量须整单运输的情形需要新模型。流量费率与总费用须区分。负弧成本在有限容量下可建模，但其业务含义和是否允许纯循环流应先确认。

## 求解器选择与常见错误

Phase 2 使用 OR-Tools SimpleMinCostFlow，对每个弧保留 ID、方向、容量和成本。核对是否要求满足全部供需，避免把部分流当成该模型的可行解。转换数据时检查供需符号、整数单位及范围。源汇之间有路也可能因为割容量不足而不可行。

## 独立验证

按原弧重算目标、上下界和所有节点平衡。若 $x_e<U_e$，加入容量 $U_e-x_e$、单位费用 $c_e$ 的正向残量弧。若 $x_e>0$，加入容量 $x_e$、单位费用 $-c_e$ 的反向残量弧。沿任一负费用有向环增流可降低成本。无负环时，可行流为最优，因为任何其他可行流的差都可分解为残量循环。不可行用流量投影的割或完整的小例穷举证实。

## 原始定位

- Google OR-Tools SimpleMinCostFlow 示例的 data、constraints 与 solve。提交 8dc64bbc69a739c55a2fa40a2ec5c18345acee7b，Apache-2.0。[原示例](https://github.com/google/or-tools) · [官方手册](https://developers.google.com/optimization/flow/mincostflow)
- MIT 6.854 课程 2021 讲义，Optimality Criteria，核对残量负环判据。附加公开来源仅引用，不分发正文。[课程讲义](https://courses.csail.mit.edu/6.854/21/Scribe/s10-minCostFlowAlg/s10-minCostFlowAlg.html)
