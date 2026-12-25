# 跨项目回归语料来源

`manifest.json` 登记 2026-11-27 工作区项目文档的快照。下列来源路径以 `项目/` 为起点。每个语料文件先保留 README，再接对应项目的验收记录。正文、示例和链接沿用源文档，相对链接仍以原文档所在目录为准。研究证据 V2 的启动示例删去一行只适用于原电脑的目录切换命令。引用行号对应这里的快照文件。

- `taptap-catalog-v2.md` 来自 `taptap-catalog-v2/README.md` 和 `taptap-catalog-v2/docs/验收记录.md`。
- `game-watch-v3.md` 来自 `game-watch-v3/README.md` 和 `game-watch-v3/docs/验收记录.md`。
- `trip-booking-v2.md` 来自 `trip-booking-v2/README.md` 和 `trip-booking-v2/docs/验收记录.md`。
- `retail-pipeline-v2.md` 来自 `retail-pipeline-v2/README.md` 和 `retail-pipeline-v2/docs/验收记录.md`。
- `research-evidence-v2.md` 来自 `research-evidence-v2/README.md`。

TapTap 两个项目共用原始 JSONL 基线。监测台验收的后续变化和晚到快照为模拟，三个时点为回放设置。智驾游验收使用虚构车次和预约。零售文档分别给出内置样本和原 CSV 全量的实测结果。研究证据 V2 的离线评测及本地模型问题使用模拟服务语料。

## 文档身份与演示边界

本目录是跨项目检索的回归样本。网页试读使用 [一篇文章的两个版本](../article_demo/manifest.json)。五个项目的源系统都无需启动。快照反映当时的文件内容，不能推断项目最新测试数或实时运行状态。

游戏目录归入 tap-catalog / v2，口碑监测台归入 tap-watch / v3。共享原始数据集的两个工程各有文档生命周期。两套题库中的文档标注和固定范围同步改名，问题、预期片段、应答或拒答标签保持历史原文。

旧库显式执行 seed 时，根据 manifest 中的 previousKey、版本、文件名、标题和文件 SHA-256 识别历史快照，在一个事务中调整归属并复用版本、段落和索引。目标文档已被占用时返回冲突，保留两方原文。请在旧库的备份上排查冲突，避免手动修改引用 ID。
