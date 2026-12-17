---
name: paper-writer
description: 撰写或修改英语数学建模论文、摘要和结论，管理符号、交叉引用、BibTeX 与 AI 披露，从已核验证据构建 LaTeX 论文并编译 PDF。适用于竞赛论文交付。只需绘图、生成新实验或独立审查现有论文时用对应 Skill。
---

# 英文建模写作

按受众和题意安排论证。只改一句就交付这一句，保留数值、单位、比较对象、时段及证据强度。已有结果只能支持局部判断时，缩小措辞范围。缺少关键依据时标明，不能补造结论或引文。

给评委的摘要突出最重要的发现及其依据，给执行者的建议写清行动、代价和会改变选择的条件。可按需查[六个写作疑问](../../../knowledge/methods/paper-questions.md)、[决策英文例](../../../knowledge/methods/decision-writing.md)或[改时段前后的图文](../../../docs/SKILLS_PAPER_QUALITY_RESULTS.md)。改数据后只追查受影响的摘要、正文、图表和备忘。

## 完整竞赛稿与编译

章节顺序随论证安排，逐问对照当年赛题与交付要求。读者应能追溯假设、推导、关键数字、验证和局限。按[证据方法](../../../knowledge/methods/paper-evidence.md)核实原文、源值、舍入与引用，关键取舍与正式结论交团队确认。

按[当届规则](../../../knowledge/methods/competition-latex.md)核对摘要首页、控制编号、匿名、页码、字号、页数及 AI 使用披露。可用[摘要模板](../../../templates/paper/summary.tex)或[练习源码](../../../evals/dev/phase4/paper.tex)。练习稿标注性质。编译时使用已审查的源文件，首次下载 TeX 包须经宿主授权。

用 `tools/mcm.py paper --plan <计划> --run-id <id>` 或适用的构建方式。保留源码、图源、引用、证据与日志。逐页查看 PDF，核对符号、交叉引用、分页和溢出。标准产物可用 `review-paper` 补查，自动检查不能替代内容审阅。失败或未编译时如实标注。
