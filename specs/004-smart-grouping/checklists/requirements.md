# Specification Quality Checklist: AlertCopilot 004 启发式相似度聚合 + 上下文丰富

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-01
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs)
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No [NEEDS CLARIFICATION] markers remain
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic (no implementation details)
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification

## Notes

- 验证记录（2026-12-01）：所有条目经逐项核对通过。
  - Content Quality：spec 全文无技术栈/框架/API 提及（未出现 python/streamlit/smart_grouping.py 等实现词）；
    面向分析师价值表述（列表更清晰、研判更具体）；2 个用户故事 + 9 项 Edge Cases + 6 SC 全部完成。
  - Requirement Completeness：无 [NEEDS CLARIFICATION]；FR-401~FR-409 均为可判定描述；
    SC-401~SC-406 含可测锚点（SC-401 用实测场景映射：203.0.113.4+port_scan 3 条聚合、
    203.0.113.17/.38+anomalous_login 各 2 条、normal_login 8 条不聚合、4 预埋组 + 3 智能组；
    SC-403 用实测资产/威胁情报锚点）；每 US 有 Given/When/Then 场景；Edge Cases 覆盖
    9 项关键交互（预埋与智能并存/不同场景误并/时间窗边界/良性场景/威胁未知/资产未覆盖/
    enrichment 缺失/导出历史兼容/主告警确认后组内仍可研判）。
  - Feature Readiness：每条 FR 均可在 Acceptance Scenarios 中找到对应锚点
    （FR-401→US1-S1，FR-402→US1-S1/3，FR-403→US1-S2，FR-406→US2-S1，
    FR-407→US2-S1，FR-408→US2-S2/3，FR-409→US2-S4）；
    用户场景覆盖动态聚合 + 上下文丰富两条主线，P1 两项均可独立演示（Mock 无需真实 API）。
- 与宪法的对齐核对（Constitution v1.1.0）：
  - I 条（最小闭环优先）：智能组是**展示层派生**（FR-405 不强制合并研判、不创建聚合级 AI 输出、
    不改 alerts.json/状态机/核心校验——data-model §5）；enrichment 是增强输入，核心字段校验
    不受影响（FR-006 既有逻辑保持）。
  - II 条（AI 可复核）：聚合有 `similarity_reason` 可解释文本（R-401），组内明细可展开核对；
    enrichment 随 user message 喂 AI，evidence 引用上下文生成，分析师可核对「为什么这么判」；
    threat_intel 未匹配显示「未知」中性说明、不伪造情报（US2-S4）。
  - III 条（真实与模拟明确区分）：Mock 按 derive_enrichment 规则生成**同结构** enrichment 并
    固定注入 evidence（FR-408，可复现），Real 结构一致；来源标注沿用「模拟研判/真实模型」区分
    （R-404）——区分的是来源不是结构；智能组与预埋组来源标注区分（「智能聚合（启发式）」vs「重复告警」，FR-404）。
  - IV 条（演示稳定性）：智能组复用 002 展开交互，操作路径不增深（R-406/SC-406）；
    enrichment 宽松可选（R-405），缺失/非法降级展示而非失败，失败路径不增多；
    数据源为内置静态表，离线可演示（R-408）。
- Notes 里记录实测推翻文档的地方：PRD 12.3 第 1 项只说「相似度聚合留待后续」、第 3 项说
  「基于资产重要性、历史行为和威胁情报丰富上下文」，未定义聚合粒度与上下文来源；本 spec 将
  聚合明确为**纯规则启发式（源 IP/场景/时间窗/目标特征）+ 与预埋组并存**、上下文明确为
  **内置精简静态表 + 纯函数派生 + 宽松可选增强输入**——这是对 PRD 的实现粒度定义而非偏差。
- 范围边界：非目标（机器学习相似度模型、合并研判/聚合级 AI 输出、真实 CMDB/威胁情报订阅、
  跨会话持久化、修改 alerts.json、自动处置/SOAR 联动）在 Assumptions 与 Out of Scope 表中
  显式表达，防止 plan/tasks 范围膨胀。
- 依赖边界：004 依赖 001 Alert 契约 + 002 预埋聚合（只读复用）；003 六件套已完成未实现，
  004 不依赖 003 代码（回归基线为 001+002 的 96 例，SC-405）；交付时按 003→004 顺序合入。
