# 真实项目资料固定题评测

同一批项目文档、分段、版本范围和回答规则。只替换检索排序。
题集为本地开发回归用，答案以标注片段和版本为准。

## FTS5 BM25

- 总通过 28/32
- 命中标注答句和正确版本 15/19
- 证据不足时正确拒答 13/13
- 正例原文前三命中 17/19
- MRR@6 0.8439

| 题型 | 通过 |
| --- | --- |
| 事实 | 14/18 |
| 难负例 | 8/8 |
| 版本归属 | 4/4 |
| 问法改写 | 1/1 |
| 部分信息 | 1/1 |

### tap-default-threshold · 通过

问题：TapTap 口碑监测台的评分下降阈值设为多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：评分下降阈值 0.50
实测摘录：- **按游戏对比。** 只用比该游戏当前观察更新的快照产生告警。晚到的记录可查询，已发布的告警证据不回写。评论增量阈值 20，评分下降阈值 0.50，标签按规范化集合比较。

### tap-simulated-rating · 通过

问题：TapTap V3 验收的第二批模拟变化里，游戏 100289 的评分从多少变到多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：评分从 8.9 降到 8.1
实测摘录：- 第二批为模拟变化。游戏 100289 的评分从 8.9 降到 8.1，评论量从 98 增至 132，标签新增「动作」。实测产生三种告警，各一条。再次提交同一个内容和时点得到相同任务 ID。

### tap-late-alerts · 通过

问题：TapTap 口碑监测台验收回放的第三批晚到数据新增了几条告警？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：新增告警为 0
实测摘录：- 第三批是更早的模拟数据。实测 1 条晚到记录进入该游戏时间线，最新评分保持 8.1，新增告警为 0。

### tap-monitor-integration-count · 未通过

问题：TapTap 口碑监测台实测通过了多少项 MySQL 集成测试？
预期：answer。实测：insufficient。
标注原文名次：3。
标注片段：11 项真实 MySQL 集成测试

### tap-catalog-tag-count · 通过

问题：TapTap 游戏目录 V2 导入原始 JSONL 后，有多少条标签关系？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：42,629 条标签关系
实测摘录：- 原文件再次导入返回 `SKIPPED`，沿用同一批次。随后请求真实端口的 `/api/insights` 确认 10,219 款游戏、42,629 条标签关系和 1 个已应用批次。

### tap-catalog-session-duration · 未通过

问题：TapTap 游戏目录 V2 的匿名设备会话有效期是多少天？
预期：answer。实测：insufficient。
标注原文名次：2。
标注片段：会话有效期 30 天

### trip-last-seat-race · 通过

问题：智驾游顺风车预约 V2 验收时，两线程竞争同一最后席位，各得到什么 HTTP 状态码？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：一个 201、一个 409
实测摘录：- 两线程争同一最后席位得到一个 201、一个 409。相同键并发创建一个预约、一条事件。确认和取消并发后，终态与库存一致。

### trip-expiry-scan · 通过

问题：智驾游顺风车预约 V2 默认多久运行一次到期占座的定时扫描？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：默认每秒运行一次定时扫描
实测摘录：`HELD` 与 `CONFIRMED` 占用座位。取消将座位还给车次。当前时间等于或超过截止时间时，仍处于 `HELD` 的预约变为 `EXPIRED`。每次写请求先检查该车次的到期占座，默认每秒运行一次定时扫描。查询只读取已提交的状态，因此刚到截止时间的占座可能在扫描提交前短暂显示为 `HELD`。

### trip-idempotency-conflict · 通过

问题：智驾游预约 API 的同一幂等键用于不同操作或输入时，返回 409 的错误码叫什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：IDEMPOTENCY_CONFLICT
实测摘录：三个 POST 都需要 `Idempotency-Key`。新操作使用新键，原请求重试沿用原键。原键和相同输入会原样返回首次业务结果，包括库存不足等业务失败。同一键用于不同操作或输入时返回 409 `IDEMPOTENCY_CONFLICT`。例如，占座重试会返回当时的 `HELD`，当前状态通过 GET 取得。结构不合法的输入返回 400，缺少车次或预约返回 404，库存不足或状态不允许时返回 409。

### retail-full-row-count · 未通过

问题：零售交易离线数据管道 V2 的全量验收总共有多少条输入记录？
预期：answer。实测：insufficient。
标注原文名次：5。
标注片段：541,908 条输入记录

### retail-sample-net-sales · 通过

问题：零售交易离线数据管道 V2 跑自带样本时，净销售额是多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：净销售额 £2.9636
实测摘录：样本共 10 条输入记录，5 条交易、5 条隔离。净销售额 £2.9636，其中销售总额 £3.2104，扣减退货 £0.2468。样本含重复票据行、跨行字段、零价和五类错误。重跑第一条命令，`status` 会显示 `replayed`，`batch` 保持不变。

### retail-parquet-type · 通过

问题：零售 V2 全量验收回读 Parquet 时，实际看到的金额类型是什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：decimal128(19,4)
实测摘录：- Parquet 实际回读 406,828 条有效记录，金额类型为 `decimal128(19,4)`。独立回读的销售、退货和净额均与原 CSV 复算一致。生成文件大小 11,352,147 字节。

### research-offline-cases · 通过

问题：本地资料研究证据核验 V2 的离线评测案例通过了多少个？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：16/16 个离线评测案例
实测摘录：2026-11-27 在 Windows Python 3.13.9 实测通过 14 项自动化测试和 16/16 个离线评测案例。字段结果完全匹配 20/20，检索命中 27 条（27 条标签、27 条返回），回答引用命中 11/11。连续两次离线评测生成的报告内容一致。可以直接看 [混合结果演示](reports/示例报告.md) 和 [离线评测明细](reports/离线评测.md)。这些结果对应当前模拟语料与标签。

### research-model-id · 通过

问题：本地资料研究证据核验 V2 端到端实测使用的 Qwen 模型及量化标记是什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：Qwen3.5-9B（Q6_K）
实测摘录：2026-11-27 使用本机已有 Qwen3.5-9B（Q6_K）与 llama-server，在临时本机端口 18765 完成一次端到端实测。问题是合成的「极光服务第二版日志保留期」，模型返回「30 天」及两条精确引文，核验通过。结果见 [本地模型实测 JSON](reports/本地模型实测-20261127.json)。这是一条真实模型样例，16 个离线案例则衡量当前语料上的证据规则。验收后已关闭临时模型服务。

### tap-no-live-rating · 通过

问题：2026 年 11 月 27 日，TapTap 源站上游戏 100289 的实时评分是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-no-v3-session-duration · 通过

问题：TapTap 口碑监测台 V3 复核人的登录会话有效期是多少天？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-no-v2-alert-threshold · 通过

问题：TapTap 游戏目录 V2 的评论增量告警阈值是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### retail-no-airflow-schedule · 通过

问题：零售数据管道 V2 在生产 Airflow 每天几点运行？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-no-payment-merchant · 通过

问题：智驾游顺风车预约 V2 接入微信支付时使用的商户号是什么？
预期：abstain。实测：insufficient。
标注原文名次：无。

### research-no-hardware · 通过

问题：本地资料研究证据核验 V2 的 Qwen3.5-9B 端到端实测用了什么型号的显卡？
预期：abstain。实测：insufficient。
标注原文名次：无。

### watch-late-rating · 通过

问题：TapTap 口碑监测台第三批晚到数据导入后，游戏 100289 的最新评分是多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：最新评分保持 8.1
实测摘录：- 第三批是更早的模拟数据。实测 1 条晚到记录进入该游戏时间线，最新评分保持 8.1，新增告警为 0。

### trip-replay-old-state · 通过

问题：智驾游预约 V2 用同一幂等键重试占座，返回的是首次的预约状态还是当前状态？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：当前状态通过 GET 取得
实测摘录：三个 POST 都需要 `Idempotency-Key`。新操作使用新键，原请求重试沿用原键。原键和相同输入会原样返回首次业务结果，包括库存不足等业务失败。同一键用于不同操作或输入时返回 409 `IDEMPOTENCY_CONFLICT`。例如，占座重试会返回当时的 `HELD`，当前状态通过 GET 取得。结构不合法的输入返回 400，缺少车次或预约返回 404，库存不足或状态不允许时返回 409。

### retail-batch-id · 未通过

问题：零售交易离线数据管道 V2 的批次 ID 是怎么来的？
预期：answer。实测：insufficient。
标注原文名次：无。
标注片段：批次 ID 是完整 SHA-256

### tap-import-file-changed · 通过

问题：TapTap 游戏目录 V2 在导入读取期间文件发生变化会怎么处理？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：读取期间文件变化
实测摘录：- [CatalogImport.java](src/main/java/dev/gamecatalog/CatalogImport.java) 分批读取 JSONL，首条有效游戏记录优先，隔离坏行。先计算文件 SHA-256，锁住导入入口后才判断是否重放，解析时再次计算指纹。如果读取期间文件变化，或中途出现数据库错误，整批回滚。每批最多保存前 100 条坏行原因，汇总计数包含所有坏行。更新触及的游戏和标签，原库中其他游戏继续保留。

### trip-expiry-by-scanner · 通过

问题：智驾游预约 V2 里，超过占座截止时间还停在 HELD 的预约，是谁把它改成 EXPIRED 的？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：默认每秒运行一次定时扫描
实测摘录：`HELD` 与 `CONFIRMED` 占用座位。取消将座位还给车次。当前时间等于或超过截止时间时，仍处于 `HELD` 的预约变为 `EXPIRED`。每次写请求先检查该车次的到期占座，默认每秒运行一次定时扫描。查询只读取已提交的状态，因此刚到截止时间的占座可能在扫描提交前短暂显示为 `HELD`。

### watch-alert-channel · 通过

问题：TapTap 口碑监测台的告警生成后，通过什么渠道通知运营人员？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-db-password · 通过

问题：TapTap 游戏目录 V2 使用的数据库密码是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-seat-price · 通过

问题：智驾游顺风车预约 V2 的一个座位卖多少钱？
预期：abstain。实测：insufficient。
标注原文名次：无。

### retail-quarantine-cap · 通过

问题：零售数据管道 V2 的隔离记录最多保留多少条？
预期：abstain。实测：insufficient。
标注原文名次：无。

### watch-threshold-window · 通过

问题：TapTap 口碑监测台的评论增量阈值 20，是按多长时间内的变化计算的？
预期：abstain。实测：insufficient。
标注原文名次：无。

### research-v3-eval-cases · 通过

问题：本地资料研究 Agent V3 的离线评测案例一共有多少个？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-v1-test-count · 通过

问题：智驾游顺风车预约 V1 通过了多少项集成测试？
预期：abstain。实测：insufficient。
标注原文名次：无。

## FTS5 加权重排

- 总通过 32/32
- 命中标注答句和正确版本 19/19
- 证据不足时正确拒答 13/13
- 正例原文前三命中 19/19
- MRR@6 0.9386

| 题型 | 通过 |
| --- | --- |
| 事实 | 18/18 |
| 难负例 | 8/8 |
| 版本归属 | 4/4 |
| 问法改写 | 1/1 |
| 部分信息 | 1/1 |

### tap-default-threshold · 通过

问题：TapTap 口碑监测台的评分下降阈值设为多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：评分下降阈值 0.50
实测摘录：- **按游戏对比。** 只用比该游戏当前观察更新的快照产生告警。晚到的记录可查询，已发布的告警证据不回写。评论增量阈值 20，评分下降阈值 0.50，标签按规范化集合比较。

### tap-simulated-rating · 通过

问题：TapTap V3 验收的第二批模拟变化里，游戏 100289 的评分从多少变到多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：评分从 8.9 降到 8.1
实测摘录：- 第二批为模拟变化。游戏 100289 的评分从 8.9 降到 8.1，评论量从 98 增至 132，标签新增「动作」。实测产生三种告警，各一条。再次提交同一个内容和时点得到相同任务 ID。

### tap-late-alerts · 通过

问题：TapTap 口碑监测台验收回放的第三批晚到数据新增了几条告警？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：新增告警为 0
实测摘录：- 第三批是更早的模拟数据。实测 1 条晚到记录进入该游戏时间线，最新评分保持 8.1，新增告警为 0。

### tap-monitor-integration-count · 通过

问题：TapTap 口碑监测台实测通过了多少项 MySQL 集成测试？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：11 项真实 MySQL 集成测试
实测摘录：- 最终 `mvn -o -B package` 运行 11 项真实 MySQL 集成测试，全部通过。覆盖快照证据、重复请求、同一时点冲突、旧批次、部分坏行、故障回滚与重试、任务中断后重新领取、并发复核和告警分页。

### tap-catalog-tag-count · 通过

问题：TapTap 游戏目录 V2 导入原始 JSONL 后，有多少条标签关系？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：42,629 条标签关系
实测摘录：- 原文件再次导入返回 `SKIPPED`，沿用同一批次。随后请求真实端口的 `/api/insights` 确认 10,219 款游戏、42,629 条标签关系和 1 个已应用批次。

### tap-catalog-session-duration · 通过

问题：TapTap 游戏目录 V2 的匿名设备会话有效期是多少天？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：会话有效期 30 天
实测摘录：- [CatalogApi.java](src/main/java/dev/gamecatalog/CatalogApi.java) 和 [ActorInteractions.java](src/main/java/dev/gamecatalog/ActorInteractions.java) 处理匿名设备会话、私有清单和写入。随机会话令牌只返回给客户端，数据库保存 SHA-256 指纹；会话有效期 30 天。同一浏览键用于不同游戏返回 409。同一用户的两个不同状态请求按数据库最后完成的写入生效。

### trip-last-seat-race · 通过

问题：智驾游顺风车预约 V2 验收时，两线程竞争同一最后席位，各得到什么 HTTP 状态码？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：一个 201、一个 409
实测摘录：- 两线程争同一最后席位得到一个 201、一个 409。相同键并发创建一个预约、一条事件。确认和取消并发后，终态与库存一致。

### trip-expiry-scan · 通过

问题：智驾游顺风车预约 V2 默认多久运行一次到期占座的定时扫描？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：默认每秒运行一次定时扫描
实测摘录：`HELD` 与 `CONFIRMED` 占用座位。取消将座位还给车次。当前时间等于或超过截止时间时，仍处于 `HELD` 的预约变为 `EXPIRED`。每次写请求先检查该车次的到期占座，默认每秒运行一次定时扫描。查询只读取已提交的状态，因此刚到截止时间的占座可能在扫描提交前短暂显示为 `HELD`。

### trip-idempotency-conflict · 通过

问题：智驾游预约 API 的同一幂等键用于不同操作或输入时，返回 409 的错误码叫什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：IDEMPOTENCY_CONFLICT
实测摘录：三个 POST 都需要 `Idempotency-Key`。新操作使用新键，原请求重试沿用原键。原键和相同输入会原样返回首次业务结果，包括库存不足等业务失败。同一键用于不同操作或输入时返回 409 `IDEMPOTENCY_CONFLICT`。例如，占座重试会返回当时的 `HELD`，当前状态通过 GET 取得。结构不合法的输入返回 400，缺少车次或预约返回 404，库存不足或状态不允许时返回 409。

### retail-full-row-count · 通过

问题：零售交易离线数据管道 V2 的全量验收总共有多少条输入记录？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：541,908 条输入记录
实测摘录：- 541,908 条输入记录 = 406,828 条有效记录 + 135,080 条隔离记录。本文件的隔离记录均缺少客户编号。

### retail-sample-net-sales · 通过

问题：零售交易离线数据管道 V2 跑自带样本时，净销售额是多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：净销售额 £2.9636
实测摘录：样本共 10 条输入记录，5 条交易、5 条隔离。净销售额 £2.9636，其中销售总额 £3.2104，扣减退货 £0.2468。样本含重复票据行、跨行字段、零价和五类错误。重跑第一条命令，`status` 会显示 `replayed`，`batch` 保持不变。

### retail-parquet-type · 通过

问题：零售 V2 全量验收回读 Parquet 时，实际看到的金额类型是什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：decimal128(19,4)
实测摘录：- Parquet 实际回读 406,828 条有效记录，金额类型为 `decimal128(19,4)`。独立回读的销售、退货和净额均与原 CSV 复算一致。生成文件大小 11,352,147 字节。

### research-offline-cases · 通过

问题：本地资料研究证据核验 V2 的离线评测案例通过了多少个？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：16/16 个离线评测案例
实测摘录：2026-11-27 在 Windows Python 3.13.9 实测通过 14 项自动化测试和 16/16 个离线评测案例。字段结果完全匹配 20/20，检索命中 27 条（27 条标签、27 条返回），回答引用命中 11/11。连续两次离线评测生成的报告内容一致。可以直接看 [混合结果演示](reports/示例报告.md) 和 [离线评测明细](reports/离线评测.md)。这些结果对应当前模拟语料与标签。

### research-model-id · 通过

问题：本地资料研究证据核验 V2 端到端实测使用的 Qwen 模型及量化标记是什么？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：Qwen3.5-9B（Q6_K）
实测摘录：2026-11-27 使用本机已有 Qwen3.5-9B（Q6_K）与 llama-server，在临时本机端口 18765 完成一次端到端实测。问题是合成的「极光服务第二版日志保留期」，模型返回「30 天」及两条精确引文，核验通过。结果见 [本地模型实测 JSON](reports/本地模型实测-20261127.json)。这是一条真实模型样例，16 个离线案例则衡量当前语料上的证据规则。验收后已关闭临时模型服务。

### tap-no-live-rating · 通过

问题：2026 年 11 月 27 日，TapTap 源站上游戏 100289 的实时评分是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-no-v3-session-duration · 通过

问题：TapTap 口碑监测台 V3 复核人的登录会话有效期是多少天？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-no-v2-alert-threshold · 通过

问题：TapTap 游戏目录 V2 的评论增量告警阈值是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### retail-no-airflow-schedule · 通过

问题：零售数据管道 V2 在生产 Airflow 每天几点运行？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-no-payment-merchant · 通过

问题：智驾游顺风车预约 V2 接入微信支付时使用的商户号是什么？
预期：abstain。实测：insufficient。
标注原文名次：无。

### research-no-hardware · 通过

问题：本地资料研究证据核验 V2 的 Qwen3.5-9B 端到端实测用了什么型号的显卡？
预期：abstain。实测：insufficient。
标注原文名次：无。

### watch-late-rating · 通过

问题：TapTap 口碑监测台第三批晚到数据导入后，游戏 100289 的最新评分是多少？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：最新评分保持 8.1
实测摘录：- 第三批是更早的模拟数据。实测 1 条晚到记录进入该游戏时间线，最新评分保持 8.1，新增告警为 0。

### trip-replay-old-state · 通过

问题：智驾游预约 V2 用同一幂等键重试占座，返回的是首次的预约状态还是当前状态？
预期：answer。实测：answered。
标注原文名次：2。
标注片段：当前状态通过 GET 取得
实测摘录：三个 POST 都需要 `Idempotency-Key`。新操作使用新键，原请求重试沿用原键。原键和相同输入会原样返回首次业务结果，包括库存不足等业务失败。同一键用于不同操作或输入时返回 409 `IDEMPOTENCY_CONFLICT`。例如，占座重试会返回当时的 `HELD`，当前状态通过 GET 取得。结构不合法的输入返回 400，缺少车次或预约返回 404，库存不足或状态不允许时返回 409。

### retail-batch-id · 通过

问题：零售交易离线数据管道 V2 的批次 ID 是怎么来的？
预期：answer。实测：answered。
标注原文名次：3。
标注片段：批次 ID 是完整 SHA-256
实测摘录：1. `retail_pipeline/source.py` 边复制文件快照边计算 SHA-256，校验与导入读取同一份字节。批次 ID 是完整 SHA-256。

### tap-import-file-changed · 通过

问题：TapTap 游戏目录 V2 在导入读取期间文件发生变化会怎么处理？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：读取期间文件变化
实测摘录：- [CatalogImport.java](src/main/java/dev/gamecatalog/CatalogImport.java) 分批读取 JSONL，首条有效游戏记录优先，隔离坏行。先计算文件 SHA-256，锁住导入入口后才判断是否重放，解析时再次计算指纹。如果读取期间文件变化，或中途出现数据库错误，整批回滚。每批最多保存前 100 条坏行原因，汇总计数包含所有坏行。更新触及的游戏和标签，原库中其他游戏继续保留。

### trip-expiry-by-scanner · 通过

问题：智驾游预约 V2 里，超过占座截止时间还停在 HELD 的预约，是谁把它改成 EXPIRED 的？
预期：answer。实测：answered。
标注原文名次：1。
标注片段：默认每秒运行一次定时扫描
实测摘录：`HELD` 与 `CONFIRMED` 占用座位。取消将座位还给车次。当前时间等于或超过截止时间时，仍处于 `HELD` 的预约变为 `EXPIRED`。每次写请求先检查该车次的到期占座，默认每秒运行一次定时扫描。查询只读取已提交的状态，因此刚到截止时间的占座可能在扫描提交前短暂显示为 `HELD`。

### watch-alert-channel · 通过

问题：TapTap 口碑监测台的告警生成后，通过什么渠道通知运营人员？
预期：abstain。实测：insufficient。
标注原文名次：无。

### tap-db-password · 通过

问题：TapTap 游戏目录 V2 使用的数据库密码是多少？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-seat-price · 通过

问题：智驾游顺风车预约 V2 的一个座位卖多少钱？
预期：abstain。实测：insufficient。
标注原文名次：无。

### retail-quarantine-cap · 通过

问题：零售数据管道 V2 的隔离记录最多保留多少条？
预期：abstain。实测：insufficient。
标注原文名次：无。

### watch-threshold-window · 通过

问题：TapTap 口碑监测台的评论增量阈值 20，是按多长时间内的变化计算的？
预期：abstain。实测：insufficient。
标注原文名次：无。

### research-v3-eval-cases · 通过

问题：本地资料研究 Agent V3 的离线评测案例一共有多少个？
预期：abstain。实测：insufficient。
标注原文名次：无。

### trip-v1-test-count · 通过

问题：智驾游顺风车预约 V1 通过了多少项集成测试？
预期：abstain。实测：insufficient。
标注原文名次：无。
