# Feature Specification: AlertCopilot 004 启发式相似度聚合 + 上下文丰富

**Feature Branch**: `feat/004-smart-grouping`
**Created**: 2026-12-01
**Status**: Proposed
**Input**: PRD 12.3 迭代方向第 1 项（相似度聚合，002 留待后续）+ 第 3 项（基于资产重要性、历史行为和威胁情报丰富上下文）

**基线依赖**: `specs/003-attack-mapping/`（003 已交付：ATT&CK 技术映射，可选增强字段 + 内置精简目录）
**前置说明**: 003 分支 `feat/003-attack-mapping` 已完成六件套但**尚未合入 main**；004 分支从 003 分支顺序拉取，交付时按「003 → 004」顺序合入。

---

## User Scenarios & Testing

### User Story 1 - 动态相似度聚合，不再依赖预埋 duplicate_of（Priority: P1）

分析师在告警列表看到的不再只有「预埋重复告警」的静态分组：系统按**源 IP / 目标端口 / 攻击类型 / 时间窗**动态识别行为相似的告警并聚合展示，即使这些告警在数据中没有预埋 `duplicate_of` 标记。分析师可以展开智能聚合组查看组内明细，确认系统识别出的「同一攻击事件的多条证据」。

**Why this priority**: 002 的聚合依赖预埋 `duplicate_of`（数据作者手工标注），真实场景不可用；004 把「重复告警压缩」从展示层升级为真正的智能去重（用户确认的 004 定位），是相似度聚合的完整落地。

**Independent Test**: 仅实现本故事即可演示——对固定样本，`203.0.113.4` 的 3 条 port_scan（ALT-013/014/015，扫描不同目标）动态聚合为「智能组」；预埋 duplicate 组（002）与启发式组**并存**展示。

**Acceptance Scenarios**:

1. **Given** 固定样本 30 条告警，**When** 分析师查看列表，**Then** 除 002 预埋聚合组外，出现启发式聚合组：`203.0.113.4` + port_scan 的 3 条告警聚合为 1 个智能组条目。
2. **Given** 启发式聚合组已展开，**When** 分析师查看组内明细，**Then** 每条显示告警 ID/名称/目标/时间/风险/状态，且标注「智能聚合（启发式）」来源。
3. **Given** 启发式聚合组的主告警，**When** 分析师选中并研判，**Then** 组内其余告警标记为「已合并到主告警」状态（展示层语义），各自仍可单独研判（不强制合并）。
4. **Given** 无相似告警的普通条目，**When** 分析师查看列表，**Then** 不产生聚合组（不误聚 normal_login 等良性场景）。

### User Story 2 - 上下文丰富：资产重要性 / 历史行为 / 威胁情报（Priority: P1）

分析师在研判结果中看到的不再是「裸告警字段」：系统在研判前为告警补充三类上下文——**资产重要性**（目标资产的关键等级）、**历史行为**（该来源/用户的历史告警频率）、**威胁情报**（来源 IP 的已知威胁特征），并随告警 JSON 一起喂给 AI。研判结果的 evidence/summary 因此更具体（如「目标资产为关键业务系统」「该来源 IP 近期多次触发告警」）。

**Why this priority**: PRD 12.3 第 3 项原文；上下文直接喂给 AI 提升研判质量（用户确认的 004 定位）——是「AI 辅助研判」质量提升的核心路径。

**Independent Test**: 仅实现本故事即可演示——对任一告警研判，结果区「证据」中出现上下文派生的条目（资产重要性/历史行为/威胁情报），且与无上下文时（基线）相比 evidence 明显更丰富。

**Acceptance Scenarios**:

1. **Given** 任一告警进入研判，**When** AI 收到告警 JSON，**Then** JSON 含新增 `enrichment` 区块：`asset_importance`（关键/重要/普通）、`historical_activity`（来源/用户近期告警数）、`threat_intel`（来源 IP 威胁特征或「未知」）。
2. **Given** 目标资产为高价值（如 10.0.0.1 业务核心），**When** 分析师查看研判结果，**Then** evidence 中出现「目标资产为关键业务系统，需优先核查」类条目。
3. **Given** 来源 IP 有多次告警历史，**When** 分析师查看研判结果，**Then** evidence 中出现「该来源近期 N 次触发告警」类条目。
4. **Given** 无威胁情报匹配，**When** 分析师查看结果，**Then** 显示「来源 IP 暂无已知威胁情报」中性说明，不伪造情报。

---

## Requirements

### Functional Requirements

- **FR-401**: 系统 MUST 按**启发式相似度**动态聚合告警（不再仅依赖预埋 `duplicate_of`）：以 `source_ip`（或 `user_name`）为维度，结合 `scenario`（攻击类）/ `target_ip` / 时间窗（如 60 分钟内）计算相似度，相似的告警聚合为「智能组」（SmartGroup）。
- **FR-402**: 智能组与 002 预埋聚合组**并存**：预埋组（duplicate_of）维持 002 行为不变；启发式组仅对**非 duplicate 场景**且无预埋标记的攻击类告警生效（互不冲突、不双重分组）。
- **FR-403**: 聚合判定为**纯函数可单测**：`build_smart_groups(alerts, window_min=60) -> (smart_groups, coverage)`；`coverage` 为被聚合告警数/参与计算告警数，供界面标注「智能聚合覆盖 N 条」。
- **FR-404**: 智能组条目在列表展示为聚合条目（复用 002 展开交互）：组条目显示「智能聚合 · 主告警名 · +N 相似」；展开后组内明细标注「智能聚合（启发式）」来源，与预埋组「重复告警」来源区分。
- **FR-405**: 智能组内告警**不强制合并研判**：主告警研判后组内其余仍可单独选中研判；组内其余告警显示「已并入主告警分析」提示（展示层语义，不改变状态机）。
- **FR-406**: 系统 MUST 在研判前为告警派生 `enrichment` 上下文（数据建模，新增 `services/enrichment.py`）：`asset_importance`（按资产重要性表：关键/重要/普通）、`historical_activity`（同来源/用户近 N 条告警计数 + 时间跨度）、`threat_intel`（来源 IP 威胁特征表匹配或「未知」）。
- **FR-407**: `enrichment` MUST 随告警 JSON 一起喂给 AI（User 消息含 enrichment 区块），Prompt 同步说明如何使用；Mock 模式按规则派生同样的 enrichment（两模式一致，宪法 III）。
- **FR-408**: 研判结果的 evidence 出现上下文派生的条目（如资产重要性/历史行为/威胁情报），由模型引用 enrichment 生成；Mock 模式在 evidence 中固定注入对应条目（可复现，R-403）。
- **FR-409**: 导出 JSON/Markdown 的「攻击类型」分区后新增「上下文丰富」分区（导出 `enrichment` 快照）；历史快照携带 `enrichment`（可选字段，兼容旧结果）。

---

### Key Entities

- **SmartGroup（智能聚合组）**: 派生实体。`master`（主告警 dict，按时间最早或 severity 最高选定）+ `similar_alerts`（相似告警列表）+ `similarity_reason`（聚合依据文本，如「同源 IP 203.0.113.4，60 分钟内，端口扫描」）。
- **EnrichmentContext（丰富上下文）**: 派生实体。`asset_importance`（关键/重要/普通）+ `historical_activity`（count/scope）+ `threat_intel`（已知特征/未知）；由 `services/enrichment.py` 纯函数派生，随告警 JSON 喂给 AI。
- **EnrichmentSource（上下文数据源）**: 静态/派生数据。`asset_importance_map`（资产→等级）、`threat_intel_map`（IP→已知特征）、`historical_activity`（实时从 alerts 统计）。

---

## Success Criteria

### Measurable Outcomes

- **SC-401**: 启发式聚合正确：固定样本中 `203.0.113.4`+port_scan 的 3 条（ALT-013/014/015）聚合为 1 个智能组；`203.0.113.17`/`203.0.113.38`+anomalous_login 各 2 条聚合；normal_login 8 条**不聚合**（良性场景排除）；预埋 6 条 duplicate 维持 002 聚合（共 4 预埋组 + 3 智能组）。
- **SC-402**: 聚合判定纯函数：`build_smart_groups` 相同输入必得相同输出（可单测）；`coverage` 数值可测（参与计算的攻击类告警 / 被聚合进组的告警）。
- **SC-403**: 上下文丰富正确：固定样本 30 条全部可派生 enrichment（资产 5 个全部有等级映射；威胁情报表覆盖部分来源 IP，未覆盖的显示「未知」）；enrichment 随告警 JSON 到达 AI 链路（单测断言 user message 含 enrichment 区块）。
- **SC-404**: 展示与导出：智能组条目可见且标注「智能聚合」；展开明细含「启发式」来源标注；导出 JSON/MD 含「上下文丰富」分区；历史快照携带 enrichment（可选字段兼容旧结果）。
- **SC-405**: 回归基线：001/002/003 的 pytest 全部通过（003 未实现，回归为 001+002 的 96 例），新增用例后总量 ≥130；playwright e2e 既有断言保持通过（智能组不破坏既有 DOM 断言）。
- **SC-406**: 界面呈现：操作路径不增深（展开/查看复用 002 交互）；智能组与预埋组视觉区分（来源标注不同）；无上下文缺失时的降级展示（占位说明而非报错）。

---

## Edge Cases

- **同一来源既触发预埋 duplicate 又有相似攻击告警**（如 203.0.113.4 有 1 条 duplicate + 3 条 port_scan）：duplicate 走预埋组、port_scan 走智能组，两者独立（FR-402，不冲突）。
- **智能聚合把「不同攻击类型」误并**（如同源 IP 的 ssh_bruteforce + port_scan）：聚合维度含 `scenario`，不同场景不聚合（FR-401 设计约束，可单测断言）。
- **时间窗边界**（告警恰好在窗口外）：窗口默认 60 分钟，边界外的同源告警不聚合（时间窗可配，单测断言边界行为）。
- **normal_login 等良性场景**：设计上排除（不参与启发式聚合），避免把正常行为误聚为攻击（FR-401 + SC-401）。
- **无威胁情报匹配的来源 IP**：`threat_intel = "未知"` 中性说明，不伪造情报（US2-S4 / FR-406）。
- **资产重要性表未覆盖的资产**：默认「普通」等级 + 标注「未配置重要性」说明（FR-406 降级）。
- **enrichment 缺失/非法**：AI 链路宽松处理——enrichment 是增强信息，缺失不导致研判失败（沿用 003 分层校验理念，核心字段严格、增强宽松）。
- **与导出/历史兼容**：`enrichment` 为可选字段——旧结果（无此字段）导出/历史不报错（FR-409 + 002 兼容先例）。
- **智能组主告警被确认后**：组内其余告警仍可独立研判（不因主告警状态改变而锁定，FR-405）。

---

## Assumptions

- 004 延续本地单机演示定位：无多用户、无鉴权、无数据库；新派生数据（SmartGroup / enrichment）存 session_state 或实时派生，无新增持久化。
- 启发式聚合为**纯规则启发式**（源 IP/场景/时间窗/目标特征组合），不引入机器学习相似度模型（R-401 论证：零依赖基调 + 演示可解释性）。
- 资产重要性表与威胁情报表为**内置精简静态数据**（覆盖固定样本的 5 个资产与常见来源 IP），非真实 CMDB/威胁情报订阅（沿用 003 内置目录先例）。
- `enrichment` 是**喂给 AI 的增强输入**：不改 `alerts.json` 原始字段、不改 TriageResult 必填字段、不改状态机（data-model §5 声明）。
- 上下文丰富与启发式聚合的派生都是纯函数（可单测、确定性），Mock 模式与 Real 模式同结构（宪法 III）。
- 003 的 `attack_techniques` 增强字段在 004 继续生效（004 不破坏 003 已交付能力）。
- 零新增依赖：启发式聚合与上下文丰富用标准库（datetime/json）+ 既有 Streamlit 能力即可实现。

---

## 明确不含（Out of Scope）

| 项 | 依据 |
|---|---|
| 机器学习相似度模型（embedding/聚类） | 违反零依赖基调；规则启发式足够覆盖演示样本，且可解释（宪法 II） |
| 合并研判 / 聚合级 AI 输出 | 宪法 I「不合并研判、不创建聚合级 AI 输出」；智能组是展示层 + 上下文增强，研判仍单条粒度 |
| 真实 CMDB / 威胁情报订阅 | 演示用内置精简表；真实集成属生产化演进（DEPLOYMENT §5.3） |
| 跨会话智能组 / 持久化 | 无数据库基线；会话内实时派生足够演示 |
| 修改 `alerts.json` 结构或预埋 duplicate 语义 | 002 契约保持；启发式聚合是新增独立维度，不改变预埋数据 |
| 自动处置 / 基于聚合的 SOAR 联动 | 宪法 II「处置由人确认」+ 004 边界 |
