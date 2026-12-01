# Data Model: AlertCopilot 004 启发式相似度聚合 + 上下文丰富

004 阶段数据模型。**只写本阶段新增或写入的数据结构**；001/002/003 已有实体
（Alert / TriageResult / AlertStatus 五态 / AlertGroup / TriageHistoryEntry /
AttackTechnique / AttackMapping）本阶段**只读复用，不做结构性变更**（见 §5 声明）。

## 1. 新增实体（均为派生实体，不写入数据文件）

### 1.1 SmartGroup（智能聚合组）— 展示层派生实体

由 `services/smart_grouping.py` 的 `build_smart_groups` 派生（R-401 规则启发式）。

| 字段 | 类型 | 说明 |
|---|---|---|
| master | dict | 主告警对象（按时间最早选定；并列时取 severity 最高，引用不复制） |
| similar_alerts | list[dict] | 相似告警对象列表（引用） |
| similarity_reason | string | 聚合依据文本（如「同源 IP 203.0.113.4，60 分钟内，端口扫描」） |
| group_kind | string | 固定 `"heuristic"`（与预埋组 `"duplicate"` 区分，FR-404） |

**不变量**：
- SG-1：`master.scenario` 为攻击类（ssh_bruteforce / anomalous_login / port_scan），
  排除 normal_login 与 duplicate（FR-401/SC-401）。
- SG-2：组内每条 `similar_alert.scenario == master.scenario`（不同场景不聚合）。
- SG-3：同一 alert_id 至多出现在一个智能组（且不进入预埋组，FR-402 互斥）。
- SG-4：组内告警与 master 的时间差 ≤ window_min（默认 60 分钟）。
- SG-5：`group_kind == "heuristic"` 恒成立（展示层与预埋组区分依据）。

### 1.2 EnrichmentContext（丰富上下文）— 派生实体（喂给 AI 的增强输入）

由 `services/enrichment.py` 的 `derive_enrichment(alert, all_alerts)` 纯函数派生
（R-403/R-404），随 user message 喂给 AI（FR-407）。

| 字段 | 类型 | 说明 | 取值 |
|---|---|---|---|
| asset_importance | string | 目标资产重要性 | `critical` / `important` / `normal`（未覆盖默认 `normal` + 标注） |
| asset_importance_note | string | 资产重要性标注（实现期补充） | 配置命中时 `""`；未覆盖时 `"未配置重要性"` |
| historical_activity | dict | 历史行为统计 | `{"count": int, "scope_minutes": int, "note": str}` |
| threat_intel | string | 来源 IP 威胁特征 | 已知特征文本或 `"unknown"`（不伪造，FR-406） |

**不变量**：
- E-1：`derive_enrichment` 是纯函数：相同输入（alert + all_alerts）必得相同输出（可单测）。
- E-2：三字段恒存在（无数据时用占位值：`normal` / `{"count": 0, ...}` / `"unknown"`），
  消费方宽松处理（R-405，缺失不阻断研判）。
- E-3：`asset_importance_map` / `threat_intel_map` 为模块级静态常量（R-408），运行期只读。
- E-4：`historical_activity.count` 统计同来源（或同 user_name）在时间窗内的告警数，
  口径与智能聚合独立（互不耦合）。

### 1.3 数据源表（静态常量）

| 数据源 | 覆盖 | 说明 |
|---|---|---|
| asset_importance_map | 5 个资产（10.0.0.1~5）全覆盖 | `dict[target_ip -> critical\|important\|normal]` |
| threat_intel_map | 部分来源 IP | `dict[source_ip -> str]` 已知威胁特征；未覆盖→`unknown` |

## 2. 现有数据结构变更（新增可选字段）

### 2.1 TriageResult 新增可选字段 `enrichment`

`TriageResult`（001 契约 8 必填字段 + 003 可选 `attack_techniques`）新增**可选字段**
`enrichment`：

```jsonc
{
  "alert_id": "ALT-001",
  "disposition": "suspicious",
  ...
  "attack_techniques": [...],        // 003 可选字段（004 不破坏）
  "enrichment": {                    // 004 新增：可选字段，研判时上下文快照
    "asset_importance": "critical",
    "historical_activity": {"count": 3, "scope_minutes": 120, "note": "来源近期 3 次告警"},
    "threat_intel": "known_bruteforce_src"
  }
}
```

**校验规则（宽松可选，R-405）**：

| 情形 | 处理 | 是否导致研判失败 |
|---|---|---|
| 字段缺失 | 界面按「无上下文」兼容 | 否 |
| 三字段任一缺失/非法 | 该字段按占位值（normal/unknown/0）处理 | 否 |
| 核心字段非法（disposition 等） | 抛 AIValidationError（FR-006 既有逻辑） | **是** |

### 2.2 告警 User 消息新增 `enrichment` 区块

`build_user_message(alert, all_alerts)` 在告警 JSON 后追加 `enrichment`（FR-407）：

```jsonc
{
  "alert_id": "ALT-001",
  "...": "...",                      // 001 契约字段（不变）
  "context": {...},                   // 001 context（不变）
  "enrichment": {                    // 新增：derive_enrichment 派生
    "asset_importance": "critical",
    "historical_activity": {"count": 3, "scope_minutes": 120},
    "threat_intel": "known_bruteforce_src"
  }
}
```

## 3. 状态机变更

**无变更**。001 五态状态机与合法迁移表保持原样；004 行为全部挂在既有流程上：
- 智能组是展示层派生（聚合/展开/查看），不触发任何迁移（FR-405：组内告警可单独研判）。
- enrichment 是 AI 输入增强，研判流程不变（triage_success 后照常进 review）。
- 导出/历史为只读派生，不触发迁移。

## 4. 会话键约定（004 新增）

| 键 | 类型 | 说明 |
|---|---|---|
| `expanded_smart_groups` | set[str] | 展开的智能组主告警 alert_id 集合（与 `expanded_groups` 并存，002 键不变） |

001/002/003 既有键（`alerts`、`states`、`triage_results`、`current_alert_id`、`ai_errors`、
`provider_mode`、`severity_filter`、`expanded_groups`、`triage_history`）语义不变，004 只读复用。

## 5. 明确不做哪些变更

- 不修改 `alerts.json` 数据结构与 30 条样本分布（alerts-data 契约保持）。
- 不修改 002 预埋聚合逻辑与 AlertGroup 不变量（G-1~G-4 保持）。
- 不修改 TriageResult 的 8 个必填字段与 003 的 `attack_techniques` 可选字段。
- 不修改 AlertStatus 状态机与迁移表。
- 不新增数据库 / 文件持久化 / 真实 CMDB / 威胁情报订阅。
- 不引入机器学习相似度模型（R-401 论证）。
