# Phase 3 增量接口

## 兼容性

Phase 2 的 analyze、model、solve、review 命令、实例类型、制品名称与七个 JSON Schema 不变。Phase 3 新增独立命令和各自的版本化制品。运行目录继续以 run-id 隔离。路径与 SHA-256 描述实际使用的输入，调用所在项目采用相对路径。

## 通用建模和求解

对于已有适配器，继续按 [Phase 2 协议](PROTOCOL.md)交接。一般混合整数线性模型可提交 [milp-instance v1.0](milp-instance.schema.json)。data 的 variables、objective、constraints 按同一变量顺序排列。变量的 integer 为 true 时在显式下界和上界内取整数。binary 可用 0、1 界表达。null 表示该方向无界；系数必须有限。行使用 le、eq、ge；目标使用 min/max。限制为线性系数结构，暂不接受半连续或半整数变量。

`mcm.py milp --instance PATH --run-id ID` 与原 solve 分开。对于真实模型记录 --approved-by 和 --approval-note。--dev-fixture 仅适用于 evals/dev 内的合成例。命令保存与 Phase 2 相同形状的 solve_result.json 和 solver-log.txt。solve_result.json 的 kind 为 mixed-integer-linear，状态映射依据 HiGHS 原生结果。后端求解状态与独立审查状态分别保存。

`mcm.py review-milp --instance PATH --result PATH --run-id ID` 核对实例指纹、变量域、约束与目标。全整数有界且笛卡尔积不超过 100,000 的例子，用十进制输入对应的精确有理数穷举。混合连续或大例缺独立证书时保持部分核验。可行候选与全局结论分别评审。超出预设接口的模型，保留人工确认的规格、实例、代码、命令和独立判据，采用本任务需要的工具，并注明实际测试过的范围。

[HiGHS MILP 参数与结果语义](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.milp.html)

## 数据交接

`mcm.py data --plan PATH --run-id ID` 接收 [data-plan v1.0](data-plan.schema.json)。计划为原始来源和清洗策略建立 ID。每列可规定类型、源与目标单位、换算因子、缺值和异常规则。CSV、Excel 和行记录 JSON 作为原始输入。产出 [data-manifest v1.0](data-manifest.schema.json)、data_dictionary.md、sources.md、cleaned_data/、references.bib、data.log、计划快照和复放脚本。可选 [书目快照](data-citation-snapshot.schema.json)以出版方或注册方元数据为证。数据本地处理独立于联网，未完成检索保存在清单中。

## 实验与评审交接

`mcm.py experiment --plan PATH --run-id ID` 接收 [experiment-plan v1.0](experiment-plan.schema.json)。命令预先登记场景、参数路径、基准、种子及执行预算。同一场景和重复中的方法使用同一实例快照和种子。phase2 通过已有求解入口运行，baseline 指开发内置可行策略或相应状态，script 需明确审核和 --allow-scripts。独立脚本只按 [trial 协议](experiment-trial.schema.json)交接，不受理运行任意外部指令的配置。每次试验的结果、日志、输入哈希与汇总出现在 [experiment-manifest v1.0](experiment-manifest.schema.json)对应的运行目录。

`mcm.py sensitivity --plan PATH --run-id ID --allow-scripts` 依据 [独立输入灵敏度方案](experiment-sensitivity.schema.json)运行 SALib Morris 或 Sobol。只在方案能支持独立均匀连续输入、可解释范围和确定性单一响应时采用。记录采样矩阵、输出行对应、版本、种子及置信区间。依赖输入或部分失败另行解释，不能删除失败样本后重算公式。

`mcm.py review-data`、`review-experiment`、`review-sensitivity` 接收 --manifest 和 --run-id，输出原有 review v1.0 结构。Reviewer 可独立重读已授权证据并定位不一致，未知的来源真实性、参数依据或证明保留部分核验。正式结论由团队确认。
