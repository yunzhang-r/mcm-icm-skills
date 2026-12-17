# 美赛 Skills 使用指南

可以直接提问、交一张表或指定一个 Skill。下文的文件清单与命令用于对应工具，讨论思路和局部修改可直接作答。选法由题意决定，关键取舍和正式结论交团队确认。

例如，问“两个站净流出一样，什么信息能帮我们分出先后？”可以先判断汇总遗漏了什么，再决定是否需要计算。[用借还顺序检验并列](STATION_REPLAY.md)展示了一个无需新增求解器的做法。若只要想法，答到能验证该想法即可。

## 1. 复现项目环境

在项目根目录打开 PowerShell，使用 Python 3.12。已有项目虚拟环境时可直接从依赖检查开始。

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements-lock.txt
& .\.venv\Scripts\python.exe -m pip check
& .\.venv\Scripts\python.exe tools/environment_smoke.py
```

[版本锁](../requirements-lock.txt)对应 Windows x64 上的 Python 3.12。其他平台可参照[快速开始](../README.md)使用[直接依赖](../requirements.in)。环境检查覆盖 HiGHS、CP-SAT、最小费用流及 NetworkX。若求解状态为 `tool_unavailable`，请先查 `solver-log.txt`。

## 2. 在 Codex 独立调用

从项目根启动 Codex，并用一句自然语言描述任务。需要指定入口时，把对应的 `$skill-name` 放在请求中。提供所需输入即可调用单步。

| Skill | 自然语言示例 | 使用对应命令时的输入与输出 |
| --- | --- | --- |
| `problem-analyzer` | “只拆解这份题面，给出原文行号、硬约束和待确认项。” | 题面和依据原文整理的需求草稿。输出 `requirements.md`、`requirements.json`。 |
| `mathematical-modeler` | “为这个选址实例列变量、目标和容量约束，等我确认分配假设。” | 实例，可附需求与模型草稿。输出 `model_spec.md`、`model.json`。 |
| `optimization-solver` | “求解这个已批准的最小费用流模型，报告状态、总费用和已有界。” | 已批准的 `model.json`。输出 `solve_result.json`。 |
| `reviewer` | “独立核算模型与结果，验证容量、目标和最优性证据。” | `model.json`、`solve_result.json`，可附原始实例。输出 `review.json`、`review.md`。 |
| `data-researcher` | “核对这张表的主键、来源、单位与缺失记录。” | 有清洗计划时可生成数据清单、字典与清洗表。 |
| `experiment-runner` | “改变容量，分别比较固定方案和重新求解。” | 对照计划和基准解，输出情景指标或压力检查结果。 |
| `scientific-plotter` | “比较两种排序，保留并列和缺测。” | 指标表，可输出 PDF、SVG 与 PNG。 |
| `paper-writer` | “给评委写摘要，给运营者写一段备忘。” | 已核验的结果、证据与适用范围，需要时编译 LaTeX。 |

显式调用示例为 `$problem-analyzer 只分析 evals/dev/b-facility-basic.md，提取可追溯约束，勿建模。`

需要参考时查[知识索引](../knowledge/index.csv)。结构、参数和状态定义见[公共协议](../schemas/PROTOCOL.md)。可通过 `mcm.py validate <kind> <file>` 做格式初筛。CLI 执行的数值或结构检查与 Codex 的 Skill 发现测试分别记录。

## 3. 复跑开发用例

B 型是不可拆分的带容量设施选址。实例中的配送费按单位数量给出，目标应乘该需求量。D 型是有向整数最小费用流，供给以正号表示。以下使用合成开发数据。为每次复跑换未使用的 `--run-id`，并同步修改下游命令及计划中的路径，各步骤产物保存在 `runs/<run-id>/`。

### B 型设施选址

```powershell
$py = '.\.venv\Scripts\python.exe'
$id = 'phase2-b'
& $py tools/mcm.py analyze --source evals/dev/b-facility-basic.md --draft evals/dev/b-facility-basic-requirements-input.json --run-id $id
& $py tools/mcm.py model --instance evals/dev/b-facility-basic.json --requirements "runs/$id/requirements.json" --draft evals/dev/b-facility-basic-model-input.json --dev-fixture --run-id $id
& $py tools/mcm.py solve --model "runs/$id/model.json" --run-id $id
& $py tools/mcm.py review --model "runs/$id/model.json" --result "runs/$id/solve_result.json" --instance evals/dev/b-facility-basic.json --run-id $id
```

### D 型最小费用流

```powershell
$py = '.\.venv\Scripts\python.exe'
$id = 'phase2-d'
& $py tools/mcm.py analyze --source evals/dev/d-flow-basic.md --draft evals/dev/d-flow-basic-requirements-input.json --run-id $id
& $py tools/mcm.py model --instance evals/dev/d-flow-basic.json --requirements "runs/$id/requirements.json" --draft evals/dev/d-flow-basic-model-input.json --dev-fixture --run-id $id
& $py tools/mcm.py solve --model "runs/$id/model.json" --run-id $id
& $py tools/mcm.py review --model "runs/$id/model.json" --result "runs/$id/solve_result.json" --instance evals/dev/d-flow-basic.json --run-id $id
```

将每个步骤输出视为下一步的输入。步骤遇到输入错误时，先修正其报告的项，再继续。独立使用可从任一步开始，直接传入符合协议的文件。`--dev-fixture` 只用于 `evals/dev/` 的合成实例。一般实例先生成待确认模型，团队确认后用新的运行 ID 重建，传入真实的 `--approved-by NAME` 与 `--approval-note TEXT`，按需带入同一份需求及模型草稿。求解预算可按后端语义设置 `--time-limit SECONDS`。

先看 `solve_result.json` 的统一状态、原生状态、终止原因和候选解，再看 `review.json` 的裁定、问题与证据。可行解、最优解和终止原因分开解释。对 B 小例，核对独立穷举的目标。对 D，核对流守恒、容量、目标及残量最优性或不可行割。将团队批准的正式结论与这些证据回链。更多案例见[开发集说明](../evals/dev/README.md)。

## 4. 数据与实验

可用 `& .venv/Scripts/python.exe tools/environment_smoke_phase3.py` 检验 Excel、Morris 和 Sobol 的依赖。独立核对已完成的结果时用 `reviewer`。

### 数据清洗与来源

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py tools/mcm.py data --plan evals/dev/phase3-data/plan.json --run-id guide-data-01
& $py tools/mcm.py review-data --manifest runs/guide-data-01/data_manifest.json --run-id guide-data-review-01
& $py runs/guide-data-01/clean_data.py guide-data-replay-01
```

在计划中登记数据的真实、代理、估计或合成类别，以及单位、规则、原件和许可。已有授权且网络可达时，保存发布方的响应、元数据和下载命令，本地入口可使用这些快照离线重做。未完成检索会保留。书目匹配验证标题、作者、年份和 DOI，引用对应的正文主张需另核原文。复放需保留最初的快照路径并换运行 ID。

### 实验、压力情景和灵敏度

运行带 `--allow-scripts` 的命令前先核对计划中引用的[合成响应脚本](../evals/dev/phase3-experiment/linear-response.py)。

```powershell
& $py tools/mcm.py experiment --plan evals/dev/phase3-experiment/b-plan.json --run-id phase3-experiment-b
& $py tools/mcm.py experiment --plan evals/dev/phase3-experiment/d-plan.json --run-id phase3-experiment-d
& $py tools/mcm.py review-experiment --manifest runs/phase3-experiment-d/experiment_manifest.json --run-id guide-experiment-d-review-01
& $py tools/mcm.py sensitivity --plan evals/dev/phase3-experiment/morris-plan.json --run-id phase3-morris --allow-scripts
& $py tools/mcm.py sensitivity --plan evals/dev/phase3-experiment/sobol-plan.json --run-id phase3-sobol --allow-scripts
& $py tools/mcm.py review-sensitivity --manifest runs/phase3-sobol/sensitivity_manifest.json --run-id guide-sobol-review-01
```

查看 metrics.csv 和逐次结果，分别解释最优、仅有可行解、不可行、未知与超时。对比方法时保持实例、目标和配对种子一致。只对已审查的项目脚本使用 --allow-scripts。Sobol 和 Morris 使用指定采样算法，相关输入和随机响应需要替代分析设计。固定种子可复现输入与目标，耗时会随运行环境变化。

### 通用 MILP 和自主实现

```powershell
& $py tools/mcm.py milp --instance evals/dev/phase3-milp/set-cover.json --dev-fixture --run-id guide-milp-01
& $py tools/mcm.py review-milp --instance evals/dev/phase3-milp/set-cover.json --result runs/guide-milp-01/solve_result.json --run-id guide-milp-review-01
```

合成集合覆盖例预期目标为 5，独立枚举 16 个候选。一般模型须保留真实的 --approved-by 和 --approval-note。如果缺少适配器，交给求解 Skill 按已确认的模型选择可靠工具并单独验证，保留代码、参数、命令、原生状态和证书。协议新增字段和独立接口见 [Phase 3 交接规范](../schemas/PHASE_3_PROTOCOL.md)。

## 5. 科研图与论文

八个 Skill 可以独立使用。请 Codex 根据现有结果作图使用 `scientific-plotter`。撰写、修改或编译论文使用 `paper-writer`。新实验用 `experiment-runner`，独立核查已完成的图表和论文用 `reviewer`。也可用带 `$` 的 Skill 名显式调用。

### 重新优化与固定方案

用第 3 节的 D 型基准解进行固定方案检查，与第 4 节的 `phase3-experiment-d` 重新求解结果比较。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B tools/mcm.py fixed-stress --plan evals/dev/phase3-experiment/d-plan.json --model runs/phase2-d/model.json --result runs/phase2-d/solve_result.json --run-id phase4-fixed-d
```

新试验 JSON 中 `scenario_seed` 记录情景或重复标签，`solver_seed` 和 `solver_seed_source` 记录内部设置或外部参数证据。沿用的指标表 `seed` 属于情景。固定方案检查直接读名义方案，不执行优化器。违反约束时查看 `fixed_stress.json` 的位置、超限量和证据。

### 绘图、论文及核验

先运行第 3 节的两个示例、第 4 节的 B、D 实验及 Morris、Sobol 分析，再运行上面的固定方案检查。查看[绘图计划](../evals/dev/phase4/figure-plan.json)和[论文计划](../evals/dev/phase4/paper-plan.json)中的输入路径。后两条命令还需要 Tectonic、pdftoppm 和 TeX 缓存。

```powershell
& $py -B tools/mcm.py plot --plan evals/dev/phase4/figure-plan.json --run-id phase4-final-figures
& $py -B tools/mcm.py review-figures --manifest runs/phase4-final-figures/figure_manifest.json --run-id guide-figure-check
& $py -B tools/mcm.py paper --plan evals/dev/phase4/paper-plan.json --run-id guide-paper
& $py -B tools/mcm.py review-paper --manifest runs/guide-paper/paper_manifest.json --run-id guide-paper-check
```

新目录首次离线编译需要已有的项目 Tectonic 缓存，默认 `runs/phase4/tectonic-cache`，也可用 `--cache` 指向已核准的缓存。在宿主授权下首次执行 `paper --fetch`，之后去掉该选项离线复跑。系统无需全局安装 LaTeX，`tectonic` 与 `pdftoppm` 必须可从 PATH 调用。复用运行 ID 前保留既有证据，建议给每次新运行新的 ID。

图表输出含 PDF、SVG、PNG，以及图注、源数据选择器和哈希。论文构建保存 TeX、引用、PDF、已登记定量证据和每页 PNG。先看自动核验结果，再逐图逐页确认遮挡、灰度辨识、符号、英文和赛题任务完成度。只用审查过的 TeX 入口。当前示例是双题合成练习，正式提交须按当年竞赛规则用单题、真实控制编号和团队批准的披露。 [Phase 4 运行协议](../schemas/PHASE_4_PROTOCOL.md) [2027 COMAP 手册](https://www.contest.comap.com/undergraduate/contests/mcm/instructions.html)
