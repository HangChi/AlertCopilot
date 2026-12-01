---

description: "Task list for AlertCopilot 004 启发式相似度聚合 + 上下文丰富"

---

# Tasks: 004 启发式相似度聚合 + 上下文丰富

**Input**: `specs/004-smart-grouping/`（spec.md Approved / research.md R-401~408 / data-model.md / contracts/×2 / quickstart.md）

**Prerequisites**: 001 + 002 已交付（main 分支，96 pytest + e2e 全绿）；003 六件套已完成但**尚未合入 main**（004 分支从 003 分支顺序拉取，交付时按 003→004 顺序合入）；宪法 v1.1.0

**Organization**: Tasks grouped by plan.md 里程碑（M1–M5），每里程碑可独立实现与验证。

## Format: `[ID] [P?] [域] Description`

- **[P]**: 可并行（不同文件、无依赖）
- **[域]**: 归属功能域（smart-group / enrichment / provider / app / e2e / polish）
- 描述含确切文件路径

---

## Phase 1: 启发式聚合纯函数（plan M1）

**Purpose**: `build_smart_groups` 规则启发式聚合——智能组数据基础（FR-401/403，R-401）

**依赖**: 001 的 Alert 契约（source_ip/user_name/scenario/target_ip/timestamp/original_severity）；无内部前置

### Tests first

- [x] T401 [P] [smart-group] 单测：`tests/test_smart_grouping.py` — `build_smart_groups` 行为用例表逐条（契约 smart-grouping-enrichment.md §1）：同源同场景多目标（203.0.113.4+port_scan ALT-013/014/015→1 组，master=ALT-013，similar=[ALT-014,ALT-015]，reason 含「端口扫描」）/ 同源同场景 2 条（.17→ALT-007+ALT-010、.38→ALT-008+ALT-011 各 1 组）/ 良性场景排除（normal_login 8 条不聚合）/ 预埋互斥（ALT-026 duplicate 不进智能组）/ 时间窗边界（差 61 分钟不聚合）/ 不同场景（同源 ssh_bruteforce+port_scan 不聚合）/ 全量样本（3 组，coverage={grouped:7, considered:16}）
- [x] T402 [P] [smart-group] 单测：`tests/test_smart_grouping.py` — 不变量断言（data-model §1.1）：SG-1 master 场景为攻击类 / SG-2 组内场景一致 / SG-3 alert_id 至多出现一组（且不进入预埋组）/ SG-4 时间差 ≤ window_min / SG-5 group_kind=="heuristic" 恒成立

### Implementation

- [x] T403 [smart-group] 实现 `alertcopilot/services/smart_grouping.py`：`build_smart_groups(alerts, window_min=60) -> (smart_groups, coverage)` 纯函数（R-401/R-402/R-406）：considered = 攻击类场景（ssh_bruteforce/anomalous_login/port_scan）且无预埋 `duplicate_of` 标记；按 `(source_ip, scenario)` 分组 + 时间窗内聚合 + `target_ip`/`ports` 重叠度排序；master 选定（时间最早→并列取 original_severity 最高）；`similarity_reason` 模板「同源 IP {ip}，{window} 分钟内，{scenario 中文}」；`coverage = {"grouped": int, "considered": int}`

**Checkpoint**: 聚合纯函数全绿（新增 ~10 用例）——智能组数据基础就绪 ✅

---

## Phase 2: 上下文丰富纯函数（plan M2）

**Purpose**: `derive_enrichment` 三字段派生——AI 链路增强输入（FR-406，R-403/R-408）

**依赖**: Phase 1 完成（共享 alerts 读取路径，无函数级依赖）

### Tests first

- [x] T404 [P] [enrichment] 单测：`tests/test_enrichment.py` — `derive_enrichment` 行为用例表逐条（契约 §2）：资产重要（ALT-001→critical）/ 资产普通（ALT-018→normal）/ 未覆盖资产（10.0.0.99→normal+未配置标注）/ 威胁已知（203.0.113.4→known_bruteforce_src）/ 威胁未知（203.0.113.99→unknown）/ 历史行为（ALT-001 同源近 120 分钟 count>=1 且 note 含「2 次」）/ 确定性（相同输入两次输出一致）
- [x] T405 [P] [enrichment] 单测：`tests/test_enrichment.py` — 数据源静态表完整性（data-model §1.3，E-3）：`asset_importance_map` 覆盖 5 个资产（10.0.0.1~5）且取值 ∈ {critical, important, normal}；`threat_intel_map` 覆盖部分来源 IP；查询为纯函数不抛异常（未覆盖返回默认值）

### Implementation

- [x] T406 [enrichment] 实现 `alertcopilot/services/enrichment.py`：模块级静态常量 `asset_importance_map`（5 资产全覆盖）/ `threat_intel_map`（部分来源 IP）+ `derive_enrichment(alert, all_alerts) -> EnrichmentContext` 纯函数（E-1~E-4）：三字段恒存在（无数据占位：normal / {"count":0,...} / unknown）；`historical_activity` 实时统计同 source_ip（或同 user_name）近 120 分钟告警数，口径与智能聚合独立（E-4）

**Checkpoint**: 上下文派生全绿（新增 ~8 用例）——AI 链路增强输入就绪 ✅

---

## Phase 3: AI 链路 + app 接线（plan M3）

**Purpose**: enrichment 随 user message 喂 AI（FR-407/408）+ 智能组/上下文界面可见（FR-404/405/409）

**依赖**: Phase 1 + Phase 2 完成

### Tests first

- [x] T407 [P] [provider] 单测：`tests/test_ai_service.py` — `build_user_message(alert, all_alerts)` 输出含 `enrichment` 区块（三字段齐全，SC-403 单测断言）；纯函数签名变更对既有调用方透明（all_alerts 由调用方传入）

### Implementation

- [x] T408 [provider] 修改 `alertcopilot/services/ai_service.py`：`build_user_message` 告警 JSON 后追加 `enrichment` 区块（调用 `derive_enrichment(alert, all_alerts)`，R-404）；`build_messages`/`run_triage` 传 `all_alerts`；Prompt 同步说明如何使用三类上下文（FR-407）
- [x] T409 [provider] 修改 `alertcopilot/services/ai_provider.py`：MockProvider 按 derive_enrichment 规则生成同结构 enrichment，并在 evidence **固定注入**上下文派生条目（「目标资产为关键业务系统」「来源近期 N 次告警」「来源 IP 威胁特征/未知」——FR-408 可复现）；Real 模式结构一致（宪法 III，来源标注沿用「模拟研判/真实模型」区分）
- [x] T410 [app] `app.py` 列表接线：合并预埋组条目 + 智能组条目 + 普通条目渲染；智能组条目显示「智能聚合 · 主告警名 · +N 相似」（FR-404）；展开明细标注「智能聚合（启发式）」与预埋组「重复告警」来源区分；`expanded_smart_groups` 会话键驱动展开（data-model §4，002 `expanded_groups` 键不变）；统计面板/页脚标注「智能聚合覆盖 N 条」（可选，FR-403）
- [x] T411 [app] `app.py` 结果区：证据列表出现上下文派生条目（FR-408）；「上下文丰富」展示（asset_importance/historical_activity/threat_intel，R-405 宽松：无 enrichment 不渲染空卡片、unknown 显示中性说明不伪造）
- [x] T412 [app] `app.py` 导出/历史：`record_history_entry` 快照携带 `enrichment`（可选字段，无则空/不写，兼容旧结果）；`exports.py` 核对无字段剥离 + `build_export_markdown` 新增「上下文丰富」分区（R-407，FR-409）

**Checkpoint**: 智能组 + 上下文全链路可见——手动过 VS-401~VS-405 ✅

---

## Phase 4: e2e 回归断言 + 冒烟（plan M4）

**Purpose**: 防回归——智能组/上下文不破坏既有 DOM 断言（SC-405）

**依赖**: Phase 3 完成

### Implementation

- [x] T413 [e2e] 修改 `scripts/e2e/triage_e2e.cjs`：追加轻量断言——智能组条目「智能聚合」文本可见 / 展开明细来源标注「启发式」可见 / 结果区上下文分区可见（如适用）；既有断言保持通过（SC-405）
- [x] T414 [polish] 冒烟：`streamlit run app.py` 启动无异常；按 quickstart VS-401~VS-406 逐条执行，验证记录表 ⏳ → ✅/❌；跑 `pytest` 全绿（总量 ≥130，SC-405）

**Checkpoint**: e2e 全绿 + 验证记录表回填 ✅

---

## Phase 5: 收尾（plan M5）

**Purpose**: 文档核对、README 更新、按序合入 main

**依赖**: Phase 4 完成

- [x] T415 [polish] 密钥扫描复查：`git grep -nE "AKID|LLM_API_KEY=.+"` 确认无泄漏
- [x] T416 [polish] `README.md` 更新：004 能力说明（智能聚合/上下文丰富）、运行说明、验证状态（96 → ≥130 单测）
- [x] T417 [polish] 文档核对：实现偏差对照 spec/research/contracts 逐条核对，如有偏离回改上游文档并在提交信息说明（宪法「开发工作流」条）
- [x] T418 [polish] 合入 main：先合 `feat/003-attack-mapping`（若未合），再 `git merge feat/004-smart-grouping` + 收尾提交（003→004 顺序）

**Checkpoint**: 004 全量交付——分支按序合入 main，README/验证记录齐备 ✅

---

## Dependencies & Execution Order

### Phase Dependencies

- **Phase 1（聚合纯函数）**: 依赖 001 Alert 契约；无内部前置
- **Phase 2（上下文纯函数）**: 依赖 001 Alert 契约；与 Phase 1 无函数级依赖（可并行开发）
- **Phase 3（AI 链路 + app 接线）**: 依赖 Phase 1 + Phase 2（消费两套纯函数）
- **Phase 4（e2e + 冒烟）**: 依赖 Phase 3
- **Phase 5（收尾）**: 依赖全部

### 并行机会

- Phase 1 与 Phase 2 可完全并行（不同文件、不同数据源、无函数依赖）
- Phase 1 内 T401/T402 可并行编写（同一文件分节）
- Phase 2 内 T404/T405 可并行编写（同一文件分节）
- Phase 3 内 T408（ai_service）/ T409（ai_provider）/ T410~T412（app/exports）可并行（不同文件）

---

## Implementation Strategy

### 增量交付原则

1. Phase 1 → 聚合纯函数全绿（pytest test_smart_grouping.py）
2. Phase 2 → 上下文纯函数全绿（pytest test_enrichment.py）
3. Phase 3 → 智能组 + 上下文界面可见（手动 VS-401~VS-405）
4. Phase 4 → e2e + 冒烟 + 验证记录回填
5. Phase 5 → README/核对/按序合入 main

### 提交纪律

- 每 Phase 一次提交，信息形如 `feat(<域>): <内容>（T0xx-T0yy）`（001/002/003 惯例）
- 实现偏差必须回改上游文档并在提交信息说明

---

## Notes

- 时间预算：本阶段为文档驱动实现，预计与 002/003 同类规模（240 分钟预算按 Phase 分配：
  M1 ~50min / M2 ~50min / M3 ~80min / M4 ~30min / M5 ~30min）
- 契约行为用例表为准（聚合锚点写死：203.0.113.4/ALT-013/014/015、coverage={grouped:7, considered:16}、
  enrichment 锚点：critical/known_bruteforce_src/unknown），实现偏离即测试失败
- e2e 仅追加断言不重构；断言针对静态可见元素（「智能聚合」文本、来源标注、上下文分区），不依赖模型输出值
- 宪法 III：Mock 与 Real enrichment 结构一致但来源标注区分（模拟研判 vs 真实模型），智能组/上下文不改变该标注
- 003 未实现：本阶段所有回归基线为 001+002（96 例）；003 的 `attack_techniques` 字段在 004 代码中**不需要消费**（004 不依赖 003 代码，但 004 的 TriageResult 校验须容忍该字段存在——宽松处理，不抛错）
- 智能组为展示层派生：MUST NOT 修改 alerts.json/状态机/研判结果（data-model §5）；`expanded_smart_groups` 键与 `expanded_groups` 并存

---

## 实现记录（2026-12-01，T417 文档核对回改）

**交付结果**：18 个任务全部完成；pytest 184 → **244 passed**（新增 60：smart_grouping 22 /
enrichment 15 / ai_service 10 / exports_history 9 / AppTest 冒烟 4）；playwright e2e 19 → **24 主链路**
（+MOCK 链路 27）。

**实现期发现并修正（文档缺口/笔误，已回改上游）**：

| 编号 | 事项 | 依据 |
|---|---|---|
| — | **契约用例表 master 笔误**：原文「203.0.113.4 + port_scan → master=ALT-013（最早）」与数据不符——ALT-014（15:40:36）早于 ALT-013（15:42:36）。实现按「时间最早」规则取 **ALT-014**，契约表已更正 | 契约 §1 用例表 + 数据实测 |
| T419 | **enrichment 增补 `asset_importance_note` 字段**（配置命中 `""` / 未覆盖 `"未配置重要性"`） | 契约 §2 要求「未覆盖附加标注」但原字段列表无处承载；已回改 data-model §1.2 + 契约 §2 |
| T420 | **`run_triage` 签名变更**：`run_triage(alert, provider, all_alerts=None)`；内部派生 enrichment → 附加到传给 provider 的**副本** → 结果 `setdefault("enrichment", ...)`（模型已自带则不覆盖） | 契约 §3 要求 Mock 按 derive_enrichment 规则注入证据，而 MockProvider 只有 alert 入参；副本方案既满足注入又不改调用方数据 |

**实现细节与契约的对应说明**：

1. **Mock 上下文证据注入范围**：仅攻击类场景（ssh_bruteforce / anomalous_login / port_scan）在 evidence
   追加上下文条目（资产重要性 / 历史行为 / 威胁情报）；normal_login / duplicate / raw_log 缺失路径
   不注入（避免稀释良性或证据不足的判断），但 `result.enrichment` 恒定携带。
2. **智能组折叠/展开按钮文案**：`🔽 展开 {master} 相似明细（N 条）` / `🔼 折叠 {master} 相似明细` /
   明细「查看相似告警」——与预埋组的「重复明细 / 查看」区分（R-406 来源标注）。
3. **统计口径变化（预期行为）**：002 口径 24 条目 → 004 智能聚合再吸收 7 条为 3 组 → **20 条目**
   （预埋组 4 + 智能组 3 + 普通 13）；HIGH 3 / pending 20。AppTest 基线（`INIT_METRICS`）与
   「待研判 23→19」断言已同步更新。
4. **页脚覆盖标注**：按 FR-403 在统计口径行追加「智能聚合覆盖 7/16 条（启发式，与预埋重复组并存）」。
5. **enrichment 历史快照**：存在才写（`if result.get("enrichment")`），旧结果不写该键，
   保持 003 快照字段集合兼容（契约 §3.1「不存在则不记录」）。
6. **`build_smart_groups` 预埋互斥**：除「无 duplicate_of 标记」外，额外排除**预埋组主告警**
   （被 duplicate 指向的告警），避免同一 alert 同时出现在预埋组条目与智能组条目（SG-3）。
