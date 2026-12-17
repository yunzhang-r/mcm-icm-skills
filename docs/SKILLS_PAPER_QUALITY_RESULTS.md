# 站点比较与英文写作示例

先跟随[行程数据指南](PAPER_QUALITY_D.md)生成 pq-week。请先核对源站使用条款。原始行程、站点数据与本机运行目录均未包含在仓库中。

## 一个会改变派人地点的结果

按[费城 Indego 发布资料](https://www.rideindego.com/about/data/)选用 2024 年 6 月 3–7 日行程。设每站消耗一个名额，共五个。08:00–09:00，3032 借出 46、归还 27，净流出 19，从借出第一变成净流出第八。3053 借出 30、归还 2，净流出 28，从第七升至第三。若想核查车辆供应，先看 3053。

- 主窗先查 **3164、3203、3053、3030**。3012 和 3034 都净流出 22，最后一席看实时可用车，更少者优先。同量则看绕行，信息过期先核实。两站逐日净数分别为 5、2、2、10、3 和 5、6、0、7、4。周三的零表示借还相抵。
- 提前半小时，同为一小时，3032 仍借出 46 次，归还少 5 次，净值升到 24，并列第三。三席足够容纳三个并列站。两窗均确定入选的只有 3203 与 3053。
- 以上是历史登记行程的筛查结果。26 次主窗虚拟归还无法定位，若其中 3 次实际属于某个并列站就可能改变入选。站名用较晚的站表标注。团队应核实站点变动、库存、人手、路线和实际时间窗，避免把名单直接拿去调度。自动 review-data 留下的外部授权提示和本地使用范围见数据说明。

## 三处英文改写

| 写作问题 | 原句与修改 | 修改依据与尚缺证据 |
|---|---|---|
| 基线不清 | “Station 3053 performed better.” → “With five checks available, 3053 rose from seventh by departures to third by net outflow.” | 明确目标和对照口径。若要称优于现行政策，需要实际政策与执行记录。 |
| 把排序写成因果 | “Visiting 3053 prevents shortages.” → “We would check 3053 ahead of 3032 to find out whether its high net outflow coincides with low stock.” | 检查目的与效果分开。若要证明减少了缺车，还需库存序列、干预与可比对照。 |
| 把局部写成普遍 | “3032 is a low priority every morning.” → “3032 ranked eighth at 08:00–09:00 and tied for third at 07:30–08:30 across the five weekdays.” | 写清同一批日期的汇总名次。逐日稳定性和跨季适用性需要更多观测。 |

## 复跑与改稿

先按数据说明生成新的运行目录。下文假定已有 pq-week 的独立复算结果。下列命令需使用未占用的输出名。只想换图可单独运行 station_plot。编译需事先准备的 Tectonic 离线缓存（请将示例中的缓存路径替换为实际路径）及 Poppler。

```powershell
.venv/Scripts/python.exe -B tools/station_plot.py pq-week my-figure
.venv/Scripts/python.exe -B tools/station_note.py pq-week my-note
$env:TECTONIC_CACHE_DIR = (Resolve-Path runs/phase4/tectonic-cache).Path
Push-Location runs/my-note
try {
    tectonic --only-cached --untrusted --keep-logs main.tex
    pdftoppm -png -r 85 main.pdf page
    pdftoppm -png -gray -r 85 main.pdf mono
} finally { Pop-Location }
```

- [绘图脚本](../tools/station_plot.py)复用项目样式与文件指纹。两个输入须有相同候选集、名额和独立复算记录。保留并集，圆方重叠代表同名次，虚线标界。灰度校样仍可区分。缺值中止，不能画作零或界外。当前版面适合不超过 13 行且最大名次不超过 14，过长站名应保留 ID 并另附对照。
- [短稿脚本](../tools/station_note.py)将已复核数字写入 counts.tex，保留 [LaTeX 主稿](../templates/paper/station-note.tex)和 [BibTeX 条目](../templates/paper/station-sources.bib)。为避免未审稿数据沿用旧行动建议，整稿只绑定本例两组已核实输入。换城市需重做映射与结论。只排结果两页可加 `--proof`。
- 改窗复核时，数据脚本加 `--earlier 420`，执行相同独立核算后运行短稿脚本。主窗不变，07:00–08:00 的 3032 净值为 20，第五位门槛从 24 变为 16。主窗四个确定席位无一进入这一版提前名单。表格、表注、摘要、正文与备忘同步更换，主图仍只比较主窗。两份练习稿都保留 AI 使用说明。
