# Data Model: AlertCopilot 002 P1 增强 + 重复告警聚合压缩

002 阶段数据模型。**只写本阶段新增或写入的数据结构**；001 已有实体
（Alert / TriageResult / AlertStatus 五态）本阶段**不做任何变更**（见 §5 声明）。

## 1. 新增实体（均为展示层 / 会话层派生，不写入数据文件）

### 1.1 AlertGroup（聚合组）— 展示层派生实体

| 字段 | 类型 | 说明 |
|---|---|---|
| master_id | string | 主告警 alert_id（非 duplicate 场景） |
| master | dict | 主告警完整对象（引用，不复制） |
| duplicates | list[dict] | 指向该主告警的重复告警对象列表（引用） |

**不变量**：
- G-1：`master.scenario != "duplicate"`（主告警不能是重复告警）。
- G-2：组内每个 duplicate 的 `context.duplicate_of == master_id`。
- G-3：同一 alert_id 只出现在一个组（作为 master 或 duplicate），不重复。
- G-4：无 `duplicate_of` 或引用无效（指向不存在的 alert_id / 指向 duplicate 自身）的
  告警按普通告警展示（防御式，FR-112）。

**派生函数**：`build_alert_groups(alerts) -> (entries, groups, invalid_duplicate_refs)`（纯函数，可单测）；
`entries` 为展示条目列表（普通告警 + 聚合组条目），`groups` 为 `master_id -> AlertGroup` 映射，
`invalid_duplicate_refs` 为无效引用 alert_id 列表（见 contracts/grouping-filter-stats.md §1）。

### 1.2 TriageHistoryEntry（历史条目）— 会话实体（session_state）

| 字段 | 类型 | 说明 | 校验 |
|---|---|---|---|
| alert_id | string | 研判的告警 | 非空 |
| alert_name | string | 告警名称快照 | 非空 |
| event_time | string | 告警事件时间快照 | 非空 |
| disposition | string | 行为定性快照 | ∈ 合法枚举 |
| risk_level | string | 风险等级快照 | ∈ 合法枚举 |
| attack_type | string | 攻击类型快照 | 非空 |
| summary | string | 结论摘要快照 | 非空 |
| confirmed | bool | 该告警是否已确认（随 confirm 同步更新） | 布尔 |
| triage_time | string | 研判完成时间 `YYYY-MM-DD HH:MM:SS` | ISO 格式 |

**不变量**：
- H-1：追加式（append-only），已有条目不覆盖、不删除、不重排。
- H-2：`confirmed` 字段在 `confirm_triage` 成功后同步更新为 True（保持最新）。
- H-3：历史只读——任何界面操作不得直接修改条目内容（confirmed 同步由状态机驱动）。

### 1.3 AlertFilter / StatSummary — 派生标量

| 实体 | 取值 | 说明 |
|---|---|---|
| AlertFilter | `all` / `HIGH` / `MEDIUM` / `LOW` | 当前过滤条件，存 session_state 键 `severity_filter` |
| StatSummary | dict | 实时计算：`total`（过滤后条目数，聚合计 1）、`high`（过滤后 HIGH 数）、`pending`（过滤后 states=pending 数） |

**不变量**：
- S-1：`StatSummary` 每次渲染由 `compute_summary(alerts, states, entries)` 实时派生，无缓存
  （`entries` 为**过滤后**展示条目，与 contracts/grouping-filter-stats.md §3 一致）。
- S-2：`total` = 过滤后列表条目数 = 普通告警通过数 + 聚合条目通过数（FR-103）。
- S-3：`high` = 过滤后条目中 original_severity=HIGH 的数量（含聚合条目按其主告警判定）。
- S-4：`pending` = 过滤后条目中 states=「pending」的数量。

## 2. 聚合-过滤-统计的处理顺序（顺序本身是契约）

```text
alerts(30) ──build_alert_groups──▶ 24 展示条目（20 普通 + 4 聚合）
    ──apply_filter(severity_filter)──▶ 过滤后条目
    ──compute_summary──▶ {total, high, pending}
```

- 顺序固定为：**先聚合 → 再过滤 → 后统计**。
- 过滤对聚合条目按 `master.original_severity` 判定；组内 duplicate 不单独参与过滤（FR-111）。
- 统计基于过滤后条目，与列表视觉一致。

## 3. 状态机变更

**无变更**。001 五态状态机（pending/analyzing/review/confirmed/failed）与合法迁移表
保持原样；002 新增行为全部挂在既有迁移上：
- `triage_success` 后追加历史条目（不新增状态）。
- `confirm` 后同步更新对应历史条目的 `confirmed=True`（不新增迁移）。
- 聚合/过滤/统计/导出均为只读派生，不触发任何迁移。

## 4. 会话键约定（session_state，002 新增）

| 键 | 类型 | 说明 |
|---|---|---|
| `severity_filter` | str | 过滤条件，默认 `all` |
| `expanded_groups` | set[str] | 展开的聚合组主告警 alert_id 集合 |
| `triage_history` | list[dict] | 研判历史快照（追加式） |

001 既有键（`alerts`、`states`、`triage_results`、`current_alert_id`、`ai_error`、
`provider_mode`）语义不变，002 只读复用。

## 5. 明确不做哪些变更

- 不修改 `alerts.json` 数据结构与 30 条样本分布（alerts-data.md 契约保持）。
- 不修改 TriageResult Schema（无聚合级输出、无新字段）。
- 不修改 AlertStatus 状态机与迁移表。
- 不新增数据库 / 文件持久化（导出通过浏览器下载，历史仅会话内）。
- 不引入启发式相似度聚合（依赖预埋 `duplicate_of`）。
