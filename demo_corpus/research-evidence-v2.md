# 本地资料研究 · 证据核验版

从人工审批的本地资料中回答明确的字段问题。每条回答附来源、行号、原文与文件 SHA-256。证据缺失或相互冲突时，报告会指出哪项还需要核对。离线模式使用 Python 标准库，可以作为 Local Deep Researcher 的独立复现和练习参考。

## 在 Windows 运行

需要 Python 3.10 或以上。在 PowerShell 打开项目目录，按以下命令运行。

```powershell
$env:PYTHONUTF8='1'
python -B research.py ask '极光第二版' '保留期' '批处理间隔' '加密算法'
```

示例会返回 `partial`。保留期有两份资料支持的 `30 天`。批处理间隔同时出现 `15 分钟` 和 `20 分钟`，报告会保留两条原文。加密算法当前缺少资料。极光和枫叶服务均为模拟语料。

```powershell
python -B research.py ask aurora-v1 retention --format json
python -B research.py ask aurora-v2 retention --draft .\fixtures\candidate.json
python -B research.py evaluate --output .\本次评测.md
python -B -m unittest discover -s tests -v
```

`--format json` 提供机器可读结果。`--output` 写入新的 UTF-8 文件，请指定已有目录中的新文件名。`ask` 遇到证据不足、部分回答或草稿拒绝仍返回审核结果，请读取 `status`。评测存在不匹配时退出码为 `1`，仍会输出报告。参数、输入文件或本机模型接口出错时退出码为 `2`。

## 如何追查一条回答

1. `sources.json` 指定主题、别名、字段与已审批文件。用明确主题和一个至十二个字段提问，两者都可用完整别名。版本独立，以主题 ID 为准。
2. `corpus.py` 只加载清单中 `corpus/` 目录内的 UTF-8 TXT 来源。每条记录由字段 ID、一个 Tab、完整取值组成。保留原文位置和文件 SHA-256。清单最多登记 30 份文件，每份上限 64 KiB。
3. `workflow.py` 按主题和字段定位摘录。对相同字段的所有已审批记录比对取值。草稿还会逐条检查证据 ID、原文和取值。冲突时保留相互冲突的摘录，暂不产生结论。
4. `reporting.py` 生成可读的 Markdown 或结构化 JSON。核对引用时，从证据 ID 找到对应的资料和行号。Windows 可用 `Get-FileHash -Algorithm SHA256 -LiteralPath .\corpus\aurora-v2-spec.txt` 复算文件指纹。

要换自己的资料，可以在新目录放 `sources.json` 和对应的 `corpus/`。按这里的清单格式登记主题、字段、文档和来源日期，再用 `python -B research.py --manifest 路径\sources.json ask 主题 字段`。录入前由人确认来源、版本和字段含义。版本不同请使用独立主题。

## 离线评测

`fixtures/eval.json` 中的字段结果、取值、证据和引用由人工标注。`evaluation.py` 对比这些标签和实际结果。案例包括版本隔离、相同字段跨主题隔离、来源冲突、部分回答、缺引、引用同主题的错误字段、引用旧版资料、引文篡改和改写取值。

2026-11-27 在 Windows Python 3.13.9 实测通过 14 项自动化测试和 16/16 个离线评测案例。字段结果完全匹配 20/20，检索命中 27 条（27 条标签、27 条返回），回答引用命中 11/11。连续两次离线评测生成的报告内容一致。可以直接看 [混合结果演示](reports/示例报告.md) 和 [离线评测明细](reports/离线评测.md)。这些结果对应当前模拟语料与标签。

## 可选本机模型模式

如已运行支持 `response_format: json_schema` 的 OpenAI 兼容本机服务，设置你加载的模型 ID 后运行。

```powershell
python -B research.py ask aurora-v2 retention --model '你的实际模型ID' --model-port 1235 --format json
```

客户端固定请求 `127.0.0.1` 的 `/v1/chat/completions`。它只发送有一致证据的字段及相关摘录。响应按与 `--draft` 相同的规则核验。没有可回答字段时跳过模型，模型服务异常会显式报错。已验证替身协议和错误输出拦截。

2026-11-27 使用本机已有 Qwen3.5-9B（Q6_K）与 llama-server，在临时本机端口 18765 完成一次端到端实测。问题是合成的「极光服务第二版日志保留期」，模型返回「30 天」及两条精确引文，核验通过。结果见 [本地模型实测 JSON](reports/本地模型实测-20261127.json)。这是一条真实模型样例，16 个离线案例则衡量当前语料上的证据规则。验收后已关闭临时模型服务。

## 适用边界

这个版本适合查结构一致的内部资料，例如带版本的值班手册或规范。它使用显式的主题与字段，按字面比对取值。不同写法可能触发冲突，需要人来解释。同一文件不能重复登记，复制到不同文件的内容是否构成独立证据仍由人判断。文件指纹用来标记所读版本，来源事实真伪和时效由审批与复核决定。

## 后续练习顺序

先复现三个字段的混合报告，再沿一条引用查到原文、行号和指纹。然后尝试把草稿里的引用换成同主题的另一个字段，观察拒绝原因，最后增加一个人工标注案例并复跑评测。每一步可以单独核对。
