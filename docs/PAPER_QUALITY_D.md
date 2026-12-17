# 用真实行程筛查待核查站点

## 先判断数据能回答什么

检索日期 2026-12-16。查找共享单车运营方的行程、站点、时间语义与许可。两个候选都提供起止站和时间。[Capital Bikeshare 月表说明](https://capitalbikeshare.com/system-data)未在字段列表明确时区。[Indego 季表说明](https://www.rideindego.com/about/data/)直接说明两个时间是费城当地时间，列出虚拟站用途和预处理，并提供站点字典，所以选用后者。只分析已记录行程，不能看到未成功借车的人、时点库存或调度。若任务要求预测缺车，先补库存、车桩、调度和现场核验记录。

[行程目录](https://opendataphilly.org/datasets/indego-bike-share-trips/)及[站点目录](https://opendataphilly.org/datasets/indego-bike-share-stations/)标注 City of Philadelphia License。费城市政府与合作方公开匿名行程供分析，城市保留权利，准确性无担保。本例保留本地工作快照，只交付处理方法、出处和汇总结果，不推定再分发原始文件的权利。下载前按当时条款复核。原始站表取自 Indego 同一发布页的 Station Table。

| 原始版本（SHA-256 见 tools/station_screen.py） | 观测字段和处理 |
|---|---|
| [2024 Q2 ZIP](https://www.rideindego.com/wp-content/uploads/2024/07/indego-trips-2024-q2.zip)，HTTP Last-Modified 2024-07-10 UTC | trip_id 只在本地行程表判重。start_time、end_time 分别决定借还归属。实测月/日/年 时:分，与网页 ISO 格式描述有差异。按当地钟表值解析，样本不跨夏令时切换。start_station、end_station 作为文本键。 |
| [2026-10-15 CSV](https://www.rideindego.com/wp-content/uploads/2026/10/indego-stations-2026-10-15.csv)，同日更新 | 实测 Station_ID 对应 Station_Name。去掉 16 个全空行，386 个 ID 唯一，有 34 个名字对应多个 ID。站表晚于行程，仅作标签，不能反推历史更名或用当下 Status 剔除历史站点。3000 为虚拟站，单列其事件，保留另一端。 |

### 复跑

在项目根用 PowerShell。首次取数仅在文件不存在时执行，已有快照会核对指纹。若链接变更，重新核对来源与版本后再更换。首次运行使用 pq-week，重跑时改用未占用的运行名。输出在 runs/pq-week、runs/pq-week-clean 和 runs/pq-week-review。

```powershell
$raw = 'runs/paper-quality/d/raw'
New-Item -ItemType Directory -Force $raw | Out-Null
foreach ($key in '2024/07/indego-trips-2024-q2.zip','2026/10/indego-stations-2026-10-15.csv') {
    $file = Join-Path $raw (Split-Path $key -Leaf)
    if (!(Test-Path -LiteralPath $file)) {
        Invoke-WebRequest -UseBasicParsing "https://www.rideindego.com/wp-content/uploads/$key" -OutFile $file
    }
}
.venv/Scripts/python.exe -B tools/station_screen.py pq-week
.venv/Scripts/python.exe -B tools/check_station_screen.py runs/pq-week
```

[处理脚本](../tools/station_screen.py)按两个端点取并集，再调用现有 data 和 review-data。清洗清单从裁取后的表开始。自动复核为 partial，原因是工具无法独立认证外部来源及授权。上述网页与下载记录补充出处。另用[独立脚本](../tools/check_station_screen.py)从原 ZIP 按行解析，未调用原聚合逻辑，逐站复算两窗各 251 行的借还、净流出、名次和入选状态。复算记录保留表指纹。无随机抽样。

### 从行程到事件

- 选择季度内部 2024-06-03 至 07 周一到周五。季度按借出时间覆盖 4–6 月，最晚归还在 7 月 9 日，不能假定跨月归还都在下月表中。窗口远离季界，仍无法排除异常长行程跨季遗漏。发布方说明过滤运维等行程且时长有上限，原始两时刻之差另有 168 行超过一天、136 行不足一分钟。保留并标记，两个观察窗内均未命中这些端点。详见运行目录的 elapsed_flags.csv、name_flags.csv。
- 368,091 条行程无重复主键、起止缺站或未匹配 ID。343,171 条两端都在样本外。保留 24,920 条，其中只借出 51、只归还 46，故周内事件为 2 × 24,920 − 51 − 46 = 49,743。多对一关联不增加行数。6 月 3 日行程 922624761 在 07:50 从 3211 借，08:02 在 3249 还。主窗仅给 3249 加一次归还，提前窗计两端。
- 候选是周内全天有端点的 251 个实体 ID。对这批站点，窗内没有发布事件记为计数零，不代表库存为零。缺失 ID、时间、空缺日期方向或站表冲突会中止复核，不自动补零。五个早晨分别按左闭右开过滤。下表是事件次数，借还无需相等。

| 时段与站点明细 | 借出总数 − 虚拟 | 归还总数 − 虚拟 | 借出截止值 | 净流出截止值 |
|---|---:|---:|---:|---:|
| 08:00–09:00 | 1947 − 1 = 1946 | 1845 − 26 = 1819 | 33 | 22，两站争一席 |
| 07:30–08:30 | 1644 − 1 = 1643 | 1514 − 20 = 1494 | 29 | 24，三站占三席 |

### 读名单

练习假设只核查五站，每站算一个名额，不估计行车时间。按借出 departures 或净流出 net = departures − returns 从高到低排序。rank 为严格超过它的站数加一。in 直接纳入，tie 需要另择，out 在界外。例子只比较站点优先级，不决定线路或补车量。

08:00 开始时，3032 借出最多，但 46 − 27 = 19，净流出排第八。3053 的 30 − 2 = 28 排第三。3164、3203、3053、3030 直接纳入。3012 的 25 − 3 和 3034 的 34 − 12 都为 22。第五席应先核实可用车数，优先更少的站，同量可按绕行成本决定，信息不足时保持并列。提前半小时后 3032 的借出仍为 46，归还降为 22，净流出 24 并列第三，名额够用。3203 与 3053 是两窗都确定入选的站。

这些结论针对发布表中的实体端点。虚拟归还无法定位，主窗有 26 次，远大于第五和第七的 2 次差距。若有证据把其中 3 次归到一个并列站，该站净值即从 22 降至 19。此为边界演算。先核现场信息，不能把虚拟站均摊到实体站，或把高净流出解释为已缺车。
