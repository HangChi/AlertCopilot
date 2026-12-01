---

description: "Task list for AlertCopilot MVP implementation"

---

# Tasks: SOC 告警 AI 智能研判（AlertCopilot MVP）

**Input**: Design documents from `specs/001-soc-alert-triage/`

**Prerequisites**: plan.md（required）、spec.md（required）、research.md、data-model.md、contracts/

**Organization**: Tasks grouped by user story（US1–US5），每故事可独立实现与验证。

## Format: `[ID] [P?] [Story] Description`

- **[P]**: 可并行（不同文件、无依赖）
- **[Story]**: 归属用户故事（US1–US5）
- 描述含确切文件路径

---

## Phase 1: Setup（共享基础设施）

**Purpose**: 项目初始化与基础结构

- [x] T001 按 plan.md Project Structure 创建目录骨架：`alertcopilot/{services,prompts,data}`、`scripts/`、`tests/`
- [x] T002 写 `requirements.txt`（streamlit、pytest）
- [x] T003 写 `.env.example`（LLM_API_KEY / LLM_BASE_URL / LLM_MODEL / LLM_TIMEOUT_SECONDS / AI_PROVIDER，不含真实密钥）

---

## Phase 2: Foundational（阻塞性前置）

**Purpose**: 任何用户故事开始前必须完成的核心基础设施

**⚠️ CRITICAL**: 本阶段未完成前不得开始任何用户故事

- [x] T004 [P] 实现 `scripts/generate_alerts.py`：生成 30 条模拟告警（四类场景分布见 contracts/alerts-data.md §样本分布），写入 `alertcopilot/data/alerts.json`
- [x] T005 [P] 运行 T004 生成数据，确认 30 条、alert_id 唯一、字段契约校验通过
- [x] T006 实现 `alertcopilot/services/alert_service.py`：`load_alerts()`（文件缺失/损坏 → AlertDataError）、`validate_alert()`（I-1/I-2/I-4）、状态机 `transition(current, action)`（data-model §3 合法迁移表）
- [x] T007 实现 `alertcopilot/services/ai_provider.py`：`AIProvider` Protocol、`RealProvider`（urllib POST OpenAI 兼容接口、超时 30s、三类错误分类）、`MockProvider`（按 scenario/context 生成差异化结果，contracts/ai-provider.md §4）、`validate_triage_result()`（严格枚举校验）、`create_provider()` 工厂
- [x] T008 写 `alertcopilot/prompts/triage_prompt.txt`（PRD 5.5 System Prompt 模板，含「仅依据输入、区分证据/推断/缺口、JSON only」要求）

**Checkpoint**: 数据可加载、状态机可流转、AIProvider 可切换、结果可校验 —— 基础就绪，可开始用户故事

---

## Phase 3: User Story 1 - 浏览并选择告警（Priority: P1）🎯 MVP

**Goal**: 告警列表 + 详情切换，无数据串位

**Independent Test**: 打开页面看到 ≥5 条告警，逐条点击详情正确切换

### Tests for US1（PRD/质量门禁要求测试）

- [x] T009 [P] [US1] 单测：`tests/test_alert_service.py` — `load_alerts()` 正常加载、文件缺失/损坏抛 AlertDataError、alert_id 唯一性断言

### Implementation for US1

- [x] T010 [US1] 写 `alertcopilot/app.py` 骨架：顶部「模拟数据」标注、告警列表区（名称/ID/来源 IP/风险等级/状态徽标）、详情区渲染选中告警全部字段、日志过长截断展示
- [x] T011 [US1] 初始化 session_state（alerts_state / triage_results / current_alert_id / ai_error / provider_mode），点击告警更新 current_alert_id

**Checkpoint**: US1 独立可用 —— 列表浏览 + 详情切换 ✅

---

## Phase 4: User Story 2 - 触发 AI 研判并查看结构化结果（Priority: P1）

**Goal**: 选中告警 → 加载态 → 分区展示结构化结果

**Independent Test**: 选中告警触发研判，得到分区结果与加载态；未选中不可触发

### Tests for US2

- [x] T012 [P] [US2] 单测：`tests/test_ai_provider.py` — `validate_triage_result` 正常通过/缺字段失败/枚举非法失败；MockProvider 对四类 scenario 输出差异可见

### Implementation for US2

- [x] T013 [US2] 实现 `alertcopilot/services/ai_service.py`：`run_triage(alert)` — 组装 Prompt → `provider.triage()` → `validate_triage_result()` → 返回结果或抛分类错误
- [x] T014 [US2] `app.py` 研判区：「开始 AI 研判」按钮（未选中禁用）、加载态（研判期间防重复触发，FR-004）、调用 `run_triage`、成功后渲染分区结果（风险/定性/攻击类型/结论/证据/缺口/建议，证据与推断分离）

**Checkpoint**: US1 + US2 独立可用 —— 研判闭环前半程 ✅

---

## Phase 5: User Story 3 - 人工确认完成最小闭环（Priority: P1）

**Goal**: 确认后状态变「已确认」，幂等

**Independent Test**: 已研判告警点确认 → 状态变化；重复点无副作用

### Tests for US3

- [x] T015 [P] [US3] 单测：`tests/test_alert_service.py` — 状态机 `transition` 合法流转（pending→analyzing→review→confirmed）与非法流转（pending→confirmed 拒绝）

### Implementation for US3

- [x] T016 [US3] `app.py` 人工确认区：「确认研判」按钮（仅 review 状态可用）、确认后 alerts_state[alert_id]=confirmed、重复点击幂等（FR-007）

**Checkpoint**: US1–US3 全闭环可用 —— 选择 → 详情 → 研判 → 确认 ✅（核心 MVP 达成）

---

## Phase 6: User Story 4 - 失败可感知、可重试（Priority: P1）

**Goal**: 配置缺失/网络/解析失败均可感知，不伪装成功，可重试

**Independent Test**: 无配置/断网/非法返回三种情形均给出错误提示且不展示伪造结果

### Tests for US4

- [x] T017 [P] [US4] 单测：`tests/test_ai_provider.py` — RealProvider 配置缺失抛配置类 AIError；解析非法 JSON 抛 AIValidationError

### Implementation for US4

- [x] T018 [US4] `app.py` 错误区：三类错误提示文案（contracts/ai-provider.md §6）、失败状态 failed、重试入口（重新发起 → analyzing）

**Checkpoint**: US1–US4 可用 —— 健壮性保障完成 ✅

---

## Phase 7: User Story 5 - 差异化场景演示（Priority: P2）

**Goal**: 可疑 vs 正常/证据不足的输出差异明显

**Independent Test**: 对 normal_login 与缺 raw_log 告警研判，结果倾向与缺口表述与高危告警明显不同

### Implementation for US5

- [x] T019 [P] [US5] MockProvider 差异规则补全（contracts §4 全场景覆盖），确认 normal_login → benign_likely/LOW、缺 raw_log → insufficient_evidence/UNKNOWN

**Checkpoint**: US1–US5 全部可用 —— 差异化演示就绪 ✅

---

## Phase 8: Polish & Cross-Cutting Concerns

**Purpose**: 影响多故事的整体收尾

- [x] T020 写 `README.md`：启动方式、技术栈、数据来源/生成方式、AI 开发工具实际使用记录、时间投入与未完成项（模板占位，实现阶段据实填写）
- [x] T021 按 `quickstart.md` 逐条执行 VS-01~VS-07，验证记录表由 ⏳ 改为 ✅/❌，跑 `pytest` 全绿
- [x] T022 密钥扫描复查：`git grep -nE "AKID|LLM_API_KEY=.+"`，确认无泄漏；最终提交

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup（Phase 1）**: 无依赖，可立即开始
- **Foundational（Phase 2）**: 依赖 Setup —— 阻塞所有用户故事
- **用户故事（Phase 3+）**: 依赖 Foundational 完成
  - US1 → US2 → US3 有先后依赖（界面骨架 → 研判区 → 确认区，同文件 app.py 顺序扩展）
  - US4 依赖 US2（错误处理在研判路径上）
  - US5 依赖 US2/US4（差异化在 MockProvider/研判结果上）
- **Polish（最后）**: 依赖所有故事完成

### 并行机会

- T004/T005 与 T006/T007 可并行（生成脚本 vs 服务模块，不同文件）
- 各故事测试任务（T009/T012/T015/T017）可在对应实现前先行编写

---

## Implementation Strategy

### MVP First（US1 单独交付）

1. Phase 1 + Phase 2 → Foundation ready
2. Phase 3（US1）→ 列表/详情可演示
3. Phase 4（US2）→ 研判闭环前半程
4. Phase 5（US3）→ **核心 MVP 闭环达成，可停下验证**
5. Phase 6–7（US4/5）→ 健壮性 + 差异化
6. Phase 8 → 收尾（README/验证/提交）

### 增量交付原则

- 每个用户故事结束检查点可独立验证（quickstart.md 对应 VS）
- 不堆积未验证代码；每故事完成后跑 pytest + 冒烟

---

## Notes

- 实现阶段若偏离 spec/plan/contracts，必须回头改上游文档并在提交信息说明
- 每 Phase 一次提交，信息形如 `feat(<域>): <内容>（T0xx-T0yy）`
- 240 分钟时间预算：优先保证 US1–US4（P1）；US5 与 Phase 8 按剩余时间取舍

---

## 完成状态（2026-12-01）

全部 22 个任务已实现并通过验证（42 单测 + playwright e2e 8/8 全绿 + 真实模型接入验证）。
对应提交（分支 `feat/soc-alert-triage`）：

| 提交 | 内容 | 覆盖任务 |
|---|---|---|
| `d83781d` | feat(setup)：目录骨架 + requirements.txt + .env.example | T001-T003 |
| `89f29ea` | feat(foundational)：generate_alerts.py + alerts.json + alert_service.py + ai_provider.py + triage_prompt.txt | T004-T008 |
| `ee4b2d6` | feat(ui)：app.py 核心闭环（浏览→研判→确认）+ ai_service.py + 单测 | T009-T016, T018 |
| `344a597` | docs(polish)：README + 验证记录（quickstart ✅）+ conftest.py + 密钥扫描 | T019-T022 |
| `638c9ca` | feat(ai)：真实模型接入 + System Prompt 传递修复 + 加载态/确认态渲染修复 | 增强 T007/T013/T014/T016 |
| `f7be369` | docs(polish)：README 更新（真实模型已验证，42 用例） | 增强 T020/T021 |

- 偏离记录：T007 原「超时 30s」实测端点响应 10s 级，RealProvider 默认超时仍为 30s（配置 `LLM_TIMEOUT_SECONDS` 可调）；
  实际实现为 `AIError` 三类分类（config/network/parse），`AIValidationError` 继承自 `AIError`（kind=parse），
  比 tasks 原描述的「三类错误分类」更细化，与 contracts/ai-provider.md §6 一致。
- 验证记录表：quickstart.md 已全部 ✅；VS-02/03/04 在真实模型模式下由浏览器 e2e 复验。
