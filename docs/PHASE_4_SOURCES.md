# 绘图与写作参考

核对日期为 2026-12-07。正式竞赛要求以当年的官网原文及当前题目附件为准。

## 科研绘图

- Nature 参考页中使用可编辑图形、单位标注、对比度和清晰的版面原则。项目的论文版宽度和 300 dpi PNG 预览适用于本练习。期刊投稿需检查对方的尺寸和分辨率。 [Nature figure specifications](https://research-figure-guide.nature.com/figures/preparing-figures-our-specifications/)
- Matplotlib 官方图库中使用约束布局、误差棒、色条和可编辑文字的思路。样式为项目自行编写。 [Matplotlib Gallery](https://matplotlib.org/stable/gallery/index.html)
- 本地绘图索引定位 SciencePlots 2.2.2 的 MIT 样式和导出示例，参考统一样式的组织方式。Draw-in-Win 的 README 及目录用于定位对比、网络和导出案例，其代码与资产保留所有权利。Rougier《Scientific Visualization: Python + Matplotlib》的 README 和版权声明用于定位排版、图形默认值和类型，书籍为 CC BY-NC-SA 4.0，书中示例代码为 BSD 2-Clause。未执行这些上游脚本，未分发其素材。

## 论文写作和评审

- 2027 COMAP 官网用于确认首页、PDF、匿名、12 pt、页眉、25 页及 AI 规则。AI 报告在主体后；网页和 PDF 对报告标题略有不同，练习按当年网页标题。 [2027 MCM/ICM 手册](https://www.contest.comap.com/undergraduate/contests/mcm/instructions.html) [COMAP AI 政策](https://contest.comap.com/undergraduate/contests/mcm/flyer/Contest_AI_Policy.pdf)
- 查看本地 COMAP Summary Sheet 的三栏字段与首页布局和 mcmthesis 类的版式选项。下载版模板可见文字为 2026，未生成符合当前页眉要求的样例。项目工作模板独立重写为 2027 合成练习版，保留字段设计，12 pt 且摘要页同样有页眉；未复用 mcmthesis 类或复制原件代码。正式单题应重新适配官方当年模板。  [项目工作模板](../templates/paper/summary.tex)
- 本地 COMAP《20 Years of Good Advice》首节用于复查模型如何引用来源及假设依据，属于历史评委经验。编号 2300136 的 2023 B 论文只查看摘要组织方式，提炼从问题到方法和结果的顺序。未复用内容、模型方案或图形。
- RE-paper-writing 的 `reverse-outline-flow-check` 和 `citation-verification-gate` 只静态参考段落反向提纲与引用真实性门槛。Phase 1 审查记录其仓库许可为 MIT；本阶段未复制第三方代码或运行时。 [开源审查](OPEN_SOURCE_SKILL_REVIEW.md)
- 编译流程使用 Tectonic 0.17 的仅缓存模式，编译日志保留 BibTeX 和 TeX 信息。文献指纹核对采用出版社或发布方入口。 [Tectonic 命令参考](https://tectonic-typesetting.github.io/book/latest/v2cli/compile.html) [OR-Tools](https://developers.google.com/optimization) [SALib 论文](https://doi.org/10.21105/joss.00097) [Codex](https://openai.com/codex/)
