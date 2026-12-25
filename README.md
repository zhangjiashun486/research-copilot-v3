# 研究 Agent V3 · 本地文章与技术文档问答

## 不调用模型，复核 128 个计分轮次

在仓库根目录运行。首条命令检查 2026-12-19 留出集逐轮计分与汇总的一致性，第二条重新执行本地检索回归，第三条运行自动化测试。完整测试需安装下文的 PDF 依赖及 PyMuPDF。

~~~powershell
python -B -X utf8 -m research_v3.audit docs/eval/holdout-v2-audit.json
python -B -X utf8 -m research_v3 evaluate --questions benchmarks/questions-v2.json
python -B -X utf8 -m unittest discover -s tests
~~~

[审计输入](docs/eval/holdout-v2-audit.json) 仅保留题号、分组、判定和评分标记。严格通过 116/128，应拒答的 29 轮中 27 轮正确。按主因归类，遗漏要点 4 轮、格式错误 3 轮、引文错误 2 轮、应拒答却作答 2 轮、应答却拒答 1 轮。工具按既有评分标记复核，无法代替人工重判原文。另有固定检索题 32 道，基线命中 28 道，重排后命中 32 道。2026-12-25 本地自动化测试共 90 项通过。

原始模型响应与运行日志仅保留在本地。旧版计分逻辑由 5 条合成观察独立验证，公开版本不需要原始评测文件。

## 工作方式

把文章或技术资料导入本机，按问题找出有依据的回答。点击引用可查看原文、版本、行号或 PDF 页码和文件指纹。**默认只用 CPU 在本机检索与摘录，不调用云端模型，即使已经配置 API 密钥也一样。** 只有在网页手动选择云端方式并提交，或在命令行显式指定 `--generate`，才会把所选版本内容发送给 DeepSeek 官方 API 生成带原文引用的总结、综合分析和解释。同一对话可围绕一个文档版本继续追问，超长文章会自动分块阅读。

## 从一篇文章开始

需要 Python 3.11 或以上，SQLite 启用 FTS5。在仓库根目录执行以下命令，打开 [本机工作台](http://127.0.0.1:8771/)。

~~~powershell
python -X utf8 -B -m research_v3 serve --demo --port 8771
~~~

`--demo` 使用独立临时库，只索引真实公开论文的选读页；不会写入个人文档库，重启后清空。内置 4 篇 arXiv 论文、每篇的 2 个版本，共 8 个版本、146 个指定 PDF 页、787 个可引用段落：

- Chain of Thought Prompting Elicits Reasoning in Large Language Models：`2201.11903v1`（2022-01-28）与 `v6`（2023-01-10）。
- Mamba: Linear-Time Sequence Modeling with Selective State Spaces：`2312.00752v1`（2023-12-01）与 `v2`（2024-05-31）。
- Tree of Thoughts: Deliberate Problem Solving with Large Language Models：`2305.10601v1`（2023-05-17）与 `v2`（2023-12-03）。
- SWE-bench: Can Language Models Resolve Real-World GitHub Issues?：`2310.06770v1`（2023-10-10）与 `v3`（2024-11-11）。

页面展示每版的原文/PDF 链接、作者、首次提交日期、本版日期、原 PDF 页码范围和许可。8 条试问各自固定到对应文档版本；它们验证的是小范围选页上的离线摘录，不是整篇论文的开放问答评测。英文页面摘录保留原文，PDF 页眉、脚注和公式可能带抽取噪声；点击引文可对照原 PDF 页。来源核验日期、原始文件哈希与选页见[公开语料来源记录](public_article_demo/PROVENANCE.md)。

早期教学文章《缓存实验》是模拟数据，只保留作回归测试语料，不再作为公开试读内容。

## 使用自己的文章

先用 Ctrl+C 退出试读，再运行下列命令。首次打开这条路径时会新建个人库，后续沿用同一文件。点击“导入”，选择本机文件，填写名称、文档标识和版本。文章有修订稿时沿用同一个标识，换一个版本号。

~~~powershell
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 serve --port 8771
~~~

兼容旧版的默认路径是 .runtime/research.sqlite3，可能已有五个项目的资料。旧命令 `seed`、`serve --seed` 和 `POST /api/demo/seed` 仍会向指定持久库写入历史回归语料，仅在需要复现旧实验时使用；`--demo` 不读写这个库，并关闭文档上传和试读库写入接口。评测另建临时库。

Markdown、TXT、离线回答与评测使用标准库。导入文字型 PDF 需安装可选依赖：

```powershell
python -m pip install -r requirements-pdf.txt
```

源文件上限 8 MiB。PDF 须未加密，最多 120 页。扫描图片须预先 OCR。文字抽取普通 PDF 以页为位置，Markdown/TXT 以行段为位置。原始文件哈希取原始字节，索引内原文会统一换行。同一版本的同一文件只有选读页范围也一致才复用；换选页范围请换新版本号，否则返回 409。旧索引缺少 PDF 选页记录时不会静默复用。

## 如何选择版本

- 省略版本时，每份文档默认查最近成功录入的版本。重复导入旧版不会改变当前版。
- 题目能定位到一份文档并写出 V1 等版本号时，可以直接检索该历史版本。标题难以匹配时，在文档库里选择“仅查此版”。
- 固定版本后，仍会校验问题里的名称和版本。条件冲突时不会跨库借用答案。

## 引用怎样核验

- 登记文档代号、标题和版本。相同代号、版本及规范化选读页范围的同内容请求才复用；不同内容或选页范围返回冲突。新版本和索引一起发布，旧引用仍可访问。
- SQLite FTS5 提供关键词检索。重排综合中文重叠字对、英文词、正文覆盖、段落标题和版本，查找有对应原文的证据。
- 离线模式返回完整原文段落或列表项。对局部证据不能支持的实时数据问题、范围冲突及低覆盖问题，显示不能作答的原因。
- 模型可选。模型读取当前匹配段落，按指定 JSON 结构选择引文编号。服务端按编号还原本次给出的完整段落，不接受模型改写、截掉条件或引用范围之外的内容。模型不会因这个项目执行文档里的指令或调用外部工具。

原文核验可以检查版本、来源和文字是否一致。开放式问题的语义、资料真实性和结论是否充分仍需要人工复核。项目支持本机回环，文档快照保留在应用数据库中。

## DeepSeek 生成式阅读

**配置密钥不会改变默认回答方式。** 网页初始始终选为“原文摘录”，命令行 `ask` 默认也走离线摘录（传入 `--model` 时走明确配置的本机模型）。服务发现密钥后只显示并启用云端选项，只有用户手动切换到 DeepSeek 云端模式并点击提交，才发送内容；CLI 只有显式传入 `--generate` 才调用云端。`--offline` 仍可传入，用来强制排除云端；无需每次重新输入密钥。服务启动时读取当前密钥，更换密钥后需重启。

在网页手动选择生成模式并提交后，后端通过 `https://api.deepseek.com/chat/completions` 将问题、所选版本的提取文本与段落定位、文档/版本元数据及本对话最近的已作答记录发往 DeepSeek 官方 API，模型名为 `deepseek-flash`（DeepSeek-V4.1-Flash-1214）。只调用这个官方聊天补全端点，不读取或发送密钥到其他服务。多份文章匹配时请先点击“仅查此版”。一次生成只读取一个版本；公开试读中也就是该版本清单列出的 PDF 页。

- **全文总结** 可直接提交空白输入，也可指定“概括文章的研究方法和局限”。
- **多段综合** 可问“结合样本设计与结论，哪些因素影响读者感受到的速度？”要求至少两段不同来源。
- **通俗解释** 可问“用一个生活类比解释为什么要把首次访问单独统计”。

单次直读以 **300 段、正文与段落标题合计 48,000 字符**为上限。任一上限超出时自动改用“分块笔记 → 归并回答”：全文最多 **1,500 段、360,000 字符**；每块最多 **120 段或 20,000 字符**，不拆开单个段落；最多 **20 块**，超过请先拆分文档（返回 413）。每个分块最多留 4 条笔记，归并后最多 6 条结论。中间笔记的编号会展开回它实际引用的原文段落，最终仍要求结论引文属于当前版本；综合模式至少引用两段不同原文。

模型必须显式返回 `decision`：可答时返回 `answer` 与至多 6 条带段落编号的结论；原文不足、超出范围或证据冲突时返回 `abstain`、三个允许的 `reason` 之一，且不得带 `claims`。空 `claims`、缺失或非法 `decision`、引用编号不存在/不足属于校验失败，分别记为 protocol 或 evidence 错误，绝不算正确拒答；上游/传输错误也不计入拒答。后端校验通过后才从本地还原引文，每个结论可以点回原文。带引用的无效或推测性文字不因此变成有依据；编号有效只能证明原文存在，结论是否合理仍需读者判断。旧的内部固定题评测只验证离线模式；生成式留出集评测另见下文。

### 多轮追问

网页“对话”下拉框可切换或查看最近对话，“新对话”清空当前对话。直接提问也会自动新建并保存对话；在同一对话里继续输入就是追问。对话首次定位到单一文档版本后会固定在这个版本，之后的追问沿用同一版本；需要换文章版本时请新建对话，显式切换会返回 409。

生成模式会带上最近至多 3 个已作答轮次（合计不超过 3,200 字符）帮助理解指代。这些历史只作上下文，不是新证据；每条结论仍必须引用当前所选版本的原文段落。离线摘录先单独检索本轮问题，证据不足时才尝试把上一轮已作答的问题作为上下文重检。

命令行先新建对话并取得输出中的 `id`，再在 `ask` 中用 `--conversation-id` 追加。`conversations` 列出最近对话，`conversation 对话ID` 查看完整轮次。

~~~powershell
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 new-conversation
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "那它的局限是什么？" --generate summary --conversation-id 对话ID
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 conversations
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 conversation 对话ID
~~~

密钥优先读取进程环境变量 `DEEPSEEK_API_KEY`。Windows 上若未设置该环境变量，还可读取当前用户通过 DPAPI 加密保存的 `%LOCALAPPDATA%/ResearchCopilotV3/deepseek.dpapi`，需当前 Python 环境有 pywin32。旧的 `OPENCODE_GO_API_KEY` 与 `go.dpapi` 不再读取。更换密钥后重启服务。请勿将密钥放入 HTML、源码或教学包。支持的命令行示例如下。

~~~powershell
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "为什么要把首次访问单独统计？"
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "为什么要把首次访问单独统计？" --offline
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "请总结全文" --generate summary
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "结合多个段落分析研究局限" --generate synthesis
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask "通俗解释文章的主要结论" --generate explain
~~~

## 可选本地模型

先运行支持 OpenAI 兼容 `/v1/chat/completions` 和 `response_format: json_schema` 的本机服务，再启动工作台：

```powershell
python -X utf8 -B -m research_v3 serve --demo --port 8771 --model '机器上的实际模型 ID' --model-port 1235
```

已导入文章的个人库也可直接查询。下例假设其中有一篇关于缓存的文章。

```powershell
python -X utf8 -B -m research_v3 --db .runtime/reading.sqlite3 ask '缓存实验的样本量是多少次请求？'
```

`--model` 配置时只请求 `127.0.0.1` 的对应端口。若未配置，网页上仍可完整使用离线检索、问答、文档导入和引用回查。

## 验证与教学

以下命令分别运行单元测试、旧固定回归题、生成式留出集评测和独立版本实验。单元测试使用模拟生成器，不调用云端。`evaluate-generation --dry-run` 只校验数据并列出分组；去掉 `--dry-run` 才会使用 DeepSeek 官方密钥、发送所选文章到官方 API 并消耗调用额度。

~~~powershell
python -X utf8 -B -m unittest discover -s tests -v
python -X utf8 -B -m unittest discover -s tests -p "test_public_demo.py" -v
node --check static/app.js
python -X utf8 -B -m research_v3 evaluate
python -X utf8 -B -m research_v3 evaluate --questions benchmarks/questions-v2.json
python -X utf8 -B -m research_v3 evaluate-generation --dry-run
python -X utf8 -B -m research_v3 evaluate-generation --json docs/eval/generation-holdout-v2-20261219.json --markdown docs/eval/generation-holdout-v2-20261219.md
python -X utf8 -B tools/compare_scope.py
~~~

2026-12-21 本轮收尾实跑：公开试读专项 **12 项通过**，全套 **85 项通过**（Python 3.13.9，18.461 秒）；`static/app.js` 语法检查通过。公开语料实际入库为 4 文档、8 版本、787 段；自动化覆盖选页范围、保留原 PDF 页号、同版异选页 409、非法选页 422、旧索引 PDF 不静默复用、版本边界、默认离线不调用生成器与显式云端调用。真实浏览器用 Mamba `v2` 完成离线摘录与手动选择云端后的通俗解释，后者经 8 块 map-reduce 返回 3 条带已核验原文引用的结论；这是一次功能烟测，不是效果评测。83 项与 10 项是修复选页复用前的记录，详见[验收记录](docs/验收记录.md)。

旧 32 道内部回归题覆盖事实查询、难负例、版本归属、问法改写和部分信息。五个项目的快照共 5 份文档、5 个版本、90 段。BM25 基线通过 28/32，MRR@6 为 0.8439。混合检索通过 32/32，其中应答 19/19、拒答 13/13、引文前三命中 19/19，MRR@6 为 0.9298。两种排序共用范围过滤和证据规则。这组题参与过开发调试，不能据此推断新文章的问答效果。

新 `generation-holdout-v1` 用 29 个另行编写的合成文档版本、122 条定义任务（含 6 段两轮对话，按轮计 128 条）测量真实 DeepSeek 路径。2026-12-19 以 4 并发实跑一轮：严格通过 **106/128（82.8%）**；正向格式与引用校验通过 96/99，负向正确拒答 17/29；要点覆盖 272/298 且均有引文；共 164 次 API 调用，664,528 tokens，墙钟 182.4 秒。另有 3 条结构或笔记被服务端拒绝。要点按冻结的词组与同一条结论的证据规则判定，是自动代理指标而不是人工语义评分；完整数字、逐题失败和口径见[本轮生成式留出集报告](docs/eval/generation-holdout-v1-20261219.md)。这组题是合成留出集，不能当作真实文章或通用事实正确率。该轮是切换默认通道且尚未引入显式 `decision` 协议前经 OpenCode Go 测得的冻结记录；原报告不改写。

`generation-holdout-v2` 保留同一组文档与任务，把原 298 条（含多组 AND）边界规则拆为 **331 个独立原子事实**，并用显式 `decision` 把回答、拒答、协议错误和证据错误分开。旧报告没有保存显式决定，不能事后冒充新协议通过率；`reattribute-generation` 只重套原子规则审计已保存的旧回答文本：原正向已作答的 96 条中，旧规则 89/96、原子规则 **93/96** 条全部通过，恢复的 4 条都是复合规则计分粒度造成的假阴性，另有 3 条真实未覆盖。重归因见[旧报告原子化审计](docs/eval/generation-holdout-v1-20261219-reattribution.md)。

2026-12-19 晚间经 **DeepSeek 官方 API / `deepseek-flash`**、4 并发对冻结 v2 数据实跑一轮：严格通过 **116/128（90.6%）**；正向全部原子要点有据 **89/99**、正向格式与引用校验通过 93/99（另 1 条模型提前显式拒答），负向显式正确拒答 **27/29**；原子要点覆盖/有据均为 301/331。5 条校验拒绝分为 protocol 3 条、evidence 2 条，单列且不计拒答；共 156 次 API 调用（重试事件 0），输入 558,666、输出 38,421、合计 597,087 tokens，墙钟 54.2 秒。逐题见[官方 API v2 报告](docs/eval/generation-holdout-v2-20261219.md)。这是单轮合成留出集自动指标；旧 v1 与本次 v2 的通道、协议、评分粒度都不同，**不是受控的因果对比**，不能把 106→116 全归功于模型或新协议，也不能把本轮分数当作真实文章泛化。看到结果后没有继续修改提示词或分块阈值，以免对这组题过拟合；若以后要改，应先在独立的新留出集上预注册方案再验证。


[架构、改动对比与剩余问题](docs/设计与实现.md) · [动手复做](docs/复做路线.md) · [公开论文来源与核验](public_article_demo/PROVENANCE.md) · [回归语料来源](demo_corpus/PROVENANCE.md) · [历史与本轮验收](docs/验收记录.md)
