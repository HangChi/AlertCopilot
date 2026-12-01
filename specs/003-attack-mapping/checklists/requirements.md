# Specification Quality Checklist: AlertCopilot 003 MITRE ATT&CK 技术映射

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
  - Content Quality：spec 全文无技术栈/框架/API 提及（未出现 python/streamlit/attack_map.py 等实现词）；
    面向分析师价值表述；2 个用户故事 + 8 项 Edge Cases + 6 SC 全部完成。
  - Requirement Completeness：无 [NEEDS CLARIFICATION]；FR-301~FR-309 均为可判定描述；
    SC-301~SC-306 含可测锚点（其中 SC-301 用实测场景映射：T1110 / T1078 / T1046 /
    T1078.004、SC-302 用宽松校验矩阵）；每 US 有 Given/When/Then 场景；Edge Cases 覆盖
    8 项关键交互（字段缺失/未知 ID/格式漂移/良性场景/duplicate/导出历史兼容/真实模型失配）。
  - Feature Readiness：每条 FR 均可在 Acceptance Scenarios 中找到对应锚点
    （FR-301→US1-S1，FR-302→US1-S3，FR-304→US2-S1，FR-306→US1-S1/4，FR-308→US1-S1）；
    用户场景覆盖映射展示 + 双模式一致性两条主线，P1 两项均可独立演示（Mock 无需真实 API）。
- 与宪法的对齐核对（Constitution v1.1.0）：
  - II 条（AI 可复核）：映射字段在渲染前经规范化与目录匹配（R-305），未映射占位而非
    展示模型裸输出——「校验后才渲染」逐字对齐；置信度与 risk_level 语义分离（R-304）。
  - III 条（真实与模拟明确区分）：Mock 固定映射与 Real 规范化输出**结构一致**，
    来源标注沿用「模拟研判/真实模型」区分（R-303）——区分的是来源不是结构。
  - IV 条（演示稳定性）：宽松校验（R-301）保证映射异常不阻断研判、失败路径不增多；
    目录内置离线可演示（R-302）；查看技术说明为展开式单步不增深操作路径（R-306/SC-306）。
  - I 条（最小闭环优先）：映射是只读增强字段，不改 alerts.json/状态机/核心校验
    （data-model §5），不接自动处置（spec Out of Scope）。
- Notes 里记录实测推翻文档的地方：PRD 12.3 只说「接入 MITRE ATT&CK 等公开知识体系」，
  未定义映射粒度与校验策略；本 spec 将映射明确为**可选增强字段 + 内置精简目录 + 宽松校验**，
  并给出分层校验依据（核心严格、映射宽松）——这是对 PRD 的实现粒度定义而非偏差。
- 范围边界：非目标（完整 ATT&CK 库、在线拉取、攻击链分析、自动处置、修改 attack_type
  语义、版权集成）在 Assumptions 与 Out of Scope 表中显式表达，防止 plan/tasks 范围膨胀。
