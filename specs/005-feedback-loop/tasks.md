---

description: "Task list for AlertCopilot 005 人工反馈闭环"

---

# Tasks: 005 人工反馈闭环

**Input**: `specs/005-feedback-loop/`（spec.md Approved / research.md R-501~508 / data-model.md / contracts/×2 / quickstart.md）

**Prerequisites**: 001 + 002 已交付（main 分支，96 pytest + e2e 全绿）；003/004 六件套已完成但**尚未合入 main**（005 分支从 004 分支顺序拉取，交付时按 003→004→005 顺序合入）；宪法 v1.1.0

**Organization**: Tasks grouped by plan.md 里程碑（M1–M5），每里程碑可独立实现与验证。

## Format: `[ID] [P?] [域] Description`

- **[P]**: 可并行（不同文件、无依赖）
- **[域]**: 归属功能域（feedback / provider / app / e2e / polish）
- 描述含确切文件路径

---

## Phase 1: 反馈评估层纯函数（plan M1）

**Purpose**: `services/feedback.py` 四个纯函数——反馈记录 / 统计 / 建议生成 / Prompt 副本（FR-501~506 数据基础，R-501/R-502）

**依赖**: 001 的 Alert 契约 + TriageResult 契约（disposition/risk_level/summary）；002 的 history 追加式先例；无内部前置

### Tests first

- [x] T501 [P] [feedback] 单测：`tests/test_feedback.py` — `record_feedback` 行为用例表逐条（契约 feedback-record-stats.md §1）：追加记录（ALT-001 + useful，字段齐全含 AI 建议摘要快照）/ 追加顺序（[A, B] 反馈时间序）/ 幂等（同 alert_id + 同 triage_time 原样返回）/ 不同研判可各记（新 triage_time 追加第二条）/ 理由为空合法 / 非法类型抛 ValueError / 原列表不变（纯函数）
- [x] T502 [P] [feedback] 单测：`tests/test_feedback.py` — `summarize_feedback` 行为用例表逐条（契约 §2）：三类型混合（1/1/1 + triaged_count=5 → total=3、rate=0.6）/ 空记录全 0 / 零除 rate=0.0 / 脏数据跳过（非法 feedback_type 不计）/ 确定性（相同输入两次输出一致）
- [x] T503 [P] [feedback] 单测：`tests/test_feedback.py` — `generate_suggestions` 行为用例表逐条（契约 §3）：无反馈空列表 / 同场景误判 ≥2 生成专项建议（S-1，trigger 含场景与计数、based_on 指向记录）/ 无用 ≥2 生成格式精简建议 / 有用 ≥3 生成保持建议 / 混合未达阈值空列表 / 确定性
- [x] T504 [P] [feedback] 单测：`tests/test_feedback.py` — `apply_prompt_optimization` 行为用例表逐条（契约 §4）：空建议恒等返回 / 非空建议以 base_prompt 开头 + 末尾含优化区块 / **磁盘不受影响**（应用后读 `alertcopilot/prompts/triage_prompt.txt` 内容与调用前一致，F-8 单测断言）

### Implementation

- [x] T505 [feedback] 实现 `alertcopilot/services/feedback.py`：四个纯函数（R-501/R-502）：
  - `record_feedback(records, alert, result, triage_time, feedback_type, reason="") -> list[dict]`（F-1~F-3：追加式 / 幂等键 alert_id+triage_time / 非法类型 ValueError / 快照 disposition/risk_level/summary / 原列表不变）
  - `summarize_feedback(records, triaged_count) -> dict`（useful/useless/misjudged/total/feedback_rate；零除 → 0.0；脏数据跳过，R-504）
  - `generate_suggestions(summary, records) -> list[dict]`（四条规则：同场景误判 ≥2 专项建议 / 无用 ≥2 精简建议 / 有用 ≥3 保持建议 / 未达阈值不生成；suggestion_id=S-{n}；基于反馈记录的 scenario 字段聚合——**注意**：FeedbackRecord 需携带被反馈告警的 `scenario`（快照补充字段，data-model §1.1 表格外注记，实现时加入））
  - `apply_prompt_optimization(base_prompt, suggestions) -> str`（空 → 恒等；非空 → 末尾追加「## 会话级 Prompt 优化（演示）」区块）

**Checkpoint**: 反馈纯函数全绿（新增 ~16 用例）——评估层数据基础就绪 ✅

---

## Phase 2: app 接线——反馈入口 / 面板 / 统计 / 建议（plan M2）

**Purpose**: 界面可见——结果区反馈入口 + 反馈记录面板 + 反馈统计 + 优化建议面板（FR-501~505/507/508，R-505）

**依赖**: Phase 1 完成（消费四个纯函数）

### Implementation

- [x] T506 [app] `app.py` 会话键初始化：`feedback_records`（list，默认 []）+ `optimized_prompt`（默认 None）——旧会话兼容（无键按空处理，FR-507，R-504）
- [x] T507 [app] `app.py` 结果区反馈入口：渲染条件复用 002 导出出口判定（`states[id] ∈ {review, confirmed}` 且 `triage_results[id]` 存在，R-505）；三个按钮（有用/无用/误判）+ 理由输入框（≤200 字截断）；提交调 `record_feedback` 写回 `feedback_records`；同一研判已反馈 → 按钮态置「已反馈」（幂等可见化，US1-S4）
- [x] T508 [app] `app.py` 反馈记录面板：逐条渲染 `feedback_records`（alert_id / 类型徽标 / 理由 / 反馈时间 / AI 建议摘要截断）；空 → 空状态「暂无反馈记录」；脏数据宽松显示（R-504）
- [x] T509 [app] `app.py` 反馈统计：`summarize_feedback(records, triaged_count)` 实时派生并渲染（有用 N / 无用 N / 误判 N / 反馈率 N%）；triaged_count = 会话内 review/confirmed 且有结果的告警数（与反馈入口判定同源）；随新反馈即时更新（F-4）
- [x] T510 [app] `app.py` 优化建议面板：`generate_suggestions(summary, records)` 逐条渲染（suggestion_id / trigger / suggestion / based_on）+ 每条「应用」按钮；空 → 空状态「暂无反馈，尚无优化建议」；应用 → `apply_prompt_optimization(load_system_prompt(), suggestions)` 写 `optimized_prompt` 会话键 + 界面标注「会话级 Prompt 优化已应用（模拟，不影响磁盘模板）」（FR-506，宪法 III）

**Checkpoint**: 反馈闭环界面可见——手动过 VS-501~VS-504 ✅

---

## Phase 3: build_messages 消费 optimized_prompt（plan M3）

**Purpose**: 会话级 Prompt 副本真正生效（FR-506 后半，R-503）；导出/历史零变更核对（FR-508，R-507）

**依赖**: Phase 2 完成

### Tests first

- [x] T511 [P] [provider] 单测：`tests/test_ai_service.py` — `build_messages` 消费顺序：无 `optimized_prompt` → System Prompt = 磁盘模板（既有行为不变）；有 `optimized_prompt` → System Prompt = 副本（含优化区块）；重启（新调用无键）→ 恢复磁盘模板（F-9）

### Implementation

- [x] T512 [provider] 修改 `alertcopilot/services/ai_service.py`：`build_messages` 组装 System Prompt 时判定 `optimized_prompt` 会话键存在则用之，否则 `load_system_prompt()`（R-503）；`run_triage` 传入方式保持（optimized_prompt 由 app.py 作为可选参数传入或经注入——实现时按既有 build_messages 签名最小改动）
- [x] T513 [polish] 导出/历史核对：`exports.py` / `history.py` **零改动**（R-507：反馈独立于 TriageResult，不写入导出与历史）；跑既有 export/history 测试确认契约保持（FR-508）

**Checkpoint**: 会话级 Prompt 生效 + 导出/历史兼容——手动过 VS-504/VS-505 ✅

---

## Phase 4: e2e 回归断言 + 冒烟（plan M4）

**Purpose**: 防回归——反馈功能不破坏既有 DOM 断言（SC-506）

**依赖**: Phase 3 完成

### Implementation

- [x] T514 [e2e] 修改 `scripts/e2e/triage_e2e.cjs`：追加轻量断言——review 结果区反馈按钮「有用」文本可见 / 反馈记录面板空状态文本可见 / （如适用）建议面板空状态可见；既有断言保持通过（SC-506）
- [x] T515 [polish] 冒烟：`streamlit run app.py` 启动无异常；按 quickstart VS-501~VS-506 逐条执行，验证记录表 ⏳ → ✅/❌；跑 `pytest` 全绿（总量 ≥160，SC-506）

**Checkpoint**: e2e 全绿 + 验证记录表回填 ✅

---

## Phase 5: 收尾（plan M5）

**Purpose**: 文档核对、README 更新、按序合入 main

**依赖**: Phase 4 完成

- [x] T516 [polish] 密钥扫描复查：`git grep -nE "AKID|LLM_API_KEY=.+"` 确认无泄漏
- [x] T517 [polish] `README.md` 更新：005 能力说明（人工反馈闭环 / 反馈统计 / Prompt 优化建议 / 会话级应用）、运行说明、验证状态（114 → ≥160 单测）
- [x] T518 [polish] 文档核对：实现偏差对照 spec/research/contracts 逐条核对，如有偏离回改上游文档并在提交信息说明（宪法「开发工作流」条）
- [x] T519 [polish] 合入 main：先合 `feat/003-attack-mapping`（若未合），再 `feat/004-smart-grouping`，最后 `git merge feat/005-feedback-loop` + 收尾提交（003→004→005 顺序）

**Checkpoint**: 005 全量交付——分支按序合入 main，README/验证记录齐备 ✅

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1（反馈纯函数）**: 依赖 001 Alert/TriageResult 契约 + 002 history 先例；无内部前置
- **Phase 2（app 接线）**: 依赖 Phase 1（消费四个纯函数）
- **Phase 3（build_messages + 导出核对）**: 依赖 Phase 2（消费 optimized_prompt 键）
- **Phase 4（e2e + 冒烟）**: 依赖 Phase 3
- **Phase 5（收尾）**: 依赖全部

### 并行机会

- Phase 1 内 T501/T502/T503/T504 可并行编写（同一文件分节，但四个函数契约独立）
- Phase 2 内 T507/T508/T509/T510 可并行实现（同一 app.py 分区块，注意会话键共用）
- Phase 3 内 T511（ai_service 测试）/ T513（导出历史核对）可并行（不同文件）

---

## Implementation Strategy

### 增量交付原则

1. Phase 1 → 反馈纯函数全绿（pytest test_feedback.py）
2. Phase 2 → 反馈入口/面板/统计/建议界面可见（手动 VS-501~VS-504）
3. Phase 3 → 会话级 Prompt 生效 + 导出/历史兼容（手动 VS-504/VS-505）
4. Phase 4 → e2e + 冒烟 + 验证记录回填
5. Phase 5 → README/核对/按序合入 main

### 提交纪律

- 每 Phase 一次提交，信息形如 `feat(<域>): <内容>（T0xx-T0yy）`（001/002/003/004 惯例）
- 实现偏差必须回改上游文档并在提交信息说明

---

## Notes

- 时间预算：本阶段为轻量纯增量（PRD 12.3 第 5 项，预计约 1-1.5 小时）；按 Phase 分配：
  M1 ~25min / M2 ~30min / M3 ~15min / M4 ~10min / M5 ~10min
- 契约行为用例表为准（锚点写死：3 条反馈 1/1/1 → total=3、rate=0.6；同场景误判 ≥2 → S-1 专项建议；
  base_prompt + 非空建议 → 以 base_prompt 开头 + 末尾优化区块），实现偏离即测试失败
- **FeedbackRecord 需补充 `scenario` 快照字段**（data-model §1.1 表格外注记）：`generate_suggestions` 的
  「同场景误判」聚合依赖被反馈告警的场景；实现时在 `record_feedback` 快照中一并写入（spec FR-502 字段
  列表为最小集，scenario 为建议生成所需补充字段——实现阶段如与 data-model 有出入，按契约 §3 为准并
  在 T518 文档核对中回改 data-model 表格）
- e2e 仅追加断言不重构；断言针对静态可见元素（「有用」按钮文本、空状态文本），不依赖模型输出值
- 宪法 III：Mock 与 Real 反馈行为一致（R-508）；Prompt 优化应用标注「模拟」且磁盘 `triage_prompt.txt`
  不变（F-8，单测断言）
- 004 未合入 main：本阶段回归基线为 001+002（96 例）+ 004 新增（约 34）合计 114；004 的 `enrichment` 与
  003 的 `attack_techniques` 字段在 005 代码中**只读容忍**（宽松处理，不抛错）
- 反馈为展示层/评估层派生：MUST NOT 修改 alerts.json/状态机/研判结果/历史/统计口径（F-3，data-model §5）；
  `feedback_records` 与 `optimized_prompt` 键与既有会话键并存

---

## 实现记录（2026-12-01，T518 文档核对回改）

**交付结果**：19 个任务全部完成；pytest 244 → **281 passed**（新增 37：feedback 29 / ai_service 4 /
AppTest 冒烟 4）；playwright e2e 24 → **26 主链路**（+MOCK 链路 29）。

**实现期发现并修正（文档缺口/笔误，已回改上游）**：

| 编号 | 事项 | 依据 |
|---|---|---|
| — | **tasks 路径笔误**：原文写 `alertcopilot/services/triage_prompt.txt`，实际为 `alertcopilot/prompts/triage_prompt.txt`，已更正（T504/T513 相关描述） | 文件实际路径 |
| T520 | **FeedbackRecord 增补 `alert_name` 快照字段**（面板展示告警名） | 契约要求面板展示告警标识；`scenario` 按 T505 注记已补，`alert_name` 同类补充，已回改 data-model §1.1 + 契约 §1 |
| T521 | **`build_messages(alert, all_alerts=None, optimized_prompt=None)`**：副本由 app 传入而非 ai_service 读 session_state | `ai_service` 保持无状态（纯函数式）可测；契约 §5 的「会话键存在则用之」由 app 层读取后注入 |
| T522 | **新增「恢复默认 Prompt」按钮**：应用后可一键回退会话副本 | 契约要求「可回退（重启即恢复）」；会话内显式回退更符合演示体验，界面标注仍保持「模拟」 |

**实现细节与契约的对应说明**：

1. **`triaged_count` 定义**：`states[id] ∈ {review, confirmed}` 且 `triage_results[id]` 存在（与反馈入口
   判定同源，T509）；反馈率显示为百分比（`"{:.0%}"`）。
2. **已反馈态**：不渲染按钮、改为「已反馈：{类型}（{时间}）—— 同一研判重复提交不会重复记录。」提示
   （幂等可见化，US1-S4）；因按钮消失，浏览器端无法二次点击，幂等另有单测兜底。
3. **`feedback_time` 非确定性**：`record_feedback` 内部取 `datetime.now()`（契约要求「当前时间」），
   故其确定性由「原列表不变 + 幂等」保证；`summarize_feedback` / `generate_suggestions` 严格纯函数（F-4/F-5）。
4. **e2e 断言调整**：反馈记录空状态文案在**折叠的 expander 内**（`innerText` 不可见）→ 断言改为
   expander 标题「反馈记录（0 条）」+ 建议空状态「暂无反馈，尚无优化建议」。
5. **导出/历史零改动**（T513）：`exports.py` / `history.py` 本阶段**未修改**，既有 31 例导出/历史测试
   全绿，确认 FR-508（反馈不入交付物）与 R-507 成立。
