# 公开论文试读语料来源与核验

核验日期：**2026-12-21**（Asia/Shanghai）。`manifest.json` 是机器可读清单，本目录的 PDF 是从 arXiv 下载的原始版本文件，没有改写正文；运行 `--demo` 时才按清单提取指定页并建立临时索引。

## 四篇论文、八个版本

作者姓名按 arXiv API 返回顺序完整保留。日期为首次提交日期与本版提交日期（UTC 日期）。四个 arXiv 标识在本次核验时，其各版本摘要页均标示 **CC BY 4.0**，许可链接为 <https://creativecommons.org/licenses/by/4.0/>。

1. **Chain-of-Thought Prompting Elicits Reasoning in Large Language Models** — Jason Wei, Xuezhi Wang, Dale Schuurmans, Maarten Bosma, Brian Ichter, Fei Xia, Ed Chi, Quoc Le, Denny Zhou。标识 <https://arxiv.org/abs/2201.11903>，初版与较新版的标题大小写不同，按各版原文登记。
2. **Mamba: Linear-Time Sequence Modeling with Selective State Spaces** — Albert Gu, Tri Dao。标识 <https://arxiv.org/abs/2312.00752>。
3. **Tree of Thoughts: Deliberate Problem Solving with Large Language Models** — Shunyu Yao, Dian Yu, Jeffrey Zhao, Izhak Shafran, Thomas L. Griffiths, Yuan Cao, Karthik Narasimhan。标识 <https://arxiv.org/abs/2305.10601>。
4. **SWE-bench: Can Language Models Resolve Real-World GitHub Issues?** — Carlos E. Jimenez, John Yang, Alexander Wettig, Shunyu Yao, Kexin Pei, Ofir Press, Karthik Narasimhan。标识 <https://arxiv.org/abs/2310.06770>。

PDF 清单及实测入库结果如下。页码是 **1 起始的原 PDF 页码**，不是重编号后的选页序号；段落数是 `Library.seed` 实际提取并写入临时库的数量。

| 文档键 | 清单版本 | arXiv 版本页 | 首次提交 | 本版日期 | 选读原 PDF 页（页数） | 入库段落 |
|---|---|---|---|---|---:|---:|
| `cot-prompting` | `v1` | [2201.11903v1](https://arxiv.org/abs/2201.11903v1) | 2022-01-28 | 2022-01-28 | 第 1–9、13、16 页（11） | 60 |
| `cot-prompting` | `v6` | [2201.11903v6](https://arxiv.org/abs/2201.11903v6) | 2022-01-28 | 2023-01-10 | 第 1–9、16–22 页（16） | 69 |
| `mamba` | `v1` | [2312.00752v1](https://arxiv.org/abs/2312.00752v1) | 2023-12-01 | 2023-12-01 | 第 1–37 页（37） | 190 |
| `mamba` | `v2` | [2312.00752v2](https://arxiv.org/abs/2312.00752v2) | 2023-12-01 | 2024-05-31 | 第 1–36 页（36） | 183 |
| `tree-of-thoughts` | `v1` | [2305.10601v1](https://arxiv.org/abs/2305.10601v1) | 2023-05-17 | 2023-05-17 | 第 1–11 页（11） | 76 |
| `tree-of-thoughts` | `v2` | [2305.10601v2](https://arxiv.org/abs/2305.10601v2) | 2023-05-17 | 2023-12-03 | 第 1–14 页（14） | 86 |
| `swe-bench` | `v1` | [2310.06770v1](https://arxiv.org/abs/2310.06770v1) | 2023-10-10 | 2023-10-10 | 第 1–10 页（10） | 61 |
| `swe-bench` | `v3` | [2310.06770v3](https://arxiv.org/abs/2310.06770v3) | 2023-10-10 | 2024-11-11 | 第 1–11 页（11） | 62 |

合计 **4 篇论文、8 个版本、146 个指定页、787 个段落**。8 条内置试问一一绑定版本。选页并非只有摘要：Mamba 与 Tree of Thoughts 的两版均覆盖各自 PDF 全部页；CoT 两版都选到附录页（v1 为第 13、16 页，v6 为第 16–22 页）；SWE-bench 两版都选到正文后的伦理、可复现性与致谢声明页。清单之外的 PDF 页不进入索引，原始完整 PDF 仍保留在本目录，可由页面链接打开。

## 文件指纹

以下 SHA-256 对应 `papers/` 中的完整 PDF 原始字节，下载后逐一计算并与清单核对吻合；每次临时入库也会重新核对，失配不会形成一个新版本。

| 文件 | 字节 | SHA-256 |
|---|---:|---|
| `papers/2201.11903v1.pdf` | 1,454,242 | `3d40493ec4bcba922882db6e29e394eb9a2449721a5eb94f05e47aee7ad46752` |
| `papers/2201.11903v6.pdf` | 891,773 | `7d9f878c23b460e4566aa4ec9201b1abfb3b8faefb2b1356e411cb90fef72a12` |
| `papers/2312.00752v1.pdf` | 1,293,868 | `83044ebdd02276f922b6d0915a344f0c501fc7c214d1b88622c33971bb149199` |
| `papers/2312.00752v2.pdf` | 1,168,615 | `adf70ed1803c85b1899dec3e21f3af0b124411439e8654b840ea65f7b9f52b2e` |
| `papers/2305.10601v1.pdf` | 766,323 | `1f1a8cc4069ce2a5fa462d39405a7eda63b3145a310114662325439ba6859c84` |
| `papers/2305.10601v2.pdf` | 799,685 | `79c5237e3f63953a73f2b0d6894327702ee1f7e981450c251bb1b5cb4f8d7b8f` |
| `papers/2310.06770v1.pdf` | 6,139,359 | `dffbba18e814e495b103078cdc2f833ae2392a030f6beb21b07e1fa5252501ba` |
| `papers/2310.06770v3.pdf` | 4,533,722 | `f7e8e1df64129742b8199a21a042734519a823a1dafd6f48f8f3ddcfb48ee296` |

元数据取自 arXiv API 返回的题名、作者、首次提交/更新时间和版本列表，再对照各版本摘要页的作者与许可标签；抓取时间为 2026-12-21T08:17:15Z。arXiv 上的记录日后可能更新，清单固定的是上述具体版本文件，不跟随最新版移动。API 缓存只作核验旁证，位于被忽略的 `.runtime/`，不是运行时依赖。

## 试读边界

- **真实来源，不代表人工整理过的黄金文本。** PDF 由 `pypdf` 提取，保留原文英文、换行和数学排版，可能出现页眉页脚、分栏顺序、连字或 `/uni…` 等噪声，没有手工修订抽取文本。引用弹窗返回数据库中的原始提取段及该版本 PDF 的 SHA-256；需要更顺眼的阅读可点开原 PDF。
- **按页约束是索引边界。** 服务只为清单选中的页建立段落；不同版本是独立文档版本，提问时固定到单一版本。保留原 PDF 页号，便于把摘录核回原页，不会因为只选部分页而把第 16 页写成第 10 页。
- **公开试读默认离线。** 临时库不写个人库。页面里的 8 条示例用于核对选页摘录和版本归属；真实浏览器点击引文可看到原文句和页码。自动用例对全部示例检查“有答案、引文属于绑定版本、引文页在选页内、默认不调用模型”。
- **烟测不是效果评测。** 这些示例是看过真实提取结果后选定的可答路径，不能推出整篇论文或任意新问题的准确率。显式云端功能的真实调用仅验证连接、生成、引文回查与降级展示，不把一次输出当成模型质量结论。

复现索引与页面：

```powershell
python -X utf8 -B -m unittest discover -s tests -p "test_public_demo.py" -v
python -X utf8 -B -m research_v3 serve --demo --port 8771
```

界面验收与调用边界见[项目验收记录](../docs/验收记录.md)。
