---

description: "Task list for AlertCopilot 002 P1 增强 + 重复告警聚合压缩"

---

# Tasks: 002 P1 增强能力 + 重复告警聚合压缩

**Input**: `specs/002-enhancements/`（spec.md Approved / plan.md / research.md / data-model.md / contracts/×2 / quickstart.md）

**Prerequisites**: 001 已交付（main 分支，42 pytest + 8 e2e 全绿）；宪法 v1.1.0（002 范围经 Governance 修订批准）

**Organization**: Tasks grouped by plan.md 里程碑（M1–M5），每里程碑可独立实现与验证。

## Format: `[ID] [P?] [域] Description`

- **[P]**: 可并行（不同文件、无依赖）
- **[域]**: 归属功能域（grouping / export-history / app / e2e / polish）
- 描述含确切文件路径

---

## Phase 1: 聚合/过滤/统计纯函数（plan M1）

**Purpose**: 展示层派生核心——先聚合、再过滤、后统计（判定顺序即契约）

**依赖**: 001 的 `alerts.json` 数据契约（30 条 / 6 duplicate / duplicate_of 预埋）

### Tests first

- [x] T101 [P] [grouping] 单测：`tests/test_grouping.py` — `build_alert_groups` 分组正确性（主告警无重复不产组 / 单重复组 ALT-001←1 / 多重复组 ALT-002←2 / 全量样本 24 条目 = 20 普通 + 4 聚合），契约 §1 行为用例表逐条

### Implementation

- [x] T102 [grouping] 实现 `alertcopilot/services/grouping.py`：`build_alert_groups(alerts) -> (entries, groups, invalid_duplicate_refs)` 纯函数；引用缺失/自引用/指向 duplicate 按普通条目 + `invalid_duplicate_refs` 标记（FR-112）；返回 `groups: dict[master_id -> AlertGroup]` 供展开渲染

### Tests second

- [x] T103 [P] [grouping] 单测：`tests/test_grouping.py` — `apply_filter`（HIGH→3 / MEDIUM→13 / LOW→8 聚合后实测数字 / 聚合条目跟随 master.original_severity / all 全通过）+ `compute_summary`（初始 all→{24,3,24} / HIGH→{3,3,3} / 研判后 pending 联动 / 确认后不变），契约 §2/§3 行为用例表逐条

**Checkpoint**: 聚合/过滤/统计纯函数全绿（新增 ~20 用例）——展示层派生逻辑就绪 ✅

---

## Phase 2: 导出与研判历史纯函数（plan M2）

**Purpose**: 会话层能力——导出文件内容生成 + 历史快照追加/确认同步

**依赖**: Phase 1 无关（不同文件），可与 M1 并行实施；依赖 001 的 TriageResult 契约（8 字段）

### Tests first

- [x] T104 [P] [export-history] 单测：`tests/test_exports_history.py` — `build_export_json`（json.loads 成功 / 8 字段齐全 / ensure_ascii=False 中文不转义）+ `build_export_markdown`（8 字段名与值全含 / 列表字段逐项），契约 §1 用例表

### Implementation

- [x] T105 [export-history] 实现 `alertcopilot/services/exports.py`：`build_export_json(result)`（`json.dumps(result, ensure_ascii=False, indent=2)`）+ `build_export_markdown(result)`（手写 Markdown 分区：alert_id/disposition/risk_level/attack_type/summary/evidence/uncertainties/recommendations，列表字段逐项）

### Tests second

- [x] T106 [P] [export-history] 单测：`tests/test_exports_history.py` — `record_history_entry`（追加顺序 [A,B] / 重复研判追加不覆盖 H-1 / 快照字段完整含 confirmed=False）+ `set_history_confirmed`（匹配最新条目置 True H-2 / 无匹配条目幂等），契约 §2 用例表

### Implementation

- [x] T107 [export-history] 实现 `alertcopilot/services/history.py`：`record_history_entry(history, alert, result, triage_time) -> list`（追加快照：alert_id/alert_name/event_time/disposition/risk_level/attack_type/summary/confirmed=False/triage_time）+ `set_history_confirmed(history, alert_id) -> list`（最新条目置 True）；纯函数输入列表返回新列表

**Checkpoint**: 导出/历史纯函数全绿——文件内容与快照逻辑就绪 ✅

---

## Phase 3: app.py 接线（plan M3）

**Purpose**: 把派生逻辑接入 Streamlit 渲染管线；交互闭环（筛选/展开/导出/历史回跳）

**依赖**: Phase 1 + Phase 2 完成

### Implementation

- [x] T108 [app] `app.py` 新增会话键初始化：`severity_filter="all"` / `expanded_groups=set()` / `triage_history=[]`（data-model §4）
- [x] T109 [app] `app.py` 渲染管线：`build_alert_groups → apply_filter → compute_summary` 顺序接线；顶部统计三数字（st.metric：总数/高风险/待研判）+ 页脚「样本基线 30 条」说明（FR-102/103）
- [x] T110 [app] `app.py` 列表区：过滤后展示条目标识作 st.radio options；聚合条目显示「主告警名 · master_id · +N 重复」（FR-108）；点击选中主告警（复用 001 单选）
- [x] T111 [app] `app.py` 聚合展开：聚合条目「展开/折叠」按钮切换 `expanded_groups`（FR-109 rerun 持久）；展开渲染组内重复告警明细（alert_id/名称/时间/来源 IP/风险/状态）+ 每条「查看」入口切 `current_alert_id`（FR-110）；明细行不作单选 options（契约 §4）
- [x] T112 [app] `app.py` 导出入口：`states[id] ∈ {review, confirmed}` 且有 `triage_results[id]` 时渲染 `st.download_button`×2（JSON/MD，文件名 `{alert_id}-triage.json|md`）；否则不渲染（FR-104/105）
- [x] T113 [app] `app.py` 历史面板：只读列表渲染（告警 ID/名称/定性/风险/确认状态摘要列）；点击条目 `current_alert_id = entry.alert_id`，MUST NOT 调 transition（FR-106/107）；空历史显示空状态提示
- [x] T114 [app] `app.py` 状态钩子：`triage_success` 后 `record_history_entry` 写回 session_state；`confirm` 成功后 `set_history_confirmed` 写回（data-model §3 挂既有迁移）

**Checkpoint**: 五个能力全部可见可交互——手动过 VS-101~VS-105 ✅

---

## Phase 4: e2e 回归断言 + 冒烟（plan M4）

**Purpose**: 防回归——既有 8 项断言不重构，仅追加轻量断言

**依赖**: Phase 3 完成

### Implementation

- [x] T115 [e2e] 修改 `scripts/e2e/triage_e2e.cjs`：追加断言——顶部统计三数字可见（总数/高风险/待研判渲染成功）/ 聚合条目「+N 重复」标识存在 / 筛选器选项（HIGH/MEDIUM/LOW/all）存在；既有 8 项断言保持通过
- [x] T115b [e2e] `scripts/e2e/triage_e2e.cjs` 聚合展开链路浏览器自动化：展开 ALT-003 组 → 组内明细（ALT-028/029）可见 + 折叠按钮出现；点明细「查看」→ 详情区切换为该重复告警且零状态迁移；折叠 → 明细消失、详情区保持（FR-109/110，VS-105 场景 2/3；2026-12-01 补齐，主链路 18 项断言全绿）
- [x] T116 [polish] 冒烟：`streamlit run app.py` 启动无异常；按 quickstart VS-101~VS-106 逐条执行，验证记录表 ⏳ → ✅/❌；跑 `pytest` 全绿（总量 ≥50，SC-106）

**Checkpoint**: e2e 全绿 + 验证记录表回填 ✅

---

## Phase 5: 收尾（plan M5）

**Purpose**: 文档核对、README 更新、最终提交

**依赖**: Phase 4 完成

- [x] T117 [polish] 密钥扫描复查：`git grep -nE "AKID|LLM_API_KEY=.+"` 确认无泄漏
- [x] T118 [polish] `README.md` 更新：002 能力说明（筛选/统计/导出/历史/聚合）、运行说明、验证状态（42 → ≥50 单测 / 8 → 10+ e2e 断言）
- [x] T119 [polish] 文档核对：实现偏差对照 spec/plan/contracts 逐条核对，如有偏离回改上游文档并在提交信息说明（宪法「开发工作流」条）
- [x] T120 [polish] 合入 main：`git merge feat/enhancements-soc` + 收尾提交

**Checkpoint**: 002 全量交付——分支合入 main，README/验证记录齐备 ✅

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1（聚合/过滤/统计）**: 依赖 001 数据契约；无内部前置
- **Phase 2（导出/历史）**: 与 Phase 1 不同文件，可并行；依赖 001 TriageResult 契约
- **Phase 3（app 接线）**: 依赖 Phase 1 + Phase 2 完成（渲染管线消费两组纯函数）
- **Phase 4（e2e + 冒烟）**: 依赖 Phase 3
- **Phase 5（收尾）**: 依赖全部

### 并行机会

- Phase 1 与 Phase 2 完全并行（grouping.py vs exports.py/history.py，不同文件不同测试文件）
- 各 Phase 内测试任务（T101/T103/T104/T106）先行编写，实现后立即跑

---

## Implementation Strategy

### 增量交付原则

1. Phase 1 → 派生逻辑纯函数全绿（可独立验证：pytest test_grouping.py）
2. Phase 2 → 导出/历史纯函数全绿（可独立验证：pytest test_exports_history.py）
3. Phase 3 → 全部能力接线可见（手动 VS-101~VS-105）
4. Phase 4 → e2e + 冒烟 + 验证记录回填
5. Phase 5 → README/核对/合入 main

### 提交纪律

- 每 Phase 一次提交，信息形如 `feat(<域>): <内容>（T0xx-T0yy）`（001 惯例）
- 实现偏差必须回改上游文档并在提交信息说明

---

## Notes

- 时间预算：本阶段为文档驱动实现，预计与 001 同类规模（240 分钟预算按 Phase 分配：M1+M2 并行 ~60min / M3 ~90min / M4 ~45min / M5 ~45min）
- 统计口径与聚合规则以 contracts 行为用例表为准（实测数字写死），实现偏离即测试失败
- e2e 仅追加断言不重构（R-108）；断言只针对静态可见元素，不依赖模型输出值
