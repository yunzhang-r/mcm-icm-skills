# 已有方案该怎么比

只比较同一条件下可同时实施的备选方案。先排除违反硬约束的结果，确认价格、单位、目标方向及可用信息一致。没必要把不同指标加权成一个总分。如果成本更低的计划需要更多部门协作，保留权衡，说明由谁取舍。

## 按实际问题选用

在项目根用 [compare](../../tools/compare.py) 读取项目内 UTF-8 CSV。下列[合成输入](../../evals/dev/split-fee.csv)来自[两仓算例](model-choice.md)，仅用于示范。每个费率比较整单配送 Whole 和只拆乙的 Share，分别最小化总成本和拆单片区数，同时单独按成本看先后顺序。

```powershell
& .venv/Scripts/python.exe -B tools/mcm.py compare --input evals/dev/split-fee.csv --min cost --min split_orders --parameter fee --rank-by cost --run-id fee-01
```

- **仅筛选非支配候选**。一组同情景数据可省略 `--parameter` 和 `--rank-by`。每个指标单写一次 `--min 列名` 或 `--max 列名`。例如最小化费用、最大化覆盖人数，用 `--min cost --max served`。不同情景不能混在一个前沿里。
- **多组观察**。`--parameter` 给出唯一变化的数值列。每个数值独立筛选。加 `--rank-by` 后按其中一列比较每对方案，适合数量较少、有稳定 ID 的候选。若有数千方案，先缩小需要解释的范围，避免输出大量无意义的两两组合。
- **输入口径**。每行需有唯一的方案名 `method`（组内唯一）、`status` 和全部指定指标。只接纳 optimal、feasible、fixed_feasible 和 local_optimum，先由团队核实可行性。超时即使带数值也默认排除。不填补缺失值。输入有 scenario_id、instance_sha256、repetition 或 seed 时，每列在组内须一致。重复实验先分层或按明确口径汇总，不能把多次运行当不同方案。文件需保留原始数据出处和单位。

## 输出如何解释

在新的 `runs/<run-id>/` 目录查阅下列文件。结果只代表所给候选和实际采样位置。

| 文件 | 读法 |
|---|---|
| decisions.csv | record 是输入数据行序号，从 1 开始。nondominated 表示没有其他可比行在所有指标上不差且至少一项更好。完全同值保留。dominated_by 给出一个支配者。excluded_status、excluded_metric 行保留供查缺。 |
| ranking.csv | 仅指定排序指标时产生。left 和 right 是方案名。relation 表示哪侧更好、同值 tie 或无法比较 gap。first_sample 和 last_sample 表示连续同结论采样点的首尾，samples 给出点数。相邻两个有效采样点直接反转时，previous_opposite_sample 与 first_sample 夹住顺序变化，不能直接断定中间存在唯一交点。 |
| comparison.json | 输入、代码和输出指纹，指标方向及状态计数。coverage 只说已提交的行有多少可用，不能证明所有方案和采样点齐全。 |

用十进制按输入值比较，不自动设容差。测量有噪声时先约定有效精度。任一指定指标缺失，该行在本次筛选与排序中都排除。若只需比较成本，单独使用 `--min cost`。缺失一方时出现 gap；若某费率两方都没有记录，工具无法得知这个采样点，应先按原计划补齐缺测行并标为 unknown。

**为什么同一份表有两个答案。** 费率 5 时两个方案的成本都为 16，单看费用打平。若减少拆单也是明确目标，整单少拆一次，因此支配另一个方案。低于 5 的三个采样点两者各有优势。恰好在 5 打平可由公式 $11+k=16$ 单独证明。泛用数据表没有这个保证。
