# Contract: 反馈记录 / 统计 / 优化建议（评估层纯函数）

本契约定义 005 反馈评估层的函数契约。
**关注点**：消费方（app.py / 单测）如何获得一致的反馈记录、统计与优化建议。

## 0. 判定顺序（与既有流程协同）

```text
triage_success ──▶ record_history_entry（002，不变）
反馈入口渲染：states[id] ∈ {review, confirmed} 且 triage_results[id] 存在（R-505）
分析师提交反馈 ──▶ record_feedback(records, alert, result, triage_time, feedback_type, reason)
summarize_feedback(records, triaged_count) ──▶ FeedbackSummary（实时派生）
generate_suggestions(summary, records)      ──▶ 优化建议清单（实时派生）
应用建议 ──▶ apply_prompt_optimization(base_prompt, suggestions) ──▶ optimized_prompt（会话键）
```

**顺序契约**：反馈不触发任何状态迁移（F-3）；统计与建议实时从 `feedback_records` 派生，
无独立持久化（R-501/R-502）。

## 1. record_feedback(records, alert, result, triage_time, feedback_type, reason="") -> list[dict]

输入：现有记录 + 告警 + 研判结果 + 被反馈研判的研判时间 + 反馈类型 + 可选理由。输出：新列表。

| 参数 | 说明 |
|---|---|
| records | 现有 `feedback_records`（list[dict]，可为空） |
| alert | 被反馈告警（取 alert_id / alert_name） |
| result | 校验通过的 TriageResult（快照 disposition / risk_level / summary） |
| triage_time | 被反馈研判的研判时间（幂等判定键，R-506） |
| feedback_type | `useful` / `useless` / `misjudged`（非法值抛 ValueError） |
| reason | 可选理由（≤200 字；空则存空字符串） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 追加记录 | records=[] + useful + ALT-001 | 新列表含 1 条：alert_id=ALT-001、feedback_type=useful、reason、feedback_time（当前时间）、disposition/risk_level/summary 快照、triage_time、**scenario/alert_name 快照** |
| 追加顺序 | 依次反馈 A、B | records = [A, B]（反馈时间序，F-1） |
| 幂等 | 同一研判（同 alert_id + 同 triage_time）再提交 | 原样返回（不追加，F-2） |
| 不同研判可各记 | 重试后再次研判（新 triage_time）再反馈 | 追加第二条（R-506，H-1 先例） |
| 理由为空 | reason="" | 记录 reason 为空字符串（合法） |
| 理由超长 | reason 300 字 | 截断到 200 字（MAX_REASON_LEN） |
| 非法类型 | feedback_type="foo" | 抛 ValueError（枚举严格） |
| 原列表不变 | records=[A] 追加 B | 返回 [A, B]，调用方传入的 records 未被修改（纯函数） |

## 2. summarize_feedback(records, triaged_count) -> FeedbackSummary

输入：反馈记录 + 已完成研判数。输出：统计 dict。

| 字段 | 派生逻辑 |
|---|---|
| useful / useless / misjudged | 按 feedback_type 计数（非法类型条目跳过，R-504 宽松） |
| total | 三值之和 |
| feedback_rate | `total / triaged_count`（`triaged_count <= 0` → 0.0） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 三类型混合 | 1 useful + 1 useless + 1 misjudged，triaged_count=5 | total=3、rate=0.6 |
| 空记录 | records=[]，triaged_count=10 | 全 0、rate=0.0 |
| 零除 | records=[useful]，triaged_count=0 | rate=0.0（不崩溃） |
| 脏数据跳过 | 含 feedback_type="foo" 的条目 | 该条不计入任何计数（total 只计合法类型） |
| 确定性 | 相同输入调用两次 | 输出完全一致（纯函数，F-4） |

## 3. generate_suggestions(summary, records) -> list[PromptSuggestion]

输入：反馈统计 + 反馈记录。输出：建议清单（规则化生成，R-502）。

**生成规则**（按反馈类型聚合 + 场景维度）：
1. `misjudged` ≥ 2 条且同一 `scenario`：生成专项判别建议（trigger 含场景与计数，suggestion 含判别规则方向，based_on 指向对应记录）。
2. `useless` ≥ 2 条：生成格式/内容精简建议（trigger 含类型计数，suggestion 含输出精简方向）。
3. `useful` ≥ 3 条：生成保持建议（trigger 含类型计数，suggestion 为「维持当前策略」类正向建议）。
4. 其余（低于阈值 / 混合分散）：不生成对应建议。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 无反馈 | records=[] | 空列表（F-5） |
| 同场景误判 ≥2 | 2 条 misjudged（ssh_bruteforce，ALT-001/ALT-002） | 1 条建议：suggestion_id=S-1、trigger 含「ssh_bruteforce 场景 2 次误判」、suggestion 含判别规则方向、based_on=[ALT-001 记录, ALT-002 记录] |
| 无用 ≥2 | 2 条 useless（不同场景） | 1 条格式精简建议（trigger 含「2 次无用反馈」） |
| 有用 ≥3 | 3 条 useful | 1 条保持建议 |
| 混合未达阈值 | 1 useful + 1 useless + 1 misjudged | 空列表（各类型均低于阈值） |
| 确定性 | 相同输入调用两次 | 输出完全一致（纯函数，F-5） |

> 注：阈值与模板为演示级规则（R-502），SC-504 以「同场景误判 ≥2 生成专项建议」为验收锚点；
> 其余规则同样可单测。
>
> **实现注记（2026-12-01）**：`based_on` 元素格式为 `"{alert_id}@{feedback_time}"`（契约原写
> 「alert_id + feedback_time」）；建议按规则顺序生成、`suggestion_id` 依次递增（S-1、S-2…）；
> 同场景误判按 `scenario` 分别生成（多场景命中时生成多条，不合并）。

## 4. apply_prompt_optimization(base_prompt, suggestions) -> str

输入：磁盘默认 Prompt + 建议清单。输出：会话级优化副本。

**行为**：
- `suggestions` 为空 → 原样返回 `base_prompt`（F-7 恒等）。
- 非空 → 在 `base_prompt` 末尾追加「## 会话级 Prompt 优化（演示）」区块，逐条列出建议
  （trigger + suggestion），保持原 Prompt 正文不变。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 空建议 | base_prompt + [] | 返回 base_prompt 原样（字符串相等） |
| 非空建议 | base_prompt + [S-1] | 返回文本以 base_prompt 开头、末尾含优化区块与 S-1 内容 |
| 磁盘不受影响 | 应用后 | 磁盘 `triage_prompt.txt` 内容不变（单测断言文件未修改，F-8） |

**消费方约束**：`build_messages(alert)` 读取 System Prompt 时，`optimized_prompt` 会话键存在则用之，
否则 `load_system_prompt()`（磁盘真源）——应用后即时生效，重启即恢复（F-9，R-503）。
