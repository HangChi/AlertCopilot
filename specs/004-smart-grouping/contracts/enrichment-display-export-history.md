# Contract: 上下文丰富展示 / 导出 / 历史（消费方）

本契约定义 004 的 enrichment 在界面展示、导出、历史快照中的呈现契约。
**关注点**：消费方（app.py / exports.py / history.py）如何一致地呈现与携带 enrichment。

## 1. 界面展示（FR-408 关联）

### 1.1 研判结果区

结果区「证据」列表中可能出现上下文派生的条目（由模型引用 enrichment 生成）：
- 资产重要性条目（如「目标资产为关键业务系统，需优先核查」）；
- 历史行为条目（如「该来源近期 N 次触发告警」）；
- 威胁情报条目（如「来源 IP 为已知暴力破解来源」或「暂无已知威胁情报」）。

**渲染约束**：
- 结果区 MUST 从 `result.get("enrichment") or {}` 读取（兼容旧结果，FR-409）；
- 无 enrichment 时不渲染「上下文丰富」区块（不显示空卡片）；
- 威胁情报为 unknown 时显示中性说明（不伪造情报，FR-406）。

### 1.2 上下文来源标注

enrichment 属于「AI 输入增强」，界面可提供查看入口（展开式）：展示三个字段的派生来源
（资产重要性表 / 历史统计 / 威胁情报表），供分析师核对 AI 依据（宪法 II 可复核）。

## 2. 导出（FR-409）

### 2.1 build_export_json(result) -> str

- 内容 = TriageResult 全字段（含 `enrichment`，若存在）；无此字段的旧结果导出不报错
  （R-407 兼容）。

### 2.2 build_export_markdown(result) -> str

- 分区呈现：在既有分区基础上，新增「上下文丰富」分区：
  - 有 enrichment：三字段逐项列出（资产重要性 / 历史行为 / 威胁情报）；
  - 无 enrichment：不渲染该分区（或标注「无上下文数据」）。
- 既有分区（alert_id/disposition/risk_level/attack_type/summary/evidence/
  uncertainties/recommendations/attack_techniques）保持原样（003 已新增 ATT&CK 分区）。

**必须有的行为用例表**：

| 用例 | 输入 | 期望输出 |
|---|---|---|
| JSON 含 enrichment | result 含 enrichment 三字段 | `json.loads` 成功，enrichment 字段完整 |
| JSON 无 enrichment（旧结果） | result 无该字段 | 导出成功，无该字段（不报错） |
| MD 含 enrichment | result 含 enrichment | 文本含「上下文丰富」分区与三字段 |
| MD 无 enrichment | result 无该字段 | 无该分区或占位（不报错） |

## 3. 历史快照（FR-409）

### 3.1 record_history_entry 变更

快照字段新增 `enrichment`（可选）：从结果 dict 原样复制（若存在），不存在则不记录
（历史条目的 enrichment 是研判时刻的只读快照，H-1 追加式不变）。

### 3.2 消费约束

- 历史面板条目可展示 enrichment 摘要（如资产重要性）或不展示（由 UI 决定），
  但**历史数据本身 MUST 携带** `enrichment`（FR-409）。
- 旧会话历史（无 `enrichment` 字段）渲染不报错，按无上下文处理（R-407 兼容）。

## 4. 消费方（app.py）渲染约束汇总

| 场景 | 行为 |
|---|---|
| 结果区 + enrichment 存在 | 证据列表含上下文派生条目；可展开查看来源 |
| 结果区 + enrichment 缺失 | 不渲染上下文区块（兼容旧结果） |
| 威胁情报 unknown | 中性说明，不伪造情报 |
| 导出 + enrichment | JSON 含字段 / MD 含分区 |
| 导出 + 无字段 | 不报错 |
| 历史 + enrichment | 快照携带字段 |
| 历史 + 无字段 | 按无上下文兼容渲染 |
