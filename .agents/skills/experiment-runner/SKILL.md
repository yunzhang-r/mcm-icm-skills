---
name: experiment-runner
description: 设计和运行基线对比、单因素扫描、容量或需求扰动、压力与鲁棒性实验、蒙特卡洛复跑和有条件的 Morris/Sobol 敏感性分析。适用于同一模型多情景或同一任务多方法的证据比较。只求一次解、只清洗数据或独立审计已有结论时使用对应 Skill。
---

# 实验执行

只需设计实验时，交代比较对象、信息条件与判断标准即可。实际运行可直接从已有模型、实例和方案开始。团队确认关键假设、参数范围和正式结论。

已有多方案结果时，可用 [compare](../../../knowledge/methods/compare-decisions.md) 筛选非支配候选，查找排序变化、并列和缺测。只分析给定表即可，不重新运行求解器。

1. 先定待测结论和指标口径。用同样约束、信息和预算比较基线与优化方案。写清参数、单位、扰动理由、配对种子和停止条件。局部扫描只改变一项；联合压力与随机情景单列，情景范围由可核的来源或合成假设支持。
2. 现有模型优先调用 Phase 2 求解器；可用开发基线或团队已审的独立 Python 脚本。按 [实验协议](references/protocol.md) 配置计划，从项目根调用 `.venv/Scripts/python.exe tools/mcm.py experiment --plan ... --run-id ...`。有独立脚本才显式授权。单次运行可对比不同方法，不需重读题面。
3. 保存 experiment_manifest.json、experiment_plan.md、metrics.csv、experiment_report.md 及逐试验记录、复跑入口和日志。检查同一配对使用同一情景 SHA-256。区分可行、已证最优、不可行、未知、超时和错误。只在双方有候选解时计算对应目标差，并保留有效对数。定量比较用原始结果复算。
4. 若独立、有限均匀的连续输入和确定性响应成立，才用 `sensitivity` 入口。Morris 用匹配网格，Sobol 用匹配的有序采样与分析。相关输入、缺失响应或证据不足时报告适用性问题。必要时按实际条件设计替代实验并披露验证范围。
5. 用新的运行标识复跑，核查参数、种子、输入哈希、状态及目标值。失败时保存错误和未完成项，可在新运行中调整预先定义的参数或预算。避免用小样本外推结论。

按需读取 [基线与压力情景](../../../knowledge/methods/experiment-study-design.md)、[全局敏感性](../../../knowledge/methods/experiment-sensitivity.md) 或 [复现](../../../knowledge/methods/experiment-reproduction.md)。实际验收见 [测试](../../../tests/test_experiment.py)。

## 重新求解与固定方案复核

先确认扰动在决策前还是决策后可见。若只能在中途调整，区分事先决定的动作和能重排的部分。可参照[提前发货反例](../../../knowledge/methods/model-choice.md)检查是否用了未来信息。

- `experiment` 在每个情景重新求解，试验 JSON 中 `scenario_seed` 是情景或重复的标签，`solver_seed` 及 `solver_seed_source` 另记原生设置或外部传参。CSV 的 `seed` 仍是前者。固定输入不因重复种子自动变成随机样本。
- `fixed-stress --plan <plan> --model <nominal-model> --result <nominal-result> --run-id <id>` 仅检查已保存的基准决策。方案失败写约束证据，不推断情景模型不可行。判断新最优性需另给数学依据或重新求解。只改一个参数时，参看[哪些结果需要更新](../../../knowledge/methods/experiment-study-design.md#只改了一个参数哪些结果需要更新)。
