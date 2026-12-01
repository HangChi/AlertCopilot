# Data Model: SOC 告警 AI 智能研判（AlertCopilot MVP）

Phase 1 输出：实体字段、校验不变量、状态迁移、源→产物映射、偏差清单。

## 1. 实体

### 1.1 Alert（安全告警）— 源实体（数据文件 `data/alerts.json`）

| 字段 | 类型 | 必填 | 说明 / 示例 | 约束 |
|---|---|---|---|---|
| alert_id | string | ✅ | `ALT-001` | 唯一；格式 `ALT-` + 3 位数字 |
| alert_name | string | ✅ | `SSH 暴力破解` | 非空 |
| event_time | string | ✅ | `2026-12-01 10:30:00` | ISO 格式 `YYYY-MM-DD HH:MM:SS` |
| source_ip | string | ✅ | `203.0.113.25` | 合法 IP 或保留地址 |
| target_ip | string | ✅ | `10.0.0.10` | 合法 IP 或模拟内网地址 |
| asset_name | string | 否 | `业务服务器-01` | 非空时展示 |
| rule_name | string | ✅ | `SSH Brute Force Detection` | 非空 |
| original_severity | string | ✅ | `HIGH` / `MEDIUM` / `LOW` | 枚举 |
| raw_log | string | ✅ | `ssh: authentication failed for root from 203.0.113.25` | 非空；过长展示截断 |
| context | object | 否 | `{"failed_count": 12, "time_window_min": 5, "user_name": "root"}` | 键值均为字符串/数字 |
| scenario | string | ✅ | `ssh_bruteforce` / `anomalous_login` / `port_scan` / `normal_login` / `duplicate` | 枚举，驱动 Mock 与演示分类 |

### 1.2 TriageResult（研判结果）— 产物实体（AI 输出，经校验后入 session_state）

| 字段 | 类型 | 必填 | 说明 | 校验规则 |
|---|---|---|---|---|
| alert_id | string | ✅ | 结果绑定到哪条告警 | 必须等于触发时 alert_id |
| disposition | string | ✅ | 行为定性 | ∈ {`suspicious`, `benign_likely`, `insufficient_evidence`} |
| risk_level | string | ✅ | 风险等级（处置优先级） | ∈ {`HIGH`, `MEDIUM`, `LOW`, `UNKNOWN`} |
| attack_type | string | ✅ | 攻击类型或未知 | 非空字符串 |
| summary | string | ✅ | 简要研判结论 | 非空字符串 |
| evidence | list[str] | ✅ | 可直接支持的证据 | 元素非空字符串 |
| uncertainties | list[str] | ✅ | 信息缺口 | 可为空数组但键必须存在 |
| recommendations | list[str] | ✅ | 建议核查动作 | 可为空数组但键必须存在 |

### 1.3 AlertStatus（告警处理状态）— 会话实体（session_state）

| 值 | 含义 | 触发方式 |
|---|---|---|
| `pending` | 待研判 | 初始状态 |
| `analyzing` | 分析中（等待模型返回） | 用户发起研判后 |
| `review` | 待人工确认 | 模型成功返回并通过校验 |
| `confirmed` | 已确认 | 用户点击确认 |
| `failed` | 分析失败 | 模型调用/解析/校验失败 |

## 2. 校验不变量

- **I-1 告警唯一性**：`alert_id` 在样本集中唯一（生成脚本保证，加载时断言，重复则报错）。
- **I-2 字段完整性**：Alert 必填字段缺失或类型不符 → 数据加载失败并给出明确错误（FR-012）。
- **I-3 结果绑定**：TriageResult.alert_id MUST 等于触发研判时的 alert_id（Edge Case：研判期间切换告警不串数据）。
- **I-4 枚举合法**：disposition / risk_level / original_severity / scenario 必须 ∈ 各自枚举，否则视为数据或结果非法。
- **I-5 状态机合法流转**：仅允许 1.4 定义的迁移。

## 3. 状态迁移（AlertStatus）

```text
pending ──发起研判──▶ analyzing ──成功+校验通过──▶ review ──确认──▶ confirmed
                        │                              │
                        └──失败/超时/校验失败──▶ failed ┴──重试(重新发起)──▶ analyzing
```

合法迁移表：

| 当前 | 动作 | 下一状态 | 说明 |
|---|---|---|---|
| pending | start_triage | analyzing | 初始发起 |
| analyzing | triage_success | review | 成功并通过校验 |
| analyzing | triage_failed | failed | 调用/解析/校验失败 |
| review | confirm | confirmed | 人工确认 |
| confirmed | confirm | confirmed | 幂等，无副作用（FR-007） |
| failed | start_triage | analyzing | 重试入口（FR-008） |
| review | start_triage | analyzing | 允许重新研判（US2-S4） |
| confirmed | start_triage | analyzing | 已确认后重研（R1）：新结果经 triage_success 回 review，**确认状态不继承**——须重新人工确认；历史旧快照保留 `confirmed=True` |

非法迁移（MUST NOT 发生）：pending → confirmed；review → failed；confirmed → pending 等。

> 注（2026-12-02 / R1）：`confirmed → start_triage` 此前不在迁移表中，但界面在已确认状态下仍渲染
> 「重新研判」按钮，点击会抛 `ValueError` 并整页崩溃。修复选择「允许重研」而非隐藏按钮，
> 与 `review → start_triage` 保持同一语义：研判结果可被更新的证据推翻，但必须重新走人工确认。

## 4. 源 → 产物映射

| 源（Alert 字段） | 去向 |
|---|---|
| alert_id, alert_name, event_time, source_ip, target_ip, asset_name, rule_name, original_severity, raw_log, context | 详情区直接展示（FR-002） |
| alert_id + raw_log + context + scenario | AI 适配层输入（Prompt 组装，FR-003/FR-004） |
| TriageResult 全字段 | 研判结果分区展示（FR-005） |
| AlertStatus + TriageResult | session_state 持久，界面状态徽标（FR-009） |

## 5. 偏差清单（D-n）

- **D-1**：PRD 输入字段表中 `event_time` / `source_ip` / `target_ip` / `original_severity` 标注「建议/否」，本模型将其提升为必填。理由：详情区与 Prompt 需要稳定字段，样本为脚本生成，必填可控；偏差已在 spec Assumptions 隐含（样本自造）。
- **D-2**：PRD 输出结构 `attack_type` 允许「未知」，本模型要求非空字符串（未知时用 `"未知"`）。理由：展示区需要稳定文本，且「未知」本身就是合法语义。
- **D-3**：PRD 未定义 `scenario` 字段，本模型新增用于驱动 Mock 结果模板与演示分类。理由：FR-011 要求四类场景覆盖，显式枚举便于测试与复现。
- **D-4**：PRD 建议目录无 `tests/` 与 `scripts/`，本模型新增。理由：质量门禁要求可测；数据生成需可复现说明（宪法 III/IV）。

## 6. 会话键约定（session_state）

| 键 | 类型 | 说明 |
|---|---|---|
| `alerts_state` | dict[alert_id → AlertStatus] | 全部告警的当前状态 |
| `triage_results` | dict[alert_id → TriageResult] | 已成功研判的结果缓存 |
| `current_alert_id` | str | 当前选中告警 |
| `ai_errors` | dict[alert_id → {kind, message}] | 分告警存放的研判错误（展示用）。原 `ai_error` 为全局单槽，会把 A 告警的失败原因显示在 B 告警上（Y1，2026-12-02 改） |
| `config_warning` | str \| None | 真实模式配置不可用时的降级原因（R3，界面显式提示） |
| `provider_mode` | str | `real` / `mock`，展示标注用 |
