# Feature Specification: AlertCopilot 003 MITRE ATT&CK 技术映射

**Feature Branch**: `feat/003-attack-mapping`
**Created**: 2026-12-01
**Status**: Proposed
**Input**: PRD 12.3 迭代方向第 2 项（接入 MITRE ATT&CK 等公开知识体系，增强攻击技术映射）

**基线依赖**: `specs/002-enhancements/`（002 已交付：筛选/统计/导出/历史/聚合，80 pytest + e2e 全绿合入 main）

---

## User Scenarios & Testing

### User Story 1 - 研判结果映射到 ATT&CK 技术（Priority: P1）

分析师在查看 AI 研判结果时，除了看到「攻击类型」的自然语言描述（如「SSH 暴力破解」），
还能看到该攻击映射到的 MITRE ATT&CK 技术：技术 ID（如 `T1110`）、所属战术阶段
（如 Initial Access / Credential Access）、技术名称（如 Brute Force），以及模型对该映射的置信度。
映射信息与攻击类型并列展示，供分析师核对模型判断是否符合安全知识体系。

**Why this priority**: PRD 12.3 迭代方向第 2 项，是「AI 辅助研判 + 人工确认」可解释性主线的
核心增强——把自由文本 `attack_type` 升级为可复核的标准技术映射，分析师可据此判断模型依据。

**Independent Test**: 仅实现本故事即可演示——对固定样本任一告警完成研判后，结果区
「攻击类型」旁出现 ATT&CK 映射徽章（技术 ID + 战术 + 名称 + 置信度）；Mock 模式
无需真实 API 即可看到 5 个场景各映射到固定技术。

**Acceptance Scenarios**:

1. **Given** 任一告警已完成研判且处于 review 状态，**When** 分析师查看研判结果区，**Then** 显示攻击类型文本与 ATT&CK 映射卡片：技术 ID（`Txxxx` 格式）、战术阶段、技术名称、置信度（high/medium/low）。
2. **Given** 研判结果为 ssh_bruteforce 场景，**When** 分析师查看映射，**Then** 映射到 `T1110`（Brute Force）+ 子技术 `T1110.001`（Password Guessing），战术阶段含 Credential Access。
3. **Given** 研判结果未产生有效映射（模型未输出技术或输出未知 ID），**When** 分析师查看结果区，**Then** 显示「未匹配到已知 ATT&CK 技术」占位说明，研判结果本身不受影响（不视为失败）。
4. **Given** 结果区已展示映射卡片，**When** 分析师点击技术 ID，**Then** 可看到该技术的简短说明（描述、适用场景），供人工复核参考。

---

### User Story 2 - 模拟研判也输出一致的技术映射（Priority: P1）

分析师在 Mock 模式（无真实 API）下完成研判，结果区同样展示 ATT&CK 映射，
且与真实模式展示结构完全一致（同字段同值），确保演示体验统一、可离线验证。

**Why this priority**: 宪法 III「真实与模拟明确区分」+ 演示稳定性。Mock 模式是本项目默认
演示路径（无密钥即回落 mock），映射能力必须在 mock 下同样可见，否则演示效果打折。

**Independent Test**: 仅实现本故事即可演示——`AI_PROVIDER=mock` 启动应用，对任一告警研判，
结果区展示与真实模式一致的 ATT&CK 映射卡片（内容由 Mock 按场景固定生成）。

**Acceptance Scenarios**:

1. **Given** `AI_PROVIDER=mock` 且界面标注「模拟研判」，**When** 分析师对 ssh_bruteforce 告警完成研判，**Then** 映射卡片显示 `T1110` / `T1110.001` / Brute Force / Credential Access / high，与真实模式结构一致。
2. **Given** mock 模式研判 port_scan 告警，**When** 查看映射，**Then** 显示 `T1046`（Network Service Discovery）对应侦察战术，置信度 medium 或 high。
3. **Given** mock 模式研判 normal_login 告警，**When** 查看映射，**Then** 显示 `T1078.004`（Valid Accounts: Cloud Accounts）或「良性行为无攻击技术」类说明——良性场景不强制映射攻击技术。

---

## Requirements

### Functional Requirements

- **FR-301**: TriageResult 新增可选字段 `attack_techniques`（数组），每条含 `technique_id`（`Txxxx` / `Txxxx.xxx` 格式）、`tactic`（战术阶段）、`name`（技术名称）、`confidence`（high/medium/low）、`description`（简短说明，可选）。
- **FR-302**: `attack_techniques` 为**宽松可选字段**：缺失 / 为空数组 / 结构非法 / 含未知技术 ID 时，按「未映射」处理并展示占位说明，MUST NOT 导致研判失败（与 FR-006 核心字段严格校验形成分层：核心严格、映射宽松）。
- **FR-303**: 系统 MUST 内置 ATT&CK 技术目录（`services/attack_map.py`）：覆盖固定样本 5 类场景的技术映射（ssh_bruteforce→T1110/T1110.001、anomalous_login→T1078/T1078.001、port_scan→T1046、normal_login→T1078.004/良性、duplicate→不单独映射），每条技术含 ID、战术、名称、中文描述、参考链接。
- **FR-304**: MockProvider MUST 按场景生成固定的 `attack_techniques`（与真实模式同结构、同字段、同值），不发起网络请求。
- **FR-305**: RealProvider 输出后 MUST 经统一规范化：技术 ID 大小写/格式校验、与内置目录匹配、未知 ID 过滤（标记为未映射而非整体失败）。
- **FR-306**: 研判结果区 MUST 展示 ATT&CK 映射卡片：技术 ID 徽章 + 战术阶段 + 技术名称 + 置信度；点击技术 ID 可展开查看技术说明（描述/参考链接）。
- **FR-307**: 未映射（无 `attack_techniques` 或全部非法）时 MUST 展示「未匹配到已知 ATT&CK 技术」占位说明，不渲染空卡片。
- **FR-308**: 导出 JSON / Markdown MUST 包含 `attack_techniques` 字段（与界面展示同字段同值）；历史快照 MUST 同样记录 `attack_techniques` 快照。
- **FR-309**: ATT&CK 目录 MUST 支持按技术 ID 查询与按场景/关键字推荐；查询失败（ID 不存在）返回 None 而非抛异常。

---

### Key Entities

- **AttackTechnique（ATT&CK 技术）**: 目录实体。`technique_id`（如 `T1110.001`）、`tactic`（如 `Credential Access`）、`name`（如 `Brute Force`）、`description`（中文说明）、`url`（官方参考链接）。
- **AttackMapping（研判映射）**: 派生实体。研判结果中 `attack_techniques` 数组元素：`technique_id` / `tactic` / `name` / `confidence` / `description`；由模型输出 + 目录匹配规范化后生成。
- **AttackMapIndex（目录索引）**: 查询结构。`by_id(technique_id) -> AttackTechnique | None`、`suggest_for(scenario) -> list[AttackTechnique]`。

---

## Success Criteria

### Measurable Outcomes

- **SC-301**: 固定样本 5 类场景全部映射成功（mock 模式）：ssh_bruteforce→`T1110`、anomalous_login→`T1078`、port_scan→`T1046`、normal_login→`T1078.004`（或良性说明）、duplicate→无映射（占位说明）；每个映射含合法 tactic 与 confidence。
- **SC-302**: 宽松校验正确：构造缺失 `attack_techniques` / 空数组 / 非法 ID / 未知技术的 TriageResult，全部按「未映射」处理，研判不失败（单测断言不抛 AIValidationError）。
- **SC-303**: 目录查询正确：`by_id("T1110.001")` 返回对应技术；`by_id("T9999")` 返回 None；`suggest_for("ssh_bruteforce")` 返回 ≥1 条技术。
- **SC-304**: 导出一致性：对含映射的研判结果导出 JSON/MD，`attack_techniques` 字段完整且与界面展示同字段同值；历史快照含映射。
- **SC-305**: 回归基线：001 的 42 + 002 的 38 pytest 用例全部通过，新增用例后总量 ≥96；playwright e2e 既有断言保持通过（映射卡片不破坏既有 DOM 断言）。
- **SC-306**: 界面呈现：研判结果区显示映射卡片（技术 ID + 战术 + 名称 + 置信度）；未映射时显示占位说明；操作路径不增深（查看映射说明为展开式单步）。

---

## Edge Cases

- **模型未输出 `attack_techniques`**：宽松处理——按未映射展示占位，研判结果其余字段正常渲染（FR-302 分层校验的核心场景）。
- **模型输出未知技术 ID**（不在内置目录）：过滤该条，按未映射或部分映射处理；不整体失败（FR-305）。
- **模型输出格式错误**（非数组 / 数组元素缺字段 / confidence 非法）：整字段按未映射处理，不抛异常（FR-302）。
- **技术 ID 大小写/格式漂移**（如 `t1110`、`T1110.1`、`T 1110`）：统一规范化后再匹配目录；无法规范化则视为未知（FR-305）。
- **良性场景（normal_login）无攻击技术**：Mock 映射到 `T1078.004`（Valid Accounts）但置信度 low + 说明「良性行为」，或直接返回空数组展示「该行为不映射攻击技术」——spec 决策：**良性场景返回空数组 + 专用占位说明**，避免把正常登录硬映射成攻击技术。
- **duplicate 场景不单独映射**：重复告警无独立攻击技术（信息不足），展示「重复告警不单独映射技术」说明；聚合组主告警正常映射。
- **与导出/历史的兼容**：`attack_techniques` 为可选字段——旧结果（无此字段）导出/历史记录不报错，按无映射处理。
- **真实模式模型未按 Prompt 输出**（忽略映射指令）：RealProvider 规范化后可能得到空映射——按未映射展示，不伪装成功（宪法 III）。

---

## Assumptions

- 003 延续本地单机演示定位：无多用户、无鉴权、无数据库；所有新状态仍存 session_state（`attack_techniques` 存于 `triage_results` 结果 dict，无新增会话键）。
- ATT&CK 目录为**内置精简版**（覆盖固定样本 5 类场景的常用技术），非完整 ATT&CK 全量数据库；完整知识库接入属后续演进（PRD 12.3 未限定实现粒度）。
- 技术 ID / 战术阶段 / 名称引用 MITRE ATT&CK 公开命名（ATT&CK v15+），中文描述为项目自撰（注明「基于 ATT&CK 官方定义整理」），参考链接指向 `attack.mitre.org` 官方页面。
- 映射是**增强字段**：不改 `alerts.json`、不改状态机、不改 001/002 核心校验逻辑；`attack_type` 文本字段保持不变（映射是其补充而非替代）。
- 置信度由模型自评（`confidence ∈ {high, medium, low}`），是「模型对该技术匹配的把握」，不是风险等级替代（宪法 II：风险等级表达处置优先级，不是模型置信度）。
- 真实模式不可用时 Mock 兜底并标注「模拟研判」（宪法 III），映射能力在两种模式下结构一致。
- 零新增依赖：ATT&CK 目录为静态 Python 数据（dict/list），查询为纯函数，标准库足够（沿用 002 零依赖基调）。

---

## 明确不含（Out of Scope）

| 项 | 依据 |
|---|---|
| 完整 ATT&CK 全量知识库 / 在线拉取 | 内置精简版足够覆盖样本；在线拉取引入网络依赖与版本管理，违反零依赖基调 |
| 攻击链/战术序列分析（多技术关联成攻击链） | 超出单条研判粒度；PRD 12.3 未要求，属后续演进 |
| 基于映射的自动处置/联动 | 宪法 II「AI 只提供建议，处置由人确认」+ 003 边界 |
| 修改 `attack_type` 文本语义 | 映射是补充展示，不改既有字段契约（001/002 兼容） |
| 真实 ATT&CK 数据的版权/订阅集成 | 演示用公开命名 + 自撰描述，不集成商业数据源 |
