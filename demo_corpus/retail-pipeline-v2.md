# 零售交易离线数据管道 V2

读取 Online Retail 发票明细，将销售、退货和隔离结果装入 SQLite，按日和国家生成汇总，并逐批核对输入行数和金额。提供命令行报告、离线 HTML 看板和可选 Parquet 明细导出。

本地工程证据见 [全量验收](docs/验收记录.md)。后续动手从 [复做入口](docs/复做手册.md) 开始。

## 先跑自带样本

在本目录用 PowerShell 7 执行。核心链路使用 Python 3.11 及以上版本和内置 SQLite，无需安装依赖。

```powershell
$loaded = python -X utf8 -m retail_pipeline --db output/demo.sqlite3 load tests/fixtures/retail.csv | ConvertFrom-Json
$loaded
python -X utf8 -m retail_pipeline --db output/demo.sqlite3 report $loaded.batch
python -X utf8 -m retail_pipeline --db output/demo.sqlite3 verify
python -X utf8 -m retail_pipeline --db output/demo.sqlite3 report $loaded.batch --html > output/demo-report.html
```

样本共 10 条输入记录，5 条交易、5 条隔离。净销售额 £2.9636，其中销售总额 £3.2104，扣减退货 £0.2468。样本含重复票据行、跨行字段、零价和五类错误。重跑第一条命令，`status` 会显示 `replayed`，`batch` 保持不变。

## 用原项目的数据跑全量

```powershell
$source = '../career-projects/beginner-de-project/data/OnlineRetail.csv'
$loaded = python -X utf8 -m retail_pipeline --db output/full.sqlite3 load $source | ConvertFrom-Json
$loaded
python -X utf8 -m retail_pipeline --db output/full.sqlite3 verify
python -X utf8 -m retail_pipeline --db output/full.sqlite3 report $loaded.batch
python -X utf8 -m retail_pipeline --db output/full.sqlite3 report $loaded.batch --json > output/full-report.json
python -X utf8 -m retail_pipeline --db output/full.sqlite3 report $loaded.batch --html > output/full-report.html
python -X utf8 tools/reconcile_full.py $source output/full-report.json
Invoke-Item -LiteralPath output/full-report.html
```

`load` 只读原 CSV。数据文件由原项目提供，目录单独移走时仍可用合成样本运行。JSON 包含所有日 × 国家汇总，HTML 只展示批次级统计及国家排名，可以直接离线打开。

如需导出有效交易明细和回读核验，使用装有 PyArrow 的 Python。本机已用 PyArrow 21.0.0 实测。

```powershell
python -m pip install -r requirements-parquet.txt
python -X utf8 -m retail_pipeline --db output/full.sqlite3 export-parquet $loaded.batch output/full.parquet
python -X utf8 tools/reconcile_full.py $source output/full-report.json --parquet output/full.parquet
```

## 数据规则

- 表头固定为原始 CSV 的八列。先检测 UTF-8（兼容 BOM），否则按 Windows-1252 解析。记录序号从表头后第一条开始，另保留实际起止行号。字段数量错误可以隔离，无法可靠恢复记录边界的 CSV 错误会使整批回滚。
- 有效记录要求可归一化的正整数客户 ID，以及非空发票编号、商品编码、国家。日期采用月/日/年格式并校验实际日期和时间，按源数据本地日汇总。描述可为空。有效重复行按不同原始记录保留。
- 发票编号以 `C` 或 `c` 开头且数量为负的行计退货，其他发票数量须为正才入销售。价格允许零，最多四位小数且非负。单价、行金额和聚合金额均用万分之一英镑的整数表示，超出 SQLite 汇总整数范围时报错并回滚。
- 报告显示销售总额、取绝对值后的退货金额及净额。销售与退货的票据数分别去重，客户数覆盖所有有效记录，无法确认归属的客户行进入隔离。初次命中的拒绝原因与原始字段存入 `quarantine`。

## 批次、重试与对账

1. `retail_pipeline/source.py` 边复制文件快照边计算 SHA-256，校验与导入读取同一份字节。批次 ID 是完整 SHA-256。
2. `retail_pipeline/store.py` 使用 `BEGIN IMMEDIATE` 串行化写者。在同一事务登记批次、写详情和隔离、生成两层汇总并核对，任何一个步骤报错都可按原命令重试。
3. 输入内容相同就复用已提交批次。同一文件改动字节后得到新批次，报告按单个批次运行。文件级幂等不消除不同文件之间重叠的业务行。
4. 对账检查明细与隔离的行号覆盖和互斥，通过 SQL 逐组比对日 × 国家汇总，再比对批次行数、金额及退货扣减关系。独立验收脚本直接读取全量 CSV，用 `Decimal` 重算源数据与导出结果。
5. Parquet 用固定四位小数的 Decimal 列，按原记录序号写出。先完成同目录临时文件和刷盘，最后替换目标文件。它是可重建的已提交明细导出。运行生成物保存在 `output/`。

```powershell
python -X utf8 -m unittest discover -s tests -v
```

测试覆盖金额与隔离、行号、重放竞争、内容变化、事务末段异常、CSV 解析中断、聚合偏差、看板转义及 Parquet 发布。无 PyArrow 时跳过 Parquet 专用测试。

项目以单机批处理为边界。购物发票与电影评论缺少可验证的共同身份，所以本版仅使用零售数据。完整 Airflow 部署的历史证据见原项目。当前 V2 的工程实现和验证由 Codex 执行，个人独立复做还需后续验收。

# 全量验收记录

日期 2026-11-27。环境 Windows、Python 3.13.9、SQLite 3.51.0、PyArrow 21.0.0。操作与验证由 Codex 执行。

## 全量批次

输入为原项目 `data/OnlineRetail.csv`，45,580,626 字节，检测为 UTF-8。源文件 SHA-256 与数据库批次 ID 相同，重放后再次核对了源文件 SHA-256。

```text
0862b07f7181718695fdaeafa11b2a104de545465020ec58972bcb19f9b7f9a2
```

- 541,908 条输入记录 = 406,828 条有效记录 + 135,080 条隔离记录。本文件的隔离记录均缺少客户编号。
- 有效记录包括 397,923 条销售行和 8,905 条退货行，覆盖 4,372 个客户。销售发票 18,535 张，退货凭证 3,654 张。
- 销售总额 £8,911,392.9040，扣减的退货金额 £611,342.0900，净销售额 £8,300,050.8140。
- 日 × 国家汇总 1,682 组。独立脚本用 Python `Decimal` 重算每组净额，并核对每个批次级计数。初次全量加载观察值约 12.5 秒，为本机单次运行。
- Parquet 实际回读 406,828 条有效记录，金额类型为 `decimal128(19,4)`。独立回读的销售、退货和净额均与原 CSV 复算一致。生成文件大小 11,352,147 字节。

## 实测路径

- `load` 首次输出 `loaded`，对原文件重放输出 `replayed`，两次批次 ID 相同。重放后 `verify` 显示 `verified_batches: 1`。
- `python -B -X utf8 -m unittest discover -s tests -v` 共 9 项通过。并发进程读相同文件字节时只发布一次。用真实 SQLite 触发器在写批次汇总时制造失败，已提交的批次和报告一致，失败批次的元数据、交易、隔离和汇总一并回滚，去掉故障后可重试成功。
- `python -X utf8 tools/reconcile_full.py $source output/full-report.json --parquet output/full.parquet` 输出相同批次指纹、金额、1,682 组日国汇总和 406,828 条 Parquet 明细。
- 无外部数据时已用内置合成文件实际运行，10 条输入、5 条有效、5 条隔离，净额 £2.9636。
- 全量生成的 [HTML 看板](../output/full-report.html) 和 [JSON 报告](../output/full-report.json) 可在此工作区查看。使用 Edge 检查了桌面布局和 390 像素宽的移动布局。`output/` 是可重建的本地目录，源码快照通过 `.gitignore` 排除它。使用 [README](../README.md) 的全量命令可重建。

## 口径和边界

本版的去重粒度为文件字节。不同批次若含相同交易行，仍分别报告。独立客户数覆盖有效销售及退货，和原项目历史报表的客户口径不同。未提供跨文件货币转换、源系统订单主键映射和跨服务调度。测试结果属于工程参考实现，用户的动手复做另行验收。
