# 实验输入与输出

通过项目根运行 `tools/mcm.py experiment --plan <计划 JSON> --run-id <新标识>`。输入结构见 [experiment-plan.schema.json](../../../../schemas/experiment-plan.schema.json)，运行记录见 [experiment-manifest.schema.json](../../../../schemas/experiment-manifest.schema.json) 与 [experiment-trial.schema.json](../../../../schemas/experiment-trial.schema.json)。计划中 dev-fixture 只用于 evals/dev/ 的合成实例。其余实例写入团队确认人及确认理由。时限以秒计，包括子进程启动。当前单批次最多 128 个方法试验。

情景使用数字 JSON Pointer 指向原实例中可扰动字段。当前路径支持 B 型容量、开站成本、每单位线路成本及客户需求，D 型弧容量、成本以及节点净供需，LP 目标系数、右端项、约束系数和有限变量界。整数模型 set、add、scale 后四舍六入五成双；均匀抽样使用闭整数区间。每个情景重复中的所有方法共用输入指纹与种子；Phase 2 求解器有独立的确定性设置。

## 独立脚本

只执行团队已审查的项目内 Python 脚本。调用时显式添加 `--allow-scripts`。脚本必须解析 `--instance <合成情景 JSON>` 与 `--seed <整数>`，并在 stdout 输出完整的单个 JSON 对象。必要的说明写 stderr。输出包含 `outcome`、`objective`、`solution` 及可选 `detail`。解和目标共同给出；未取得候选时保留 null。可参考 [自有合成枚举脚本](../../../../evals/dev/phase3-experiment/small-facility-enum.py)。只有确有证明时才可用 optimal 或 infeasible，贪心失败只能保留 unknown。运行日志保留 stderr、返回码和时限结果。

## 全局敏感性

命令为 `tools/mcm.py sensitivity --plan <计划 JSON> --run-id <新标识> --allow-scripts`。计划结构见 [experiment-sensitivity.schema.json](../../../../schemas/experiment-sensitivity.schema.json)。只支持声明有依据的独立均匀、有限连续输入与确定性响应。脚本解析 `--samples <设计文件>` 和 `--seed <整数>`，接受 `parameters` 和按行排列的 `samples`，将 `{"values":[...]}` 写为 stdout。返回每行有限标量且保持顺序。见 [合成解析验收](../../../../evals/dev/phase3-experiment/linear-response.py)。

主要文件为 sensitivity_plan.json、samples.json、responses.json、sensitivity_indices.csv、sensitivity_manifest.json、sensitivity_report.md 与日志。失败时保留已获得的证据，不生成误导性的指数。
