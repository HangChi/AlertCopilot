# Contract: 导出与研判历史（会话层）

本契约定义 002 的导出（JSON / Markdown）与研判历史的函数契约。
**关注点**：导出消费方（浏览器下载）与历史消费方（只读面板）获得什么内容。

## 1. 导出：build_export_json(result) / build_export_markdown(result)

输入：校验通过的 TriageResult dict。输出：文件内容字符串。

| 函数 | 输出格式 | 约束 |
|---|---|---|
| build_export_json | JSON 文本（`ensure_ascii=False, indent=2`） | 内容 = TriageResult 全部 8 字段，值与界面展示一致（FR-104） |
| build_export_markdown | Markdown 文本 | 分区呈现与界面相同的字段：alert_id、disposition、risk_level、attack_type、summary、evidence（列表）、uncertainties（列表）、recommendations（列表） |

**文件名**：`{alert_id}-triage.json` / `{alert_id}-triage.md`（如 `ALT-001-triage.json`）。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| JSON 完整性 | 合法 TriageResult（ALT-001） | `json.loads(内容)` 成功，8 字段齐全，disposition/risk_level 与界面一致 |
| JSON 中文 | summary 含中文 | 内容含未转义中文（ensure_ascii=False） |
| MD 完整性 | 合法 TriageResult | 文本含全部 8 个字段名与对应值；列表字段逐项列出 |
| 无结果 | result=None | 不调用导出函数；界面无可用导出入口（FR-105） |
| 已确认 | confirmed 后 result 仍在 | 仍可导出（结果不因确认删除） |

**判定顺序**：导出入口仅在 `states[id]==review 或 confirmed` 且 `triage_results[id]` 存在时
渲染可用按钮；否则不渲染或禁用（FR-105）。

## 2. 历史：record_history_entry(state, alert, result, triage_time) / set_history_confirmed(state, alert_id)

`triage_history`（list[dict]）在 session_state 中追加式维护。

| 函数 | 触发时机 | 行为 |
|---|---|---|
| record_history_entry | `triage_success` 迁移成功瞬间 | append 快照：alert_id、alert_name、event_time、disposition、risk_level、attack_type、summary、confirmed=False、triage_time（当前时间 `YYYY-MM-DD HH:MM:SS`） |
| set_history_confirmed | `confirm` 迁移成功瞬间 | 找到 alert_id 匹配的最新条目，置 confirmed=True（H-2） |

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| 追加顺序 | 依次研判 A、B | history = [A, B]（研判时间序） |
| 重复研判 | A 研判→重试→再研判 | history 追加第二条 A 记录（不覆盖旧记录，H-1） |
| 确认同步 | A 研判后确认 | A 对应条目的 confirmed 从 False → True（最新条目） |
| 只读 | 界面点击历史条目 | 仅切换 current_alert_id，states 字典零变化（单测断言） |

**判定顺序**：历史面板渲染时按列表顺序展示（最新在后或在前由 UI 决定，本条契约不约束
方向，但 MUST 是稳定顺序）；点击条目 `current_alert_id = entry.alert_id` 后复用现有
详情/结果渲染，**MUST NOT 调用 transition()**（FR-107）。

## 3. 消费方（app.py）渲染约束

- 历史面板仅显示 `review / confirmed` 状态对应的记录（failed/analyzing/pending 不进入，
  由 record 时机天然保证）。
- 历史条目点击后，若该告警当前处于 confirmed，结果区照常展示（确认不删除结果）。
- 空历史显示空状态提示（US4-S3），不报错。
- 统计面板的 pending 计数基于 `states` 实时计算，**不因历史面板的存在而变化**（历史只读）。
