# TapTap 游戏目录与行为分析 V2

从已有 TapTap 游戏数据重做的一套 Java 后端。用户浏览游戏、按名称或标签筛选、收藏、打分。演示页同时展示浏览和收藏指标、收藏排行与导入批次。核心实现可在本地用真实 MySQL 验证。

## 启动

需要 Java 17、Maven 和 MySQL 8.4 或更新版本。当前 Windows 项目脚本默认使用本机已安装的 MySQL 9.7。二进制位置不同时，传入 `-MySqlBin` 指向 MySQL 的 `bin`。在项目目录执行：

```powershell
.\scripts\Start-Demo.ps1
```

打开 [本地演示](http://127.0.0.1:8767)。脚本优先读取相邻旧项目的 `data/raw/taptap_details.jsonl`，没有旧项目时会导入仓库内的虚构游戏样本。也可显式使用 `-Source .\fixtures\demo-games.jsonl`。两种来源导入同一个库时会合并游戏目录。

脚本会生成随机的数据库密码并保存到忽略提交的 `.runtime/`。项目 MySQL 仅监听回环地址，默认 13317。网站默认 8767，可通过 `CATALOG_PORT` 切换。网页服务在当前终端运行，用 Ctrl+C 停止。停止项目 MySQL 时执行 `.\scripts\Stop-LocalMySql.ps1`。

已有单独的 MySQL 时，准备一个应用库和一个测试库，再配置 `CATALOG_JDBC_URL`、`CATALOG_TEST_JDBC_URL`、`CATALOG_DB_USER`、`CATALOG_DB_PASSWORD`。集成测试会在测试库写入夹具并临时增加测试约束，请给它专用数据库。

```powershell
.\scripts\Start-LocalMySql.ps1
. .\scripts\Use-LocalEnv.ps1
mvn test
```

## 在界面上验证

1. 搜索一个名称或切换标签。打开详情，收藏并打分。我的清单和收藏榜会更新。
2. 点击同一个详情里的「重试本次浏览请求」。浏览计数保持原值。换一款游戏时发送新的浏览事件。
3. 再执行一次相同来源的导入命令，会得到相同批次 ID 和 `SKIPPED`，目录不会新增重复游戏。

```powershell
. .\scripts\Use-LocalEnv.ps1
$source = (Resolve-Path '.\fixtures\demo-games.jsonl').Path
java -Xmx256m -jar .\target\taptap-catalog-v2-1.0.0.jar --spring.main.web-application-type=none "--catalog.import=$source"
```

## 设计与代码入口

- [schema.sql](src/main/resources/schema.sql) 将游戏、标签、导入批次、设备会话、收藏评分状态和浏览事件分别建表。收藏评分用 `(actor_id, game_id)` 保证每人每款游戏一份当前状态。浏览事件用 `(actor_id, event_key)` 区分用户和同一次请求。
- [CatalogImport.java](src/main/java/dev/gamecatalog/CatalogImport.java) 分批读取 JSONL，首条有效游戏记录优先，隔离坏行。先计算文件 SHA-256，锁住导入入口后才判断是否重放，解析时再次计算指纹。如果读取期间文件变化，或中途出现数据库错误，整批回滚。每批最多保存前 100 条坏行原因，汇总计数包含所有坏行。更新触及的游戏和标签，原库中其他游戏继续保留。
- [CatalogApi.java](src/main/java/dev/gamecatalog/CatalogApi.java) 和 [ActorInteractions.java](src/main/java/dev/gamecatalog/ActorInteractions.java) 处理匿名设备会话、私有清单和写入。随机会话令牌只返回给客户端，数据库保存 SHA-256 指纹；会话有效期 30 天。同一浏览键用于不同游戏返回 409。同一用户的两个不同状态请求按数据库最后完成的写入生效。
- [CatalogQuery.java](src/main/java/dev/gamecatalog/CatalogQuery.java) 用游戏 ID 游标翻页，查询参数绑定到 SQL，名称搜索按字面解释百分号和下划线。标题包含搜索为简单的子串匹配，标签有数据库索引。导入与检索使用相同的标签规范化，游戏 ID 限在浏览器可精确表示的正整数内。

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| GET | `/api/games?q=&tag=&after=0&limit=24` | 查询目录，返回 items 和 nextAfter |
| GET | `/api/games/{id}`、`/api/tags` | 游戏资料与标签 |
| GET | `/api/insights` | 总量、收藏榜和最近批次 |
| POST | `/api/sessions` | 创建设备会话 |
| GET | `/api/me/games?after=0`、`/api/me/games/{id}` | 查看自己的状态 |
| PUT | `/api/me/games/{id}` | 完整保存 favorite 与 rating |
| POST | `/api/me/games/{id}/views` | 写浏览事件，需 Idempotency-Key |

`/api/me/` 使用 `Authorization: Bearer <token>`。接口示例 `{"favorite":true,"rating":9}`，评分为 1 到 10，或用 `null` 清除。站点是独立的本地参考实现，使用匿名设备会话；尚无账号续接、公共部署和大流量运行的验收。

## 学习复做

从 [逐步复做手册](docs/复做手册.md) 第一课开始。[验收记录](docs/验收记录.md) 区分全量实测、数据库测试和本地演示。旧课程项目提供原始数据和需求背景，这版后端是本次 Codex 编写的参考实现。

# 本机验收 · 2026-11-27

环境为 Windows、Java 17.0.18、Spring Boot 4.0.8、MySQL Community 9.7.0。测试库为独立的 `game_catalog_test`，演示库为 `game_catalog`。

## 原始 JSONL

使用相邻旧项目的 `data/raw/taptap_details.jsonl`。文件 SHA-256 为 `3753dc5de71c11dca6544ba6419a8be9420dbd444ee4c45150abf67eef24e1e4`。

- 第一次返回 `APPLIED`。批次 `cf722ff4-a87e-4d0b-9100-1e94c54e2b05`，读 10,219 行，接受 10,219 行，本批重复 0 行、隔离 0 行。导入器单次记录 7,724 毫秒，该数值不含应用启动，也不代表多次性能基准。
- 原文件再次导入返回 `SKIPPED`，沿用同一批次。随后请求真实端口的 `/api/insights` 确认 10,219 款游戏、42,629 条标签关系和 1 个已应用批次。
- 访问游戏 ID `100289` 返回「最后生机Last Survival」。浏览器实测读取详情、收藏更新我的清单和排行。重复点击同一次浏览的重试入口，浏览计数保持 1。该收藏和浏览是演示记录。

## 自动化核验

- `CatalogImportTest`：同批有效行、重复和错误行的统计，重复导入，两个调用同时提交一个文件，缺失文件，以及第 251 行违反约束后首批 250 行与批次记录一起回滚。
- `CatalogApiTest`：中文搜索与键集分页，百分号按字面匹配，12 次并发保存和私有数据隔离，重试视图事件及异游戏键冲突，未登录与非法评分。
- 审查补测了等价 Unicode 标签、超出浏览器整数精度的 ID、小数和错误类型的评分请求。本机曾复现数据库标签重键和小数评分被自动截断，修复由同一批测试验证。

执行命令见 [README](../README.md)。本地执行日志存于忽略目录 `.runtime/`，测试详情位于 `target/surefire-reports/`。这是本地演示和真实数据库验证，暂未做公网部署、长时间压测或生产环境运行。
