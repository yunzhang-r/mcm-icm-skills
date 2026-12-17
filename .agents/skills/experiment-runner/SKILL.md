---
name: experiment-runner
description: 设计和运行基线对比、单因素扫描、容量或需求扰动、压力与鲁棒性实验、蒙特卡洛复跑和有条件的 Morris/Sobol 敏感性分析。适用于同一模型多情景或同一任务多方法的证据比较。只求一次解、只清洗数据或独立审计已有结论时使用对应 Skill。
---

# 实验设计与执行

从最可能改变结论的不确定性出发。只问设计时说明比较对象、可见信息和判断依据即可。给定结果表可直接分析，必要时用[比较工具](../../../knowledge/methods/compare-decisions.md)核对非支配候选、并列与缺测。

选择能区分不同解释的检验。比较方案要对齐基线、单位、可用信息与预算。按决策时点区分已固定的动作和允许调整的部分，避免[事后信息](../../../knowledge/methods/model-choice.md)泄漏。参数来源与关键范围交团队确认。按需看[实验设计与改参复用](../../../knowledge/methods/experiment-study-design.md)。

实际运行保留输入版本、代码、参数、种子、停止条件、逐次结果和失败记录。配对比较核对相同情景与种子，只有双方都有可比解才算目标差，报告有效对数。重复固定输入不能当成独立随机样本。用原始结果复算关键比较，需验证复现性时参见[复放](../../../knowledge/methods/experiment-reproduction.md)。

## 选用现有命令时

按[协议与脚本授权](references/protocol.md)调用项目 `tools/mcm.py`，保留计划、清单、指标、日志和复跑入口。

- `experiment` 逐情景重求解。CSV 的 seed 对应 scenario_seed，求解器实际用种看 solver_seed 及其来源。
- `fixed-stress` 仅验证基准决策。原方案失败不能断言情景无解。命令见[使用指南](../../../docs/SKILL_USAGE_GUIDE.md)。
- `sensitivity` 的 Morris/Sobol 接口要求独立、有限均匀的连续输入与确定性响应，采样顺序必须匹配。相关输入或随机响应应另选适用方法，见[敏感性分析](../../../knowledge/methods/experiment-sensitivity.md)。
