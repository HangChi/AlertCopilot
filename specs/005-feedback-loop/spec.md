# Feature Specification: AlertCopilot 005 人工反馈闭环

**Feature Branch**: `feat/005-feedback-loop`
**Created**: 2026-12-01
**Status**: Proposed
**Input**: PRD 12.3 迭代方向第 5 项（增加人工反馈闭环，评估模型建议质量并持续优化 Prompt）

**基线依赖**: `specs/004-smart-grouping/`（004 已交付：启发式相似度聚合 + 上下文丰富）
**前置说明**: 003 分支 `feat/003-attack-mapping` 与 004 分支 `feat/004-smart-grouping` 六件套均已完成但**尚未合入 main**；005 分支从 004 分支顺序拉取，交付时按「003 → 004 → 005」顺序合入。

---

## User Scenarios & Testing

### User Story 1 - 分析师对 AI 建议给反馈（Priority: P1）

分析师在查看一条已完成研判的结果时，可以对 AI 的建议（disposition / risk_level / summary / recommendations）给出反馈：标记为「有用 / 无用 / 误判」，并可附上简短理由。反馈提交后立即生效——反馈记录沉淀在会话内，反馈统计同步更新，供分析师与评估者查看模型建议质量。

**Why this priority**: PRD 12.3 第 5 项原文。反馈闭环是「评估模型建议质量」的直接手段——001~004 已把研判链路做得足够稳定，现在需要让分析师能表达「AI 建议到底好不好」，为后续 Prompt 优化提供依据。

**Independent Test**: 仅实现本故事即可演示——对任一 review 状态的告警，结果区出现反馈入口（三个按钮：有用 / 无用 / 误判 + 理由输入框）；提交后反馈记录出现在「反馈记录」面板，统计数字（有用 N / 无用 N / 误判 N / 反馈率 N%）实时更新；已提交过的研判再次反馈幂等（不重复记录）。

**Acceptance Scenarios**:

1. **Given** 告警 A 已完成研判且处于 review 状态，**When** 分析师查看结果区，**Then** 出现反馈入口：三个反馈类型按钮（有用 / 无用 / 误判）+ 可选理由输入框。
2. **Given** 分析师选择「误判」并填写理由「处置优先级过高，实际为误报」后提交，**When** 查看反馈记录面板，**Then** 出现新记录：告警 A、反馈类型「误判」、理由、反馈时间、AI 建议摘要快照。
3. **Given** 反馈已提交，**When** 分析师查看反馈统计，**Then** 「误判」计数 +1，反馈率（已反馈研判数 / 已完成研判数）同步更新。
4. **Given** 同一研判（同一告警同一研判时间）已提交过反馈，**When** 分析师再次提交，**Then** 幂等处理——不重复追加记录（反馈记录保持唯一）。

---

### User Story 2 - 反馈沉淀与 Prompt 优化建议（Priority: P1）

分析师在反馈记录累积后，可在「Prompt 优化建议」面板查看系统基于反馈统计生成的优化建议清单（如「存在 2 次『误判』反馈，建议在 Prompt 中补充 XXX 判别规则」）。建议可一键「应用」到会话级 Prompt 副本——应用后，后续研判的 System Prompt 使用优化后的副本（界面标注「已应用会话级 Prompt 优化，不影响磁盘模板」），实现「反馈 → 优化 Prompt」的演示闭环。

**Why this priority**: PRD 12.3 第 5 项「回填 Prompt 持续优化」的落地形态。真实模型微调/RAG 超出演示范围，规则化生成建议 + 会话级应用即可完整演示「评估 → 沉淀 → 优化」闭环，且零依赖、可解释（宪法 II）。

**Independent Test**: 仅实现本故事即可演示——对 2 条不同告警分别提交「误判」反馈后，「Prompt 优化建议」面板出现建议条目（触发条件 + 建议内容 + 依据）；点击「应用」后界面提示已应用，后续研判使用优化后 Prompt（会话内生效）；重启应用后恢复默认 Prompt（会话级，不持久化）。

**Acceptance Scenarios**:

1. **Given** 会话内已存在 ≥1 条反馈记录，**When** 分析师打开「Prompt 优化建议」面板，**Then** 显示基于反馈统计生成的建议清单（每条含触发条件、建议内容、依据的反馈记录）。
2. **Given** 存在 ≥2 条「误判」反馈（如同一场景同一类误判），**When** 查看建议清单，**Then** 出现针对该误判模式的专项建议（如「补充 XX 判别规则」）。
3. **Given** 无任何反馈记录，**When** 打开建议面板，**Then** 显示「暂无反馈，尚无优化建议」空状态，不报错。
4. **Given** 建议已应用，**When** 分析师发起新的研判，**Then** 该研判的 System Prompt 使用优化后副本，界面标注「会话级 Prompt 优化已应用（不影响磁盘模板）」；磁盘 `triage_prompt.txt` 内容不变（宪法 III 模拟标注）。
5. **Given** 应用重启（新会话），**When** 分析师查看建议与 Prompt，**Then** 恢复默认状态（反馈记录与优化副本为会话级，不跨会话持久化）。

---

## Requirements

### Functional Requirements

- **FR-501**: 研判结果区 MUST 提供反馈入口：三个反馈类型（`useful` 有用 / `useless` 无用 / `misjudged` 误判）+ 可选理由文本（≤200 字）；入口 MUST 仅在 `review / confirmed` 状态且存在合法 TriageResult 时可用（FR-105 出口原则延续）。
- **FR-502**: 反馈提交后 MUST 追加记录到会话内反馈列表（`feedback_records`，list[dict]），记录含：`alert_id`、`feedback_type`、`reason`（可选）、`feedback_time`（YYYY-MM-DD HH:MM:SS）、`disposition`、`risk_level`、`summary`（AI 建议摘要快照）；同一研判（`alert_id` + `feedback_time` 关联的研判时间）重复提交 MUST 幂等（不重复追加）。
- **FR-503**: 反馈记录 MUST 追加式沉淀（F-1）：不覆盖、不删除、不重排；反馈 MUST NOT 修改状态机、研判结果、研判历史与统计口径（反馈是评估层，只读沉淀）。
- **FR-504**: 系统 MUST 实时汇总反馈统计（`summarize_feedback` 纯函数）：`useful` / `useless` / `misjudged` 计数、反馈总数、反馈率（已反馈研判数 / 已完成研判数）；统计 MUST 随新反馈提交即时更新，纯函数可单测。
- **FR-505**: 系统 MUST 基于反馈统计生成 Prompt 优化建议（`generate_suggestions` 纯函数、规则化）：按反馈类型聚合 + 场景维度（`scenario`）识别高频误判/无用模式，生成建议条目（`trigger` 触发条件 / `suggestion` 建议内容 / `based_on` 依据的反馈记录）；无反馈时返回空列表。
- **FR-506**: 优化建议 MUST 支持「应用」到会话级 Prompt 副本（`apply_prompt_optimization` 纯函数）：应用后 `optimized_prompt` 会话键生效，后续研判 System Prompt 使用副本；界面 MUST 标注「会话级 Prompt 优化已应用（模拟，不影响磁盘模板）」，磁盘 `triage_prompt.txt` MUST NOT 被修改（宪法 III）。
- **FR-507**: 反馈与优化 MUST 为**宽松增量**：反馈记录缺失 / 为空 / 格式异常时按「无反馈」处理，不阻断列表、统计、研判与导出；旧会话（无 `feedback_records` 键）兼容。
- **FR-508**: 导出 / 历史 MUST NOT 因反馈功能变化而报错：研判结果导出内容与界面一致（同字段同值，FR-104 延续）；反馈记录独立于 TriageResult，不写入导出文件（评估层沉淀，非研判结果）。
- **FR-509**: Mock 模式 MUST 与真实模式同结构：反馈入口、记录字段、统计、优化建议在两种模式下行为一致（宪法 III——区分的是 AI 研判来源，反馈是分析师操作，两模式同结构）。

---

### Key Entities

- **FeedbackRecord（反馈记录）**: 会话实体。`alert_id` + `feedback_type`（useful/useless/misjudged）+ `reason`（可选）+ `feedback_time` + `disposition`/`risk_level`/`summary`（AI 建议摘要快照）；由 `record_feedback` 追加式维护（F-1~F-3）。
- **FeedbackSummary（反馈统计）**: 派生实体。`useful`/`useless`/`misjudged`/`total`/`feedback_rate`；由 `summarize_feedback(records, triaged_count)` 纯函数实时派生（F-4）。
- **PromptSuggestion（优化建议）**: 派生实体。`suggestion_id` + `trigger`（触发条件）+ `suggestion`（建议内容）+ `based_on`（依据反馈）；由 `generate_suggestions(summary, records)` 规则化生成（F-5）。
- **OptimizedPrompt（会话级 Prompt 副本）**: 会话实体。`optimized_prompt` 会话键；由 `apply_prompt_optimization(base_prompt, suggestions)` 生成，仅会话内生效（F-6）。

---

## Success Criteria

### Measurable Outcomes

- **SC-501**: 反馈入口正确：仅 `review / confirmed` 且存在合法 TriageResult 的告警显示反馈入口（实测：对 1 条 review 告警可见，对 pending 告警不可见）；三个反馈类型 + 理由输入框齐全。
- **SC-502**: 反馈记录正确：对固定样本提交 3 条不同反馈（useful×1 / useless×1 / misjudged×1），记录逐条追加、字段齐全（含 AI 建议摘要快照）；同一研判重复提交幂等（记录数不变）。
- **SC-503**: 反馈统计正确：`summarize_feedback` 纯函数——3 条反馈（1/1/1）得 total=3、feedback_rate=3/已完成研判数（如 5 条研判 → 60%）；追加第 4 条后统计即时更新。
- **SC-504**: 优化建议正确：存在 ≥2 条同场景「误判」反馈时，建议清单出现对应专项建议（trigger 含场景、suggestion 含判别规则方向、based_on 指向依据记录）；无反馈 → 空列表 + 空状态展示。
- **SC-505**: 会话级应用正确：应用建议后 `optimized_prompt` 生效、后续研判 System Prompt 使用副本；磁盘 `triage_prompt.txt` 校验不变（单测断言文件未修改）；界面标注「模拟」来源（宪法 III）。
- **SC-506**: 回归基线：001（42）+ 002（38）+ 004（约 34 新增）pytest 全部通过（003 未实现不涉及），新增用例后总量 ≥160；playwright e2e 既有断言保持通过（反馈入口不破坏既有 DOM 断言）。

---

## Edge Cases

- **未研判 / 研判失败告警**：pending / analyzing / failed 状态无反馈入口（FR-501，出口原则延续 FR-105）。
- **同一研判重复反馈**：幂等——不重复追加记录（F-3）；不同研判（重试后再次研判）视为不同反馈对象，允许各记一条（H-1 重复研判先例）。
- **理由为空**：`reason` 为可选字段，空值提交合法（记录 reason 为空字符串或省略）。
- **反馈不改变任何既有状态**：提交反馈后告警状态/研判结果/历史/统计口径（pending 计数）全部不变（FR-503，可单测断言）。
- **无反馈时**：反馈统计显示全 0、建议面板显示空状态、不报错（FR-507）。
- **反馈记录格式异常**（手工构造脏数据）：统计与建议按宽松处理——非法记录跳过、不崩溃（FR-507，分层校验理念）。
- **Prompt 优化应用后重启**：会话级副本丢失、恢复默认 Prompt（预期行为，Assumptions 声明）；磁盘模板始终不受影响（FR-506）。
- **优化建议生成器对混合反馈**（有用/无用/误判并存）：按类型分别聚合生成对应建议（不互相覆盖）；无用反馈侧重「输出格式/内容精简」，误判反馈侧重「判别规则补充」。
- **与聚合/智能组告警的交互**：组内告警完成研判后同样可反馈（反馈按单条研判粒度，不因聚合而改变）；智能组条目本身无反馈入口（非研判对象）。
- **与导出/历史兼容**：反馈记录不写入导出文件与历史快照（评估层独立，FR-508）；旧会话（无 feedback_records）兼容。

---

## Assumptions

- 005 延续本地单机演示定位：无多用户、无鉴权、无数据库；反馈记录与优化副本存 session_state（`feedback_records` / `optimized_prompt`），跨会话不持久化。
- 反馈类型为固定枚举三值（useful / useless / misjudged），不扩展自定义反馈类型。
- 反馈以**单条研判**为粒度：反馈对象是某条 TriageResult（以研判时间区分），不是告警整体（重复研判可各有反馈）。
- Prompt 优化为**演示级规则生成**（按反馈统计 + 场景聚合 + 模板），非真实模型微调 / RAG / 在线调优；应用仅作用于会话内副本，MUST NOT 修改磁盘模板（宪法 III 模拟标注）。
- 反馈是**评估层只读沉淀**：不改变状态机、不触发自动重研判、不参与 AI 输出链路（Mock/Real 结构一致，FR-509）。
- 零新增依赖：反馈记录 / 统计 / 建议生成 / Prompt 副本均用标准库 + 既有 Streamlit 能力实现（沿用 002/003/004 零依赖基调）。
- 004 的 `enrichment` 与 003 的 `attack_techniques` 增强字段在 005 继续生效（005 不破坏已交付能力，只在其上叠加反馈评估层）。

---

## 明确不含（Out of Scope）

| 项 | 依据 |
|---|---|
| 跨会话反馈持久化（数据库 / 文件） | 无数据库基线；session_state 会话级沉淀足够演示 |
| 真实 Prompt 调优（模型微调 / RAG / 在线 Prompt 工程） | 超出演示范围；规则化建议 + 会话级应用是演示形态（宪法 III 模拟标注） |
| 修改磁盘 `triage_prompt.txt` | FR-506：优化仅作用会话副本，磁盘模板 MUST NOT 被修改 |
| 基于反馈的自动重研判 / 自动修正结果 | 宪法 II「AI 只提供建议，处置由人确认」+ 反馈是评估层不触发行为 |
| 反馈影响 AI 供应商 / 模型选择 | 供应商与型号本宪法不锁定，反馈不参与选型 |
| 反馈审计 / 多用户权限 | 无鉴权基线；属生产化演进（DEPLOYMENT §5.3） |
| 反馈写入导出文件 / 历史快照 | FR-508：评估层独立，不混入研判结果交付物 |
