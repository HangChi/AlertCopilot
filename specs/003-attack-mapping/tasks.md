---

description: "Task list for AlertCopilot 003 MITRE ATT&CK 技术映射"

---

# Tasks: 003 MITRE ATT&CK 技术映射

**Input**: `specs/003-attack-mapping/`（spec.md Approved / research.md R-301~308 / data-model.md / contracts/×2 / quickstart.md）

**Prerequisites**: 001 + 002 已交付（main 分支，96 pytest + e2e 全绿）；宪法 v1.1.0（003 范围经 Governance 修订批准）

**Organization**: Tasks grouped by plan.md 里程碑（M1–M5），每里程碑可独立实现与验证。

## Format: `[ID] [P?] [域] Description`

- **[P]**: 可并行（不同文件、无依赖）
- **[域]**: 归属功能域（attack-map / provider / app / e2e / polish）
- 描述含确切文件路径

---

## Phase 1: ATT&CK 目录与规范化纯函数（plan M1）

**Purpose**: 目录查询（by_id / suggest_for）+ 规范化（normalize_techniques）——AI 链路的映射基础

**依赖**: 001 的 TriageResult 契约（8 必填字段）；无内部前置

### Tests first

- [x] T301 [P] [attack-map] 单测：`tests/test_attack_map.py` — `by_id` 精确命中（T1110.001）/ 大小写漂移（t1110→T1110）/ 格式漂移（T1110.1→T1110.001）/ 未知 ID（T9999→None）/ 空输入（""→None），契约 attack-map-normalize.md §1.1 用例表逐条
- [x] T302 [P] [attack-map] 单测：`tests/test_attack_map.py` — `suggest_for` 场景推荐（ssh_bruteforce→≥1 / normal_login→[] / duplicate→[] / 未知场景→[]），契约 §1.2 用例表逐条
- [x] T303 [P] [attack-map] 单测：`tests/test_attack_map.py` — `normalize_techniques` 行为用例表全量：缺失/None→[]、空数组→[]、非数组→[]、元素非 dict→丢弃、缺字段→丢弃、ID 漂移→规范化保留、未知 ID→过滤、confidence 非法→丢弃、confidence 缺失→medium 兜底、description 缺失→目录补全、全非法→[]（FR-301/302/305，R-301/R-305）
- [x] T304 [attack-map] 单测：`tests/test_attack_map.py` — 目录完整性：technique_id 唯一且匹配 `^T\d{4}(\.\d{3})?$`、每条含 tactic/name/description/url（A-1/A-2，SC-303）

### Implementation

- [x] T305 [attack-map] 实现 `alertcopilot/services/attack_map.py`：内置精简 ATT&CK 目录（静态数据：T1110/T1110.001/T1078/T1078.001/T1078.004/T1046 等，含 ID/战术/名称/中文描述/官方链接）+ `by_id(technique_id) -> AttackTechnique | None`（入参先规范化）+ `suggest_for(scenario) -> list[AttackTechnique]`（纯函数、无异常抛出，R-308）+ `normalize_techniques(raw) -> list[AttackMapping]`（纯函数、确定性，R-305）+ ID 规范化辅助函数（大小写/补零）

**Checkpoint**: 目录与规范化纯函数全绿（新增 ~15 用例）——映射基础就绪 ✅

---

## Phase 2: Mock/Real 映射接线（plan M2）

**Purpose**: 两模式输出同结构的 `attack_techniques`（R-303，宪法 III）

**依赖**: Phase 1 完成

### Tests first

- [x] T306 [P] [provider] 单测：`tests/test_ai_provider.py` — MockProvider 按场景固定生成映射：ssh_bruteforce→[T1110(high), T1110.001(high)] / anomalous_login→[T1078(medium), T1078.001(medium)] / port_scan→[T1046(medium)] / normal_login→[] / duplicate→[]（SC-301，契约 §3 用例表）
- [x] T307 [P] [provider] 单测：`tests/test_ai_provider.py` — RealProvider 规范化路径：模型输出含大小写漂移/未知 ID/非法 confidence 时，`normalize_techniques` 过滤后结果正确（部分映射保留，FR-305）；模型未输出该字段→结果无字段（按未映射，FR-302）

### Implementation

- [x] T308 [provider] 修改 `alertcopilot/services/ai_provider.py`：MockProvider 各场景返回 dict 增补 `attack_techniques` 键（按契约 §3 固定映射；normal_login/duplicate 为空数组）；`inject_invalid` 路径不返回该字段（校验失败路径不变，FR-006）
- [x] T309 [provider] 修改 `alertcopilot/services/ai_provider.py`：RealProvider 输出后经 `normalize_techniques` 规范化再返回（import 自 attack_map.py）；规范化结果写入 result dict（含该字段时）

**Checkpoint**: 两模式映射输出全绿——AI 链路增强就绪 ✅

---

## Phase 3: app.py 渲染接线（plan M3）

**Purpose**: 结果区映射卡片 + 占位说明 + 展开说明（FR-306/307）；导出/历史携带字段（FR-308）

**依赖**: Phase 1 + Phase 2 完成

### Implementation

- [x] T310 [app] `app.py` 结果区：`result.get("attack_techniques") or []` 读取；非空→渲染映射卡片（st.markdown 技术 ID 徽章 + 战术 + 名称 + 置信度，st.expander 展开中文说明与官方链接，R-306）；空→按场景显示占位（normal_login→良性说明 / duplicate→重复告警说明 / 其他→未匹配占位，FR-307）
- [x] T311 [app] `app.py` 历史面板：历史条目快照携带 `attack_techniques`（record_history_entry 从结果 dict 复制，无则空数组）；条目可显示映射摘要（可选，FR-308）
- [x] T312 [app] `app.py` 导出：`build_export_markdown` 新增「ATT&CK 技术映射」分区（有映射逐项列出 / 无映射占位）；JSON 自动携带字段（002 同字段同值延续，无需额外代码，核对 exports.py 无字段剥离）
- [x] T313 [polish] 修改 `alertcopilot/services/exports.py`：`build_export_markdown` 增补 ATT&CK 分区；`build_export_json` 确认无字段剥离（R-307 兼容旧结果）

**Checkpoint**: 映射能力全部可见可交互——手动过 VS-301~VS-305 ✅

---

## Phase 4: e2e 回归断言 + 冒烟（plan M4）

**Purpose**: 防回归——映射卡片不破坏既有 DOM 断言（SC-305）

**依赖**: Phase 3 完成

### Implementation

- [x] T314 [e2e] 修改 `scripts/e2e/triage_e2e.cjs`：追加轻量断言——结果区映射卡片可见（技术 ID 徽章存在）/ 良性场景占位说明可见（如适用）；既有断言保持通过（SC-305）
- [x] T315 [polish] 冒烟：`streamlit run app.py` 启动无异常；按 quickstart VS-301~VS-306 逐条执行，验证记录表 ⏳ → ✅/❌；跑 `pytest` 全绿（总量 ≥96，SC-305）

**Checkpoint**: e2e 全绿 + 验证记录表回填 ✅

---

## Phase 5: 收尾（plan M5）

**Purpose**: 文档核对、README 更新、最终提交

**依赖**: Phase 4 完成

- [x] T316 [polish] 密钥扫描复查：`git grep -nE "AKID|LLM_API_KEY=.+"` 确认无泄漏
- [x] T317 [polish] `README.md` 更新：003 能力说明（ATT&CK 映射）、运行说明、验证状态（96 → ≥96 单测）
- [x] T318 [polish] 文档核对：实现偏差对照 spec/plan/contracts 逐条核对，如有偏离回改上游文档并在提交信息说明（宪法「开发工作流」条）
- [x] T319 [polish] 合入 main：`git merge feat/003-attack-mapping` + 收尾提交

**Checkpoint**: 003 全量交付——分支合入 main，README/验证记录齐备 ✅

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1（目录/规范化）**: 依赖 001 TriageResult 契约；无内部前置
- **Phase 2（Mock/Real 接线）**: 依赖 Phase 1（规范化函数）
- **Phase 3（app 接线）**: 依赖 Phase 1 + Phase 2（渲染消费规范化结果）
- **Phase 4（e2e + 冒烟）**: 依赖 Phase 3
- **Phase 5（收尾）**: 依赖全部

### 并行机会

- Phase 1 内测试任务（T301/T302/T303/T304）可并行编写（同一文件分节）
- T310~T312（app 渲染）与 T313（exports.py）可并行（不同文件）

---

## Implementation Strategy

### 增量交付原则

1. Phase 1 → 目录/规范化纯函数全绿（可独立验证：pytest test_attack_map.py）
2. Phase 2 → Mock/Real 映射输出全绿（pytest test_ai_provider.py）
3. Phase 3 → 映射展示/导出/历史可见（手动 VS-301~VS-305）
4. Phase 4 → e2e + 冒烟 + 验证记录回填
5. Phase 5 → README/核对/合入 main

### 提交纪律

- 每 Phase 一次提交，信息形如 `feat(<域>): <内容>（T0xx-T0yy）`（001/002 惯例）
- 实现偏差必须回改上游文档并在提交信息说明

---

## Notes

- 时间预算：本阶段为文档驱动实现，预计与 002 同类规模（240 分钟预算按 Phase 分配：
  M1 ~60min / M2 ~45min / M3 ~75min / M4 ~30min / M5 ~30min）
- 契约行为用例表为准（映射锚点写死：T1110/T1078/T1046 等），实现偏离即测试失败
- e2e 仅追加断言不重构；断言针对静态可见元素（技术 ID 徽章文本、占位说明），不依赖模型输出值
- 宪法 III：Mock 与 Real 结构一致但来源标注区分（模拟研判 vs 真实模型），映射卡片不改变该标注

---

## 实现记录（2026-12-01，T318 文档核对回改）

**交付结果**：19 个任务全部完成；pytest 96 → **184 passed**（新增 88：attack_map 63 / ai_provider 10 /
exports+history 7 / AppTest 冒烟 3 / 既有用例字段断言更新 5）；playwright e2e 18 → **19 主链路**
（+MOCK 链路 22 / +INJECT 链路 25）。

**实现期发现并增补（原任务清单未列，属文档缺口，已回改上游）**：

| 编号 | 事项 | 依据 |
|---|---|---|
| T320 | **修改 `prompts/triage_prompt.txt`**：Schema 增补 `attack_techniques`（可选数组）+ 要求 5「仅在明确对应时输出 0~3 条、良性输出空数组、不得编造 ID」 | spec Edge Case 已写明「真实模式模型未按 **Prompt 输出（忽略映射指令）**」——原 tasks 缺该步；未改 prompt 时真实模型不输出该字段，US1 真实模式永远无映射（实测 `.env` real 模式已验证：改 prompt 后 ALT-003 → `T1110.001` / Credential Access / high） |
| T321 | **修复 002 遗留渲染缺陷**：`app.py` 列表状态行含 `<span>` 着色但 `st.markdown` 缺 `unsafe_allow_html=True`，标签按字面文本显示 | 003 冒烟截图（T315）发现；e2e「状态 已确认」断言回归通过 |

**实现细节与契约的对应说明**：

1. **`_mock_attack_techniques(scenario)`**（ai_provider.py 私有辅助，非契约公共 API）：Mock 经
   `suggest_for` 取目录条目再补 `confidence`（ssh=high / anomalous_login=medium / port_scan=medium），
   满足契约 §3 「Mock 固定生成、不发网络请求」。
2. **Mock `raw_log` 缺失路径返回 `attack_techniques: []`**：证据不足（insufficient_evidence）不硬映射，
   与 spec Edge Case「不伪装成功」一致；契约 §3 用例表未覆盖该路径，已回改 contracts §3 补注。
3. **`confidence` 大小写容错**：`_normalize_confidence` 先 `strip().lower()`，故模型输出 `HIGH` 规范化为 `high`
   （视为格式漂移而非非法值）；`high/medium/low` 之外的取值仍丢弃该条。已回改 contracts §2.1 补注。
4. **历史快照 `attack_techniques`**：逐条 `dict()` 复制（非直接引用），保证历史条目与结果 dict 无共享可变引用
   （H-3 只读）；已回改 contracts §3.1 表述。
5. **历史面板 UI**：T311 的「显示映射摘要」按契约 §3.2「可选」处理——**不展示**（避免 label 过长），
   但历史数据本身 MUST 携带字段（已满足，AppTest 断言覆盖）。
6. **e2e 断言策略**：主链路只断言「ATT&CK 技术映射」分区标题恒在（真实模型输出值不稳定）；
   技术 ID 徽章断言放在可选 MOCK 链路（固定映射，稳定可断言）。
