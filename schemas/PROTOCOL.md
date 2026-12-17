# Phase 2 输入输出协议

所有 JSON 以 UTF-8 写入，schema_version 为 "1.0"。CLI 从项目根运行，示例以 PowerShell 的 `& .venv/Scripts/python.exe tools/mcm.py` 开头。临时输出放在 `runs/<run-id>/`。每个产物记录 run_id、case_id、时间（含时区）、步骤状态、未决项及实际读取的输入路径和 SHA-256。路径以项目相对路径保存，项目外获准输入使用绝对路径。JSON Schema 与程序的语义检查共同组成合同。

| 输入或产物 | 文件与内容 |
| --- | --- |
| 人类题面 | 原始 Markdown 或文本。已有题面时记录原件路径和行号，禁止补造题意。 |
| 分析输入 | requirements-input.schema.json。Agent 或团队以原件为依据编写稳定 ID、题面约束、小问、验收标准、数据需求和歧义。 |
| 需求产物 | requirements.schema.json。保留小问和约束的行号及程序摘取的原文，同时保存便于阅读的 requirements.md。 |
| 数学实例 | instance.schema.json。设施选址为不可拆分需求与 per-unit 运输成本，流网络使用出流减入流等于供给，线性规划支持 min/max、le/eq/ge 和显式上下界，null 代表该方向无界。 |
| 模型产物 | model.schema.json。保存实例、清晰的数学模型正文 model_spec.md、假设、约束与需求映射、人工批准记录。pending 模型不能提交给求解。开发用合成测试仅可用 --dev-fixture 明示，且只能读 evals/dev/ 内实例。 |
| 求解产物 | solve.schema.json。保存原生状态、求解器与版本、耗时、种子或容差、候选解和目标、界与间隙。来源哈希同时检查实例与模型。 |
| 评审产物 | review.schema.json 和 review.md。保存严重度、证据位置、建议修复、独立验算状态及可复验细节。评审核对结果中的模型输入哈希。显式提供原始实例时，同时核对实例哈希及嵌入内容。 |

## 统一状态与失败

步骤状态为 `ok`、`partial`、`blocked`、`error`。数学状态为 `optimal`、`feasible`、`local_optimum`、`infeasible`、`unbounded`、`unknown`、`timeout`、`tool_unavailable`、`input_error`、`solver_error`。记录实际后端证据，纯输入校验或工具错误不附解。单独记 termination，可区分有效限时 incumbent 和没有 incumbent 的超时。相对间隙定义为 |可行目标 − 界| / max(1, |可行目标|)。仅在两者可用时记录。CP-SAT 的 UNKNOWN 不能仅凭设了时限解释为超时。当前线性或离散后端不会输出 `local_optimum`，该值留作跨工具语义。

当前可执行模型为有向整数最小费用流、整数系数的不可拆分设施选址，以及连续线性规划。整数成本允许最小费用流负值，两个离散模型采用显式数值范围防止整数溢出。LP 使用有限系数和显式容差。评审器对 B 小例穷举，对 D 做残量网络和容量割独立检查，对一般 LP 核算原始可行性和目标并在提供边际值时核验对偶证据。独立不可行或无界证据缺失时，保留待核验项。

`mcm.py validate <kind> <file>` 检查结构。实际步骤额外检查语义与跨文件证据。步骤产物在指定运行目录生成，已有相同名称时拒绝覆盖。校验失败返回非零。求解在可写的运行目录记录结构化错误。评审有重大错误或仅部分证据时，验收程序读取 verdict 判定。
