# Data Model: AlertCopilot 003 MITRE ATT&CK 技术映射

003 阶段数据模型。**只写本阶段新增或写入的数据结构**；001/002 已有实体
（Alert / TriageResult / AlertStatus 五态 / AlertGroup / TriageHistoryEntry）本阶段
**只读复用，不做结构性变更**（见 §5 声明）。

## 1. 新增实体

### 1.1 AttackTechnique（ATT&CK 技术）— 目录实体（静态数据）

存于 `services/attack_map.py` 内置精简目录（R-302），覆盖固定样本 5 类场景。

| 字段 | 类型 | 说明 | 校验 |
|---|---|---|---|
| technique_id | string | 技术 ID，如 `T1110.001` | 匹配 `^T\d{4}(\.\d{3})?$`（规范化后） |
| tactic | string | 战术阶段，如 `Credential Access` | 非空字符串 |
| name | string | 技术名称，如 `Brute Force` | 非空字符串 |
| description | string | 中文说明（基于 ATT&CK 官方定义整理） | 非空字符串 |
| url | string | 官方参考链接（`attack.mitre.org`） | 非空字符串 |

**目录规模**：精简版，仅含 5 类场景映射所需技术（T1110 / T1110.001 / T1078 /
T1078.001 / T1078.004 / T1046 等，约 6~8 条），非完整 ATT&CK 全量库（spec 明确不含）。

**不变量**：
- A-1：目录内 `technique_id` 唯一且均已规范化（大写 `T` + 4 位数字 + 可选 `.` + 3 位数字）。
- A-2：目录为静态只读数据（模块级常量 dict/list），运行期不增删改。

### 1.2 AttackMapping（研判映射）— 派生实体

`TriageResult` 可选字段 `attack_techniques` 的数组元素（FR-301）。由模型输出 +
目录匹配规范化后生成（R-305）。

| 字段 | 类型 | 说明 | 校验 |
|---|---|---|---|
| technique_id | string | 技术 ID，如 `T1110.001` | 规范化后 MUST ∈ 目录（未知 ID 过滤，R-305） |
| tactic | string | 战术阶段快照 | 非空字符串 |
| name | string | 技术名称快照 | 非空字符串 |
| confidence | string | 模型自评置信度 | ∈ {high, medium, low}（R-304） |
| description | string | 简短说明（可选） | 字符串或缺失 |

**不变量**：
- M-1：数组元素顺序 = 模型输出顺序（规范化过滤后保序）。
- M-2：`confidence` 是「模型对该技术匹配的把握」，与 `risk_level` 语义分离（宪法 II，R-304）。
- M-3：良性场景（normal_login）输出空数组，不硬映射攻击技术（spec Edge Case 决策）。

### 1.3 AttackMapIndex（目录索引）— 查询结构（纯函数）

| 函数 | 签名 | 行为 |
|---|---|---|
| by_id | `by_id(technique_id: str) -> AttackTechnique \| None` | 规范化后查目录；不存在返回 None（R-308） |
| suggest_for | `suggest_for(scenario: str) -> list[AttackTechnique]` | 按场景返回推荐技术列表；无匹配返回空列表 |

**不变量**：
- I-1：查询为纯函数，无 IO、无副作用，查询失败返回 None / 空列表而非抛异常（R-308）。
- I-2：`by_id` 入参先经规范化再匹配（容忍 `t1110` / `T1110.1` / `T 1110` 等格式漂移，R-305）。

## 2. TriageResult 数据结构变更（新增可选字段）

`TriageResult`（001 契约，8 必填字段）新增**可选字段** `attack_techniques`：

```jsonc
{
  "alert_id": "ALT-001",
  "disposition": "suspicious",
  "risk_level": "HIGH",
  "attack_type": "SSH 暴力破解",
  "summary": "...",
  "evidence": ["..."],
  "uncertainties": ["..."],
  "recommendations": ["..."],
  "attack_techniques": [              // 新增：可选字段，缺失/空数组均合法（FR-302）
    {
      "technique_id": "T1110.001",
      "tactic": "Credential Access",
      "name": "Brute Force",
      "confidence": "high",
      "description": "针对 SSH 服务的口令猜测尝试"
    }
  ]
}
```

**校验规则（分层：核心严格、映射宽松，R-301）**：

| 情形 | 处理 | 是否导致研判失败 |
|---|---|---|
| 字段缺失 | 按「未映射」处理 | 否 |
| 空数组 | 按「未映射」处理 | 否 |
| 非数组（结构非法） | 整字段按「未映射」处理 | 否 |
| 元素缺字段 / confidence 非法 | 整字段按「未映射」处理 | 否 |
| 含未知技术 ID | 过滤该条，其余保留（部分映射） | 否 |
| 核心字段非法（disposition 等） | 抛 AIValidationError（FR-006 既有逻辑） | **是** |

> 分层依据：核心字段错误 = 结果不可信，必须失败；映射字段缺失 = 结果仍可信
> （只是少了增强），降级展示而非失败（R-301）。

**派生位置**：`attack_techniques` 在 `run_triage` 返回的 result dict 中随结果一起
写入 `triage_results`，**无新增会话键**（spec Assumptions）；界面渲染、导出、历史
均从结果 dict 读取（FR-306~308）。

> 实现注记（2026-12-01）：Mock 路径中 `raw_log` 缺失（→ `insufficient_evidence`）与
> `normal_login` / `duplicate` 场景均输出空数组 `[]`（不硬映射）；`inject_invalid` 路径
> 不携带该字段。Real 路径仅在模型输出含该字段时写入（存在但全非法 → `[]`），
> 模型完全未输出 → 结果无该字段（渲染层按未映射处理）。

## 3. 状态机变更

**无变更**。001 五态状态机（pending/analyzing/review/confirmed/failed）与合法迁移表
保持原样；003 全部行为挂在既有流程上：
- Mock/Real 输出含 `attack_techniques` 的结果 → 校验通过后进 review（不新增状态）。
- 未映射结果照常进 review（宽松校验不阻断，FR-302）。
- 导出/历史/渲染均为只读派生，不触发任何迁移。

## 4. 会话键约定（无新增）

**无新增会话键**。`attack_techniques` 随 `triage_results[alert_id]` 结果 dict 存储与读取；
001/002 既有会话键（`alerts`、`states`、`triage_results`、`current_alert_id`、`ai_errors`、
`provider_mode`、`severity_filter`、`expanded_groups`、`triage_history`）语义不变，003 只读复用。

## 5. 明确不做哪些变更

- 不修改 `alerts.json` 数据结构与 30 条样本分布（alerts-data 契约保持）。
- 不修改 TriageResult 的 8 个必填字段语义（`attack_type` 文本字段不变，映射是补充而非替代）。
- 不修改 AlertStatus 状态机与迁移表。
- 不新增数据库 / 文件持久化 / 会话键。
- 不引入完整 ATT&CK 数据库、在线拉取或第三方依赖（R-302 零依赖基调）。
- 不修改 001/002 核心校验逻辑（`validate_triage_result` 的必填字段与枚举校验保持原样，
  映射字段校验为**新增的独立宽松逻辑**，互不干扰）。
