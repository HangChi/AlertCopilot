# Data Model: AlertCopilot 005 人工反馈闭环

005 阶段数据模型。**只写本阶段新增或写入的数据结构**；001/002/003/004 已有实体
（Alert / TriageResult / AlertStatus 五态 / AlertGroup / TriageHistoryEntry /
AttackTechnique / AttackMapping / SmartGroup / EnrichmentContext）本阶段**只读复用，
不做结构性变更**（见 §5 声明）。

## 1. 新增实体（反馈评估层，会话内沉淀，不写入数据文件）

### 1.1 FeedbackRecord（反馈记录）— 会话实体

由 `services/feedback.py` 的 `record_feedback` 追加式维护（R-501，F-1）。

| 字段 | 类型 | 说明 |
|---|---|---|
| alert_id | string | 被反馈告警 ID（如 ALT-001） |
| alert_name | string | 被反馈告警名称快照（面板展示用） |
| scenario | string | **被反馈告警场景快照**（`generate_suggestions` 的「同场景误判」聚合依赖，实现期补充字段） |
| feedback_type | string | 固定枚举：`useful`（有用）/ `useless`（无用）/ `misjudged`（误判） |
| reason | string | 可选理由（≤200 字，超长截断；空则空字符串） |
| feedback_time | string | 反馈时间 `YYYY-MM-DD HH:MM:SS` |
| disposition | string | AI 建议快照（TriageResult.disposition） |
| risk_level | string | AI 建议快照（TriageResult.risk_level） |
| summary | string | AI 建议快照（TriageResult.summary） |
| triage_time | string | 被反馈研判的研判时间（幂等判定键，R-506） |

> 实现注记（2026-12-01）：原表未列 `scenario` / `alert_name`；`scenario` 为 tasks.md T505 明确要求的
> 补充字段（建议生成按场景聚合），`alert_name` 供反馈记录面板展示。两者均为记录时快照。

**不变量**：
- F-1：`feedback_records` 追加式（record_feedback 返回新列表，原列表不变；不覆盖/不删除/不重排）。
- F-2：同一研判（`alert_id` + `triage_time`）至多一条反馈（重复提交幂等，R-506）。
- F-3：反馈提交 MUST NOT 触发任何状态迁移 / 结果修改 / 历史修改（评估层只读沉淀，可单测断言 states 不变）。

### 1.2 FeedbackSummary（反馈统计）— 派生实体

由 `services/feedback.py` 的 `summarize_feedback(records, triaged_count)` 纯函数实时派生（R-502，F-4）。

| 字段 | 类型 | 说明 |
|---|---|---|
| useful | int | 有用反馈计数 |
| useless | int | 无用反馈计数 |
| misjudged | int | 误判反馈计数 |
| total | int | 反馈总数（三值之和） |
| feedback_rate | float | 反馈率 = total / triaged_count（已完成研判数，0 除返回 0.0） |

**不变量**：
- F-4：`summarize_feedback` 是纯函数：相同输入必得相同输出（可单测）；`triaged_count <= 0` 时 rate 返回 0.0。

### 1.3 PromptSuggestion（优化建议）— 派生实体

由 `services/feedback.py` 的 `generate_suggestions(summary, records)` 规则化生成（R-502，F-5）。

| 字段 | 类型 | 说明 |
|---|---|---|
| suggestion_id | string | 建议 ID（`S-{n}`，稳定顺序） |
| trigger | string | 触发条件（如「存在 ≥2 条误判反馈，场景=ssh_bruteforce」） |
| suggestion | string | 建议内容（判别规则 / 格式优化方向，模板化文本） |
| based_on | list[string] | 依据的反馈记录（alert_id + feedback_time） |

**不变量**：
- F-5：`generate_suggestions` 是纯函数：无反馈 → 空列表；同输入必得同输出（可单测）。
- F-6：建议按反馈类型聚合 + `scenario` 维度生成；同一类型多条建议不互相覆盖。

### 1.4 OptimizedPrompt（会话级 Prompt 副本）— 会话实体

| 键 | 类型 | 说明 |
|---|---|---|
| `optimized_prompt` | string | 会话级优化后 System Prompt 副本；存在时 `build_messages` 优先使用 |

**不变量**：
- F-7：`optimized_prompt` 由 `apply_prompt_optimization(base_prompt, suggestions)` 生成（R-503）。
- F-8：磁盘 `triage_prompt.txt` MUST NOT 被修改（git 跟踪真源；宪法 III 模拟标注）。
- F-9：重启（新会话）后 `optimized_prompt` 丢失，恢复默认（会话级，不跨会话持久化）。

## 2. 现有数据结构变更

**无变更**。TriageResult 8 必填字段 + 003 `attack_techniques` + 004 `enrichment` 均保持原样；
反馈记录独立于 TriageResult，不写入导出文件与历史快照（R-507 / FR-508）。

## 3. 状态机变更

**无变更**。001 五态状态机与合法迁移表保持原样；反馈是评估层操作：
- 反馈入口可见性仅判断 `states[id] ∈ {review, confirmed}`（复用 002 导出出口原则，R-505），不触发迁移。
- 提交反馈不改变告警状态、研判结果、历史与统计口径（F-3，可单测断言 states 不变）。

## 4. 会话键约定（005 新增）

| 键 | 类型 | 说明 |
|---|---|---|
| `feedback_records` | list[dict] | 反馈记录（追加式，F-1~F-3） |
| `optimized_prompt` | string | 会话级优化 Prompt 副本（存在时生效，F-7~F-9） |

001/002/003/004 既有键（`alerts`、`states`、`triage_results`、`current_alert_id`、`ai_errors`、
`provider_mode`、`severity_filter`、`expanded_groups`、`triage_history`、`expanded_smart_groups`）
语义不变，005 只读复用。

## 5. 明确不做哪些变更

- 不修改 `alerts.json` 数据结构与 30 条样本分布（alerts-data 契约保持）。
- 不修改 002 预埋聚合逻辑 / 004 智能聚合逻辑（G-1~G-4 / SG-1~SG-5 保持）。
- 不修改 TriageResult 的 8 个必填字段与 003/004 的可选字段（attack_techniques / enrichment）。
- 不修改 AlertStatus 状态机与迁移表。
- 不新增数据库 / 文件持久化 / 反馈审计 / 多用户权限。
- 不修改磁盘 `triage_prompt.txt`（Prompt 优化仅会话级副本，R-503）。
- 不引入模型微调 / RAG / 在线 Prompt 调优（演示级规则生成，R-502）。
