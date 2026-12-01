# Implementation Plan: SOC 告警 AI 智能研判（AlertCopilot MVP）

**Branch**: `feat/soc-alert-triage` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/001-soc-alert-triage/spec.md`

## 文档目录约定

- `specs/NNN-<name>/`：Spec Kit 特性文档（spec/plan/research/data-model/contracts/tasks/quickstart/checklists）——**工作流约定路径**，`specify` 工具链依赖，必须保留。
- `docs/`：项目必需文档（PRD 等原始输入），与特性工作流解耦。

## Summary

构建 AlertCopilot MVP：面向 SOC 分析师的 AI 安全告警智能研判助手。核心闭环为「告警选择 → 详情查看 → AI 研判 → 人工确认」，AI 输出结构化、可复核的研判结果（风险等级/行为定性/攻击类型/结论/证据/信息缺口/建议），证据与推断分离，最终由分析师确认。技术路线按 PRD 基线：Python + Streamlit + 本地 JSON 模拟数据 + 可切换的 AI 适配层（真实 API / 明确标注的 Mock），全程控制在 240 分钟预算内，P0 优先。

## Technical Context

**Language/Version**: Python 3.12+（本机 3.13.12 可用）

**Primary Dependencies**: Streamlit（界面）、标准库 urllib.request（AI API 调用，零额外依赖）、pytest（测试）。不引入数据库/ORM/向量库。

**Storage**: 本地文件 `data/alerts.json`（模拟告警）+ Streamlit `session_state`（会话内研判状态与结果）。无数据库。

**Testing**: pytest 轻量单测（数据加载、结果校验器、状态机流转、AI 适配层 Mock）。

**Target Platform**: 本机本地运行（`streamlit run`），浏览器访问。

**Project Type**: 交互式单页 Web 应用（Streamlit）

**Performance Goals**: 单条研判从触发到结果展示 ≤ 15 秒（含模型网络耗时）；页面操作无可见卡顿。

**Constraints**: 主要操作路径 ≤ 4 步；研判期间禁止重复触发；模型失败/超时/非法输出必须可感知可重试；全部时间预算 240 分钟。

**Scale/Scope**: 20–30 条模拟告警、单用户本地演示；不实现多用户/并发/鉴权。

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| # | 宪法条目 | 结论 | 说明 |
|---|----------|------|------|
| I | 最小闭环优先 | ✅ 通过 | plan 仅覆盖四步闭环；非目标已在 spec Assumptions/Edge Cases 显式排除；P1 功能（统计/筛选/导出）明确标记为时间富余才做 |
| II | AI 可复核 | ✅ 通过 | AI 输出 JSON schema + 后端校验后才渲染（contracts/triage-result-schema）；证据/推断/缺口分区；insufficient_evidence/UNKNOWN 强制；人工确认入口必有 |
| III | 真实与模拟明确区分 | ✅ 通过 | 界面标注「模拟数据」与「模拟研判」；API Key 走环境变量（.env 已 gitignore）；交付说明据实填写 |
| IV | 演示稳定性 | ✅ 通过 | 样本覆盖四类场景（20–30 条）；错误提示 + 重试入口；操作路径 ≤ 4 步 |
| 技术栈约束 | 分层架构 + AI 适配层接口化 | ✅ 通过 | 展示/业务/AI 适配/数据四层；AIProvider 抽象（RealProvider + MockProvider 可切换）；供应商不锁定 |
| 合规与安全边界 | 不接真实设备/不执行真实动作/模拟数据虚构 | ✅ 通过 | 无真实网络采集、无封禁动作；IP 用文档保留地址或模拟内网地址 |
| 质量门禁 | 四阶段 + 每阶段一次提交 + 提交带验证 | ✅ 通过 | specify 已提交；plan 完成后提交；tasks/implement 同样执行 |

## Project Structure

### Documentation (this feature)

```text
specs/001-soc-alert-triage/
├── plan.md              # 本文件
├── research.md          # 技术决策（Phase 0）
├── data-model.md        # 实体/状态机/映射（Phase 1）
├── quickstart.md        # 验证场景 + 验证记录（Phase 1）
├── contracts/
│   ├── alerts-data.md        # alerts.json 数据契约
│   └── ai-provider.md        # AI 适配层接口 + 研判结果 schema
└── tasks.md             # 实现任务分解（/speckit-tasks 产出，本阶段后创建）
```

### Source Code (repository root)

```text
alertcopilot/
├── app.py                       # Streamlit 入口：列表/详情/研判/确认四区域
├── services/
│   ├── alert_service.py         # 告警加载、字段校验、状态管理
│   ├── ai_service.py            # AIProvider 编排：Prompt 组装、调用、解析
│   └── ai_provider.py           # AIProvider 抽象 + RealProvider + MockProvider
├── prompts/
│   └── triage_prompt.txt        # 研判 System Prompt
├── data/
│   └── alerts.json              # 模拟告警（由脚本生成，可提交）
├── scripts/
│   └── generate_alerts.py       # 模拟数据生成脚本（含生成规则说明）
├── tests/
│   ├── test_alert_service.py    # 数据加载与状态机
│   ├── test_result_validator.py # TriageResult 校验器
│   └── test_ai_provider.py      # MockProvider / 解析失败路径
├── requirements.txt             # streamlit / pytest
├── .env.example                 # 环境变量示例（不含真实密钥）
└── README.md                    # 启动方式 / 数据说明 / AI 工具记录 / 时间投入
```

**Structure Decision**: 采用单目录应用布局，按 PRD 7.3 基线微调：新增 `ai_provider.py`（AI 适配层独立文件，兑现宪法「接口化」要求）、`scripts/generate_alerts.py`（数据生成脚本，满足「说明生成方式」）、`tests/`（轻量单测）。`alerts.json` 作为生成产物**提交入库**（固定样本保证演示稳定），生成脚本保留以便复现。

## 实现与验证状态（2026-12-01 追加）

> 本小节记录 plan 定稿后的实际落地状态，供追溯，不改动原决策。

- **实现**：22 个任务（tasks.md）已全部完成；`feat/soc-alert-triage` 分支 10 次提交，工作区 clean。
- **验证**：42 个 pytest 单测全绿；playwright 浏览器 e2e 8/8 全绿（VS-02/03/04 真实模型链路，含加载态、分区结果、无「模拟研判」标注、确认后列表状态同步）。
- **真实模型**：已接入 OpenAI 兼容端点（`LLM_BASE_URL` + `LLM_API_KEY` + `LLM_MODEL`，标准库 urllib 实现）；实测 ssh_bruteforce → suspicious/HIGH·MEDIUM、normal_login → benign_likely/LOW、anomalous_login/port_scan → suspicious/MEDIUM，证据/缺口/建议分区丰富；未配置密钥时回落 Mock 并标注「模拟研判」。
- **延迟指标**：单条研判实测约 10s（模型网络耗时，预算 ≤15s 达标）；详见 README「真实模型接入」与 quickstart.md 验证记录。

## Complexity Tracking

> 宪法检查无违规项，无需复杂度论证。

| Violation | Why Needed | Simpler Alternative Rejected Because |
|-----------|------------|-------------------------------------|
| 无 | — | — |
