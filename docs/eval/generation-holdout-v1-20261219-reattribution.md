# 旧生成评测报告重归因（不替代真实重跑）

- 旧报告 schema 1；旧模型 `deepseek-v4.1-flash`；旧记录 strictPassed 106/128。
- 该数字按旧口径保留在原始报告。旧报告没有保存任何一条显式 `decision`，因此这里不计算新协议通过率。
- 旧观察：answerTextRecorded=108, implicitEmptyClaims=17, serverRejected=3。

## 旧观察如何归类

| 旧保存结果 | 条数 | 新协议下的可确认事实 |
| --- | ---: | --- |
| answered，正/负预期 | 108（96/12） | 有回答文本和引用；未记录显式 decision。负向预期中的 12 条是回答了应拒答问题，不是正确拒答。 |
| insufficient 且 claims 空 | 17 | 只证明旧系统得到了空 claims；没有显式 decision，不能算已证明的正确拒答。 |
| rejected | 3 | 服务端旧校验拒绝，不是 abstain；旧报告没有保存原始回答，具体原因只能照录旧理由。 |

## 把 v2 原子 rubric 重套到旧回答文本（仅审计）

- 适用于旧报告已保存回答且预期 answered 的 96 条；这不包含 3 条 rejected 空文本，也不包含 12 条负向回答文本。
- 原子要点 310/313 被文本覆盖，310/313 同时在同一结论的引用中匹配；93/96 条全部原子通过（旧规则全通过 89/96）。

### 旧多组规则失败、拆成原子后全部通过的样本

- `eng-gateway-retry-dialogue-t1`：旧失败规则 `limit`；在保存的回答文本里所有原子词组都逐项命中且各自的引用匹配。可复核 JSON 中逐原子结果。旧计分把同一条复合规则强行作为一个 AND 单元；这是计分粒度差异，不是模型新回答了。
- `eng-gateway-retry-dialogue-t2`：旧失败规则 `amplify`；在保存的回答文本里所有原子词组都逐项命中且各自的引用匹配。可复核 JSON 中逐原子结果。旧计分把同一条复合规则强行作为一个 AND 单元；这是计分粒度差异，不是模型新回答了。
- `policy-care-leave-dialogue-t2`：旧失败规则 `protect`；在保存的回答文本里所有原子词组都逐项命中且各自的引用匹配。可复核 JSON 中逐原子结果。旧计分把同一条复合规则强行作为一个 AND 单元；这是计分粒度差异，不是模型新回答了。
- `field-coral-light-dialogue-t1`：旧失败规则 `label, values`；在保存的回答文本里所有原子词组都逐项命中且各自的引用匹配。可复核 JSON 中逐原子结果。旧计分把同一条复合规则强行作为一个 AND 单元；这是计分粒度差异，不是模型新回答了。

### 即便拆成原子仍未在旧回答中匹配的要点

- `eng-ci-cache-explain`：
  - `missing_key`：文本未命中（旧键没有纳入影响构建结果的配置，环境变量等未进入键）。
- `ver-charging-tariff-v1-synthesis`：
  - `protect`：文本未命中（物业不得加价、不得指定品牌/摊派，防止转供电环节加码）。
- `long-yungang-hearing-synthesis`：
  - `outcome`：文本未命中（没有未筛查对照和认知、抑郁、跌倒等结局随访，不能证明干预效果或降低痴呆风险）。

### 旧 rejected 的隐藏草稿边界

- `field-glacier-dust-summary`：旧观察 answered 预期 answered，旧理由“生成结果格式异常。”；保存的 claims 数为 0。原始草稿未保存在报告中，不能从结果表断言其中是否有证据；不把它当成拒答，也不猜测新协议会通过。
- `long-yungang-hearing-summary`：旧观察 answered 预期 answered，旧理由“第 2/3 个分块的笔记未通过核验：节选笔记缺少有效的原文引用。”；保存的 claims 数为 0。原始草稿未保存在报告中，不能从结果表断言其中是否有证据；不把它当成拒答，也不猜测新协议会通过。
- `long-qinglan-ancient-trees-summary`：旧观察 answered 预期 answered，旧理由“第 3/4 个分块的笔记未通过核验：节选笔记缺少有效的原文引用。”；保存的 claims 数为 0。原始草稿未保存在报告中，不能从结果表断言其中是否有证据；不把它当成拒答，也不猜测新协议会通过。

## 口径

- 旧 17 条 implicitEmptyClaims 被旧口径算作 17 条 abstainCorrect；重归因将其单列。新协议要求显式 `decision=abstain`、无 claims 且校验为非空理由，旧记录没有该字段。
- 本报告不替换旧冻结报告；正式新协议结论以另一次真实 re-run 的 schema 2 报告为准。
