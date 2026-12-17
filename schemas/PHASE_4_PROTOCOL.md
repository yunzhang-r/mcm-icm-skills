# Phase 4 交接协议

原有 `experiment_manifest.json` 与 `metrics.csv` 对接方式保持。新 trial JSON 可记 `scenario_seed`、`solver_seed` 与 `solver_seed_source`。原生求解器是否支持显式 seed 以自身结果为准。外部脚本只证明调用参数。环境 `evaluation_mode` 的 `reoptimize` 表示逐情景重求解。

`fixed-stress` 由试验计划、可核验的名义模型和已有名义求解结果起步。输出 `fixed_stress.json` 的 `evaluation_mode=fixed_solution`，各情景用 `fixed_feasible`、`fixed_infeasible` 或 `input_error`。可行方案才有成本；`checks` 和 `violations` 保存约束证据。

`plot` 从计划中的表达目的选择标准图型，输出 `figure_manifest.json`、PDF、SVG、PNG、图注和每图 JSON。输入和输出均带 SHA-256，图数据带 CSV 单元格和 JSON Pointer。可编辑 SVG 与 PDF 需要视觉复查。转移产物时保留项目相对结构及原始运行证据。

`paper` 的计划登记主源、摘要、BibTeX、图清单、年份、控制编号和证据。数值锚点用 JSON Pointer 或唯一的 CSV 行列选择器，并指定舍入。输出 `claim_evidence.json`、`paper_manifest.json`、论文工作目录、按页 PNG、编译渲染日志。非零编译与渲染退出记录保留。Reviewer 从原始文件取记录，核查实际 SVG 和 PDF，输出 `publication_review.json`。其中 `pass_automated` 表示所列机器判据通过，视觉和语义需实际评审。
