# 从一张候选表到一页英文决策建议

先看[已编译的示例](examples/decision-page.pdf)。这是一页合成算例，可作为正文的一节。它展示如何把选项、计算、建议和适用范围放在一起。

## 直接用自己的表

在当前项目对 Codex 说“用我的表比较各方案的费用和服务率，按费用检查排名。指出哪几行不能比较，画出费用随需求变化的图。用一段英文解释建议何时会改变。”同时给出文件路径、指标单位和各列含义。

表格至少提供方案名 method、状态 status、数值参数和指标。同一参数值下一行代表一个方案。确保其余参数可比。例中假设已有项目内文件 `runs/my-study/candidates.csv`，需求量 demand 以箱计，总费用 cost 越小越好，服务率 service 越大越好。用实际路径、列名和单位替换这些值。

```powershell
$py = '.venv/Scripts/python.exe'
& $py -B tools/mcm.py compare --input runs/my-study/candidates.csv --parameter demand --min cost --max service --rank-by cost --run-id my-comparison
& $py -B tools/decision_plot.py --manifest runs/my-comparison/comparison.json --xlabel "Demand (boxes)" --ylabel "Total cost (cost units)" --run-id my-figure
```

每次换未使用过的运行标识。可按[筛选说明](../knowledge/methods/compare-decisions.md)核对被排除的候选及原因。绘图读取 rank_by 指标，也可用 `--metric service` 另选已声明的指标并同步修改纵轴名称。专用图适合 2–4 个方案，使用现有英文字体。某组有缺测时相应曲线断开，若某一参数位置全部行都不在表中，请先按实验计划写明缺测。图中的点才是实际数据。所有曲线恰好只在一个采样点同值时用竖向点线标出，不能由连线推测未观测处的名次。

输出在 `runs/my-figure/`。使用矢量 PDF 排版，SVG 可改文字，PNG 为 300 dpi。检查 figure_source.json 中的输入、标签、有效点数和缺测数。源表或结果被改写时，程序要求先重做比较。该简版图不生成旧版的整套论文图清单。

## 用项目自带数据完整复跑

从项目根运行。要求项目 Python 可用，手头有 Tectonic、pdftoppm 和已准备的离线字体缓存（仓库不附带）。默认缓存位于 `runs/phase4/tectonic-cache`，也可通过 `--cache` 指定已有缓存。

```powershell
$py = '.venv/Scripts/python.exe'
& $py -B tools/mcm.py compare --input evals/dev/split-fee.csv --parameter fee --min cost --min split_orders --rank-by cost --run-id fee-check
& $py -B tools/decision_example.py --manifest runs/fee-check/comparison.json --run-id fee-page
```

在 `runs/fee-page/` 打开 decision-page.pdf。第二条命令专用于[两仓例](../knowledge/methods/model-choice.md)。它重新枚举 19 项可行分配，核对[费用表](../evals/dev/split-fee.csv)，生成图、数值宏、版面和渲染预览。交点由公式推导，选择整单作为并列时的取舍属于示例偏好。

## 迁移到自己的论文

从[英文段落](../templates/paper/decision.tex)取用需要的部分。样例外壳是[单页版](../templates/paper/decision-page.tex)。完整论文可在已有模板正文中引用片段，需加载 graphicx 并正确指定 values.tex 和 comparison.pdf 的路径。使用自己的表格、决策偏好和适用条件，按论文其他图号调整引用。不要把示例的专用枚举或常数复制到另一道题。

改动输入后，从受影响的计算开始更新。标题和图注单位、比较基线、正文数字、数值宏及图号都要复核。若只改了英文表达，保留已有数据和图，重编译检查页边与引用即可。
