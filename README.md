# 研究 Agent V3 · 本地文档工作台

导入实际 Markdown、UTF-8 文本或文字型 PDF 后，用自然语言查资料。每条答复可以点到所引段落，查看来源文件、版本、行号或页码及 SHA-256。默认使用每份文档最近录入版，也可固定历史版本。

## 本机运行

需要 Python 3.11 或以上，SQLite 须启用 FTS5。

```powershell
python -X utf8 -B -m research_v3 serve --seed --port 8771
```

打开 [本地工作台](http://127.0.0.1:8771/)。`--seed` 导入来自四个实际项目的五份引用快照。[演示语料来源](demo_corpus/PROVENANCE.md)。重复导入不会反复创建版本，也不会把旧版切回当前。默认数据库位于 `.runtime/research.sqlite3`。

Markdown、TXT、离线回答与评测使用标准库。导入文字型 PDF 需安装可选依赖：

```powershell
python -m pip install -r requirements-pdf.txt
```

源文件上限 8 MiB。PDF 须未加密，最多 120 页。扫描图片须预先 OCR。文字抽取普通 PDF 以页为位置，Markdown/TXT 以行段为位置。原始文件哈希取原始字节，索引内原文会统一换行。

## 引用怎样核验

- 登记文档代号、标题和版本。相同代号及版本的同内容请求复用，不同内容会返回冲突。新版本和索引一起发布，旧引用仍可访问。
- SQLite FTS5 提供关键词检索。重排综合中文重叠字对、英文词、正文覆盖、段落标题和版本，查找有对应原文的证据。
- 离线模式返回完整原文段落或列表项。对局部证据不能支持的实时数据问题、范围冲突及低覆盖问题，显示不能作答的原因。
- 模型可选。模型读取当前匹配段落，按指定 JSON 结构选择引文编号。服务端按编号还原本次给出的完整段落，不接受模型改写、截掉条件或引用范围之外的内容。模型不会因这个项目执行文档里的指令或调用外部工具。

原文核验可以检查版本、来源和文字是否一致。开放式问题的语义、资料真实性和结论是否充分仍需要人工复核。项目支持本机回环，文档快照保留在应用数据库中。

## 可选本地模型

先运行支持 OpenAI 兼容 `/v1/chat/completions` 和 `response_format: json_schema` 的本机服务，再启动工作台：

```powershell
python -X utf8 -B -m research_v3 serve --seed --port 8771 --model '机器上的实际模型 ID' --model-port 1235
```

查询也可直接使用命令行：

```powershell
python -X utf8 -B -m research_v3 ask 'TapTap 口碑监测台的评分下降阈值设为多少？'
```

`--model` 配置时只请求 `127.0.0.1` 的对应端口。若未配置，网页上仍可完整使用离线检索、问答、文档导入和引用回查。

## 复验

```powershell
python -X utf8 -B -m unittest discover -s tests -v
python -X utf8 -B -m research_v3 evaluate --json reports/evaluation.json --markdown reports/真实文档固定题评测.md
```

评测在独立的新数据库上导入同批资料，再分别运行 BM25 和加权重排。[固定题评测](reports/真实文档固定题评测.md) · [本机验收](docs/验收记录.md) · [设计](docs/设计与实现.md) · [复做路线](docs/复做路线.md)
