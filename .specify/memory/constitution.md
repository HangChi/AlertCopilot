<!--
Sync Impact Report
- Version change: 1.0.0 → 1.1.0
- Modified principles:
  - I「最小闭环优先」：「不做告警聚合」由「全阶段禁止」收敛为「001 阶段边界」——
    002 引入展示级重复告警聚合压缩（仅列表折叠/展开与明细展示，不改变告警数据、不执行合并研判、
    不触碰 AI 输出链路）；SOAR 级自动聚合/去重/关联仍为非目标（PRD 12.3）。
  - 新增 IV「P1 增强能力（002）」：筛选 / 统计 / 导出 / 研判历史为 002 范围，可追溯回 PRD 4.2 P1。
- Added sections: 无
- 评估对既有 spec/plan 的影响：001 spec/plan 明确「不做告警聚合」为 001 非目标；本修订仅放宽
  002 阶段的展示级聚合，001 已交付内容不受影响，无需回改 001 文档。
- Follow-up TODOs:
  - 大模型 API 供应商与型号未定（PRD 12.2 待确认），AI 适配层必须接口化，实现阶段再选型
  - AI 编程工具实际使用记录（ChatGPT/Cursor 等）须在交付说明中据实填写，不得虚构
  - 演示模式（真实 API vs Mock）未定，界面必须清楚标注当前模式
-->

# AlertCopilot Constitution
面向 SOC 分析师的 AI 安全告警智能研判助手（4 小时可交互 MVP Demo）。本宪法是全仓库最高约束，任何 spec / plan / 代码 / 文档不得与之冲突。

## Core Principles

### I. 最小闭环优先（NON-NEGOTIABLE）
- 001 阶段只做「告警选择 → 详情查看 → AI 研判 → 人工确认」四步闭环。
- 001 阶段 MUST NOT 扩展非 PRD 范围的功能（不做告警聚合、真实设备联动、自动处置、登录权限、数据库）。
- 002 阶段引入展示级重复告警聚合压缩（列表折叠/展开与明细展示）MUST NOT：修改底层告警数据、
  执行合并研判、接入 SOAR/自动处置；聚合仅作用于展示层。
- 时间预算 240 分钟内，P0 功能必须全部完成；P1 功能仅在前置完成后 MAY 追加。

### II. AI 可复核（NON-NEGOTIABLE）
- AI 输出 MUST 是结构化 JSON（disposition / risk_level / attack_type / summary / evidence / uncertainties / recommendations），后端 MUST 校验字段与枚举后才渲染。
- 证据、推断与信息缺口 MUST 分开展示；风险等级表达的是处置优先级，不是模型置信度。
- 证据不足时 MUST 输出 `insufficient_evidence` / `UNKNOWN`，不得强行定性。
- AI 只提供建议，处置动作由分析师确认，界面 MUST 提供人工确认入口。

### III. 真实与模拟明确区分（NON-NEGOTIABLE）
- 模拟数据 MUST 在界面标注「模拟数据」，Mock 研判结果 MUST 标注「模拟研判」，不得冒充真实模型响应。
- API Key MUST 从环境变量读取，MUST NOT 硬编码或提交仓库。
- 交付说明 MUST 据实记录 AI 开发工具使用情况，不得虚构。

### IV. 演示稳定性（MUST）
- 模拟告警样本 MUST 覆盖可疑攻击 / 一般异常 / 正常行为 / 证据不足四类场景（数量分布见 spec）。
- 模型调用失败、超时、非 JSON 输出时 MUST 有清晰错误提示与重试入口，不得静默显示伪造成功。
- 主要操作路径不得超过四步，关键按钮和当前状态 MUST 清晰可见。

### V. P1 增强能力（002 范围，PRD 4.2 可追溯）
- 告警列表 MUST 支持按风险等级筛选（过滤展示，不改变底层数据）。
- 顶部 MUST 展示简单统计：告警总数 / 高风险数 / 待研判数；统计口径 MUST 与列表过滤联动一致。
- 单条研判结果 MUST 支持导出 JSON 或 Markdown（导出内容与界面展示一致）。
- 会话内 MUST 保留已完成的研判历史（含结果与确认状态），历史 MUST 只读、不影响当前研判。

## 技术栈与架构约束
- 语言 Python，交互界面 Streamlit，数据本地 JSON/CSV + Session State，配置环境变量 / .env（MUST NOT 提交 .env）。
- 架构分层 MUST 为：展示层（Streamlit）→ 业务逻辑层（加载/校验/状态/异常）→ AI 适配层（封装模型差异）→ 数据层（本地模拟数据）。
- AI 适配层 MUST 接口化（AIProvider 抽象），真实 API 与 Mock 实现可切换；供应商与型号本宪法不锁定，留给 plan 决策。
- 目标目录结构以 PRD 7.3 为基线，实现阶段可微调但 MUST 保持分层清晰。

## 合规与安全边界
- 不得将真实企业日志、个人敏感信息或生产密钥放入公开模型请求；示例 IP 使用文档保留地址（如 203.0.113.x）或模拟内网地址。
- 模拟数据 MUST 使用虚构的用户、资产、日志内容；公开数据若采用 MUST 注明来源。
- 本 MVP 不接入真实防火墙/EDR/IDS/SIEM，不执行任何真实安全动作。

## 开发工作流与质量门禁
- 开发 MUST 遵循 Spec Kit 四阶段：specify → plan → tasks → implement，每阶段一次提交。
- 每次实现提交 MUST 附带验证（语法/构建/冒烟），提交信息含对应任务编号（T0xx）。
- 实现偏离 spec / plan / contracts 时 MUST 回头改上游文档，并在提交信息中说明。
- 不提交未经验证的功能；达到 240 分钟时间上限即停止开发，保留当前成果并记录未完成项。

## Governance
- 本宪法优先于一切惯例；修改须在 Sync Impact Report 记录变更并说明理由。
- 复杂度必须被论证：任何引入超过「Streamlit + 标准库 + 一个 HTTP 客户端」的方案，必须在 plan 中给出 Rationale，否则视为过度设计。
- plan 阶段的 Constitution Check MUST 逐条核对本文档，通过或标注 N/A 并说明原因。

**Version**: 1.1.0 | **Ratified**: 2026-12-01 | **Last Amended**: 2026-12-01
